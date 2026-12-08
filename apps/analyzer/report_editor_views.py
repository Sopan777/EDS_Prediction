"""
apps/analyzer/report_editor_views.py
====================================
Report editor (CRI and CRIN): review the predictions of an uploaded Word report, add or remove
components and sources, and download the report with the values written into each particle's
"Particle Details" table (services/eds/report_writer.py).

Pages:  /analyzer/report-editor/  and  /crin/report-editor/
API:    POST /api/report-editor/prefill   POST /api/report-editor/download
        POST /api/crin/report-editor/prefill   POST /api/crin/report-editor/download

The views are not csrf_exempt: the page sends the CSRF token.
"""
from __future__ import annotations

import json
import logging

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from services.eds import report_store
from services.eds.report_writer import FIELD_KEYS, output_name, write_report

LOG = logging.getLogger("dhatu_bodh")
# Quick picks next to "Reviewed by" (any other name can still be typed)
REVIEWERS = ("Jaywant Nagrale", "Amit Darade")
MAX_PARTICLES = 200
MAX_TEXT = 2000


def keep_report_source(analysis_id, workspace, filename, data) -> dict:
    """Store an uploaded Word report for the editor; returns the ``reportSource`` block of the result."""
    if not analysis_id or not report_store.is_word(filename) or not data:
        return {"available": False}
    try:
        report_store.save(analysis_id, workspace, filename, data)
        # storedId: the analysis the file is stored under; a later re-prediction keeps pointing at it
        return {"available": True, "filename": filename, "storedId": analysis_id}
    except (OSError, ValueError) as err:
        LOG.warning("report editor: could not keep the uploaded report: %s", err)
        return {"available": False}


def _reviewer(request, supplied: str) -> str:
    """The signed-in user when the deployment has sign-in, else the name typed on the page."""
    try:
        from services.audit.identity import verified_name  # Bosch profile only
        return verified_name(request, supplied, "")
    except ImportError:
        return (supplied or "").strip()[:128]


@ensure_csrf_cookie
def report_editor_page(request: HttpRequest, workspace: str = "cri") -> HttpResponse:
    crin = workspace == "crin"
    ctx = {
        "workspace": workspace,
        "current_module": "crin" if crin else "cri",
        "current_section": "analyzer",
        "workspace_label": "CRIN" if crin else "CRI",
        "storage_key": "dhatu_bodh_crin_prediction_result" if crin else "DHATU_LATEST_PREDICTION",
        "prefill_url": reverse("crin_api:api_crin_report_editor_prefill" if crin else "api_report_editor_prefill"),
        "download_url": reverse("crin_api:api_crin_report_editor_download" if crin else "api_report_editor_download"),
        "results_url": reverse("crin:results" if crin else "analyzer_results_page"),
        "reviewers": REVIEWERS,
    }
    return render(request, "analyzer/report_editor.html", ctx)


def _bad(msg, status=400):
    return JsonResponse({"error": msg}, status=status)


@require_POST
def report_editor_prefill(request: HttpRequest, workspace: str = "cri") -> JsonResponse:
    """Body: JSON {"analysisId", "result"} or multipart with ``payload`` (that JSON) and the report ``file``."""
    from services.reports.editor import build_form

    try:
        if request.content_type and request.content_type.startswith("multipart/"):
            body = json.loads(request.POST.get("payload") or "{}")
        else:
            body = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _bad("Request body is not valid JSON.")
    result = body.get("result") if isinstance(body.get("result"), dict) else {}
    # the stored Word file is found by ``analysisId``; after "Re-Predict All" the result has a new
    # id and the page sends the id the file was stored under
    analysis_id = str(body.get("analysisId") or (result.get("reportSource") or {}).get("storedId")
                      or result.get("analysisId") or "")
    if not analysis_id:
        return _bad("No analysis to edit. Upload and predict a Word report first.")
    upload = request.FILES.get("file")
    try:
        if upload is not None:
            if not report_store.is_word(upload.name):
                return _bad("Upload the Word report (.docx or .doc) of this analysis.")
            report_store.save(analysis_id, workspace, upload.name, upload.read())
        stored = report_store.load(analysis_id, workspace)
    except ValueError:
        return _bad("Invalid analysis id.")
    if stored is None:
        return JsonResponse({"error": "The Word report of this analysis is not stored. Upload it to continue.",
                             "needsUpload": True}, status=404)
    filename, data = stored
    try:
        form = build_form(workspace, result, filename, data)
    except Exception as err:  # unreadable report
        LOG.warning("report editor: could not read the report: %s", err)
        return _bad(f"The report could not be read: {err}")
    form["analysisId"] = analysis_id
    form["reviewerFromSignIn"] = bool(_reviewer(request, ""))
    return JsonResponse(form)


def _clean_value(v):
    if isinstance(v, list):
        return [str(x).strip()[:MAX_TEXT] for x in v if str(x).strip()][:50]
    return str(v or "").strip()[:MAX_TEXT]


@require_POST
def report_editor_download(request: HttpRequest, workspace: str = "cri") -> HttpResponse:
    """Body: JSON {"analysisId", "reviewer", "particles": [{"key", "label", "fields": {...}}]} -> .docx file."""
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _bad("Request body is not valid JSON.")
    try:
        stored = report_store.load(str(body.get("analysisId") or ""), workspace)
    except ValueError:
        return _bad("Invalid analysis id.")
    if stored is None:
        return _bad("The Word report of this analysis is not stored. Open the editor again and upload it.", 404)
    particles = []
    for p in (body.get("particles") or [])[:MAX_PARTICLES]:
        if not isinstance(p, dict):
            continue
        key = p.get("key")
        particles.append({
            "key": key if isinstance(key, int) else None,
            "label": str(p.get("label") or "")[:64],
            "fields": {k: _clean_value(v) for k, v in (p.get("fields") or {}).items() if k in FIELD_KEYS},
        })
    if not particles:
        return _bad("No particles to write.")
    filename, data = stored
    try:
        out = write_report(filename, data, particles, _reviewer(request, str(body.get("reviewer") or "")), workspace)
    except Exception as err:
        LOG.warning("report editor: could not write the report: %s", err)
        return _bad(f"The report could not be written: {err}", 500)
    resp = HttpResponse(out, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    name = output_name(filename).replace('"', "")
    resp["Content-Disposition"] = f'attachment; filename="{name}"'
    resp["Cache-Control"] = "no-store"
    return resp
