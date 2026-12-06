"""
apps/rules/views.py
===================
Rule settings API and settings pages (C.8), one view class
parameterised by workspace. Routes: config/urls.py (CRI) and
apps/crin/api_urls.py + apps/crin/urls.py (CRIN).

Unlike the older csrf_exempt prediction APIs, these endpoints enforce CSRF:
they change the predictions every user gets. The page scripts send the
X-CSRFToken header.
"""
from __future__ import annotations

import json
import logging

from django.http import HttpRequest, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie

from apps.rules.schema import ENGINES, RULESET_SCHEMA, known_components, validate_overrides
from services.rules import ruleset as R
from services.audit.identity import actor_from_request

logger = logging.getLogger("dhatu_bodh")
MAX_BODY = 256 * 1024


def _body(request: HttpRequest):
    if len(request.body or b"") > MAX_BODY:
        return None, JsonResponse({"error": "request body larger than 256 KB"}, status=413)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return None, JsonResponse({"valid": False, "errors": [{"field": "", "code": "invalid_json",
                                                               "message": "body is not valid JSON"}]}, status=400)
    return data, None


def _user(request: HttpRequest) -> str:
    return actor_from_request(request).name


def _actor(request: HttpRequest):
    """Signed-in (SSO) actor, or the unverified page-supplied name in local use."""
    return actor_from_request(request)


class RuleSettingsAPIView(View):
    workspace = "cri"
    action = "settings"  # settings | validate | reset | versions | activate

    def get(self, request: HttpRequest, version: int = None) -> JsonResponse:
        ws = self.workspace
        if self.action == "versions":
            return JsonResponse({"workspace": ws, "versions": R.list_versions(ws), "changes": R.list_changes(ws)})
        if self.action != "settings":
            return JsonResponse({"error": "use POST"}, status=405)
        rules = R.get_active_ruleset(ws)
        return JsonResponse({
            "workspace": ws,
            "active": rules.meta() | {"engine": rules.engine, "name": rules.name, "createdAt": rules.created_at},
            "overrides": rules.overrides | {"engine": rules.engine},
            "effective": R.effective_settings(ws, rules),
            "defaults": R.shipped_settings(ws),
            "engines": [{"id": e, "label": R.ENGINE_LABELS[ws][e]} for e in ENGINES],
            "shippedEngine": R.SHIPPED_ENGINE[ws],
            "componentIds": sorted(known_components(ws)),
            "schema": RULESET_SCHEMA,
        })

    def post(self, request: HttpRequest, version: int = None) -> JsonResponse:
        ws = self.workspace
        if self.action == "activate":
            try:
                return JsonResponse(R.activate(ws, int(version), user=_user(request), actor=_actor(request)))
            except LookupError as e:
                return JsonResponse({"error": str(e)}, status=404)
        if self.action == "reset":
            return JsonResponse(R.reset_ruleset(ws, user=_user(request), actor=_actor(request)), status=201)
        data, err = _body(request)
        if err:
            return err
        payload = data.get("overrides", data) if isinstance(data, dict) else data
        if self.action == "validate":
            errors = validate_overrides(ws, payload)
            return JsonResponse({"valid": not errors, "errors": errors}, status=200 if not errors else 400)
        if self.action == "settings":
            name = (data.get("name") or "") if isinstance(data, dict) else ""
            notes = (data.get("notes") or "") if isinstance(data, dict) else ""
            try:
                meta = R.save_ruleset(ws, payload, user=_user(request), name=str(name), notes=str(notes),
                                      actor=_actor(request))
            except R.RuleSetValidationError as e:
                return JsonResponse({"valid": False, "errors": e.errors}, status=400)
            logger.info("rule set saved: %s v%s (%s)", ws, meta.get("version"), meta.get("engine"))
            return JsonResponse(meta, status=201)
        return JsonResponse({"error": "unknown action"}, status=404)


@ensure_csrf_cookie
def rule_settings_page(request: HttpRequest, workspace: str = "cri"):
    """Settings page for one workspace (templates/rules/settings.html)."""
    if workspace == "crin":
        api = reverse("crin_api:api_crin_rules_settings")
        ctx = {"current_module": "crin", "current_section": "settings", "workspace": "crin",
               "workspace_label": "CRIN direct injector", "rules_api_url": api,
               "back_url": reverse("crin:settings")}
        template = "rules/settings.html"
    else:
        api = reverse("api_rules_settings")
        ctx = {"current_module": "cri", "current_section": "settings", "workspace": "cri",
               "workspace_label": "CRI", "rules_api_url": api, "back_url": reverse("settings_page")}
        template = "rules/settings.html"
    return render(request, template, ctx)


# ---------------------------------------------------------------------------
# Historic batch workbook
# ---------------------------------------------------------------------------
def _batch_paths():
    from pathlib import Path

    from django.conf import settings

    root = Path(settings.EDAX_OUTPUT_DIR)
    return root, root / "historic_batch_latest.xlsx", root / ".batch.lock"


def batch_report_latest(request: HttpRequest):
    """GET: download outputs/historic_batch_latest.xlsx (404 with instructions when none exists)."""
    from django.http import FileResponse

    _, latest, _ = _batch_paths()
    if not latest.exists():
        return JsonResponse({"error": "No batch workbook yet.",
                             "how": "Run `python manage.py run_historic_batch` (or POST /api/batch-report/run)."}, status=404)
    return FileResponse(open(latest, "rb"), as_attachment=True, filename="historic_batch_latest.xlsx",
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def batch_report_run(request: HttpRequest):
    """POST (CSRF enforced): run the batch under a file lock; 409 while another run is in progress."""
    import os
    import time

    if request.method != "POST":
        return JsonResponse({"error": "use POST"}, status=405)
    out, _, lock = _batch_paths()
    out.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - lock.stat().st_mtime < 1800:
            return JsonResponse({"error": "a batch run is already in progress"}, status=409)
        lock.unlink()
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        from training.run_historic_batch import build_workbook

        t0 = time.time()
        res = build_workbook(["cri", "crin"], 5, out)
        return JsonResponse({"status": "ok", "seconds": round(time.time() - t0, 1), "particles": res["particles"],
                             "download": request.build_absolute_uri("/api/batch-report/latest")}, status=201)
    except Exception as err:
        logger.exception("batch run failed")
        return JsonResponse({"error": f"batch run failed: {err}", "how": "Run `python manage.py run_historic_batch`."}, status=500)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
