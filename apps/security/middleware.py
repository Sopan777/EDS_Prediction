"""
apps/security/middleware.py
===========================
Server-side access control for the Bosch profile (config.settings_bosch).

Every route and HTTP method has an explicit entry in ``POLICY``: the workspace(s) it
belongs to and the lowest role that may use it. Anything not listed is denied, so a new
route stays closed until it is classified (tests/test_bosch_security.py checks that every
route of config.urls_bosch is listed).

Roles come from the identity provider (``EDAX.<CRI|CRIN>.<Viewer|Analyst|RuleAdmin>``) and
are ranked: a RuleAdmin may do what an Analyst may, an Analyst what a Viewer may. Roles are
per workspace and checked independently; routes that return data of both workspaces need
the role in both.
"""
import logging

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.deprecation import MiddlewareMixin

from services.audit.identity import ROLE_SESSION_KEY

LOG = logging.getLogger("edax.security")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
VIEWER, ANALYST, RULE_ADMIN = 0, 1, 2
ROLE_NAMES = ("Viewer", "Analyst", "RuleAdmin")
CRI, CRIN, BOTH = ("CRI",), ("CRIN",), ("CRI", "CRIN")
DENY = None  # listed on purpose: not available in the Bosch profile

# Identity is managed by the identity provider; these legacy writes edit the local user
# registry or the knowledge files shipped with the release (which are not on persistent
# storage and not versioned). Rule changes go through the versioned rule sets instead.
DENIED_REASON = {
    "api_users": "User accounts are managed in Bosch identity management.",
    "api_user_detail": "User accounts are managed in Bosch identity management.",
    "api_families": "Knowledge files are part of the release; change rules in the rule settings.",
    "api_family_detail": "Knowledge files are part of the release; change rules in the rule settings.",
    "api_components": "Knowledge files are part of the release; change rules in the rule settings.",
    "api_component_detail": "Knowledge files are part of the release; change rules in the rule settings.",
    "api_indirect_kb": "Knowledge files are part of the release; change rules in the rule settings.",
    "crin_api:api_crin_components": "Knowledge files are part of the release; change rules in the rule settings.",
    "crin_api:api_crin_components_detail": "Knowledge files are part of the release; change rules in the rule settings.",
}

PUBLIC = frozenset({"api_health", "crin_api:api_crin_health", "bosch_login", "bosch_start", "bosch_callback"})


def _p(workspaces, get=DENY, post=DENY, put=DENY, delete=DENY):
    return {"GET": (workspaces, get), "POST": (workspaces, post), "PUT": (workspaces, put),
            "DELETE": (workspaces, delete)}


POLICY = {
    # --- CRI pages
    "home": _p(CRI, get=VIEWER),
    "dashboard_page": _p(CRI, get=VIEWER),
    "analyzer_page": _p(CRI, get=ANALYST),
    "analyzer_results_page": _p(CRI, get=VIEWER),
    "knowledge_page": _p(CRI, get=VIEWER),
    "gate_editor": _p(CRI, get=RULE_ADMIN),
    "history_page": _p(CRI, get=VIEWER),
    "reports_page": _p(CRI, get=VIEWER),
    "users_page": _p(CRI, get=RULE_ADMIN),
    "settings_page": _p(CRI, get=RULE_ADMIN),
    "rule_settings_page": _p(CRI, get=ANALYST),
    # --- CRI API: analysis
    "api_analyze": _p(CRI, post=ANALYST),
    "report_editor_page": _p(CRI, get=ANALYST),
    "api_report_editor_prefill": _p(CRI, post=ANALYST),
    "api_report_editor_download": _p(CRI, post=ANALYST),
    "api_predict_spectrum": _p(CRI, post=ANALYST),
    "api_indirect_predict": _p(CRI, get=ANALYST, post=ANALYST),
    "api_extract": _p(CRI, post=ANALYST),
    "api_v2_predict": _p(CRI, post=ANALYST),
    "api_template_excel": _p(CRI, get=ANALYST),
    "api_feedback": _p(CRI, get=VIEWER, post=ANALYST),
    "api_reports": _p(CRI, get=VIEWER, post=ANALYST),
    "api_audit_logs": _p(CRI, get=RULE_ADMIN, post=ANALYST),
    # --- CRI API: read-only data
    "api_history": _p(CRI, get=VIEWER),
    "api_validate": _p(CRI, get=VIEWER),
    "api_v2_reconciliation": _p(CRI, get=VIEWER),
    "api_families": _p(CRI, get=VIEWER),
    "api_family_detail": _p(CRI, get=VIEWER),
    "api_components": _p(CRI, get=VIEWER),
    "api_component_detail": _p(CRI, get=VIEWER),
    "api_indirect_kb": _p(CRI, get=VIEWER),
    "api_users": _p(CRI, get=RULE_ADMIN),
    "api_user_detail": _p(CRI),
    # --- CRI API: rule administration (ratio gates and presets are stored in spectral_lab.db)
    "api_presets": _p(CRI, get=VIEWER, post=RULE_ADMIN),
    "api_gates": _p(CRI, get=VIEWER, put=RULE_ADMIN),
    "api_gates_family": _p(CRI, get=VIEWER, put=RULE_ADMIN),
    "api_gates_validate": _p(CRI, post=ANALYST),
    "api_rules_settings": _p(CRI, get=ANALYST, post=RULE_ADMIN),
    "api_rules_settings_validate": _p(CRI, post=RULE_ADMIN),
    "api_rules_settings_reset": _p(CRI, post=RULE_ADMIN),
    "api_rules_settings_versions": _p(CRI, get=ANALYST),
    "api_rules_settings_activate": _p(CRI, post=RULE_ADMIN),
    # --- workbook with both workspaces
    "api_batch_report_latest": _p(BOTH, get=VIEWER),
    "api_batch_report_run": _p(BOTH, post=ANALYST),
    "crin_api:api_crin_batch_report_latest": _p(BOTH, get=VIEWER),
    # --- CRIN pages
    "crin:dashboard": _p(CRIN, get=VIEWER),
    "crin:dashboard_alias": _p(CRIN, get=VIEWER),
    "crin:analyzer": _p(CRIN, get=ANALYST),
    "crin:results": _p(CRIN, get=VIEWER),
    "crin:history": _p(CRIN, get=VIEWER),
    "crin:knowledge": _p(CRIN, get=VIEWER),
    "crin:reports": _p(CRIN, get=VIEWER),
    "crin:settings": _p(CRIN, get=RULE_ADMIN),
    "crin:rule_settings": _p(CRIN, get=ANALYST),
    # --- CRIN API
    "crin_api:api_crin_analyze": _p(CRIN, post=ANALYST),
    "crin:report_editor": _p(CRIN, get=ANALYST),
    "crin_api:api_crin_report_editor_prefill": _p(CRIN, post=ANALYST),
    "crin_api:api_crin_report_editor_download": _p(CRIN, post=ANALYST),
    "crin_api:api_crin_extract": _p(CRIN, post=ANALYST),
    "crin_api:api_crin_predict_spectrum": _p(CRIN, post=ANALYST),
    "crin_api:api_crin_feedback": _p(CRIN, post=ANALYST),
    "crin_api:api_crin_history": _p(CRIN, get=VIEWER),
    "crin_api:api_crin_families": _p(CRIN, get=VIEWER),
    "crin_api:api_crin_families_detail": _p(CRIN, get=VIEWER),
    "crin_api:api_crin_components": _p(CRIN, get=VIEWER),
    "crin_api:api_crin_components_detail": _p(CRIN, get=VIEWER),
    "crin_api:api_crin_rules_settings": _p(CRIN, get=ANALYST, post=RULE_ADMIN),
    "crin_api:api_crin_rules_settings_validate": _p(CRIN, post=RULE_ADMIN),
    "crin_api:api_crin_rules_settings_reset": _p(CRIN, post=RULE_ADMIN),
    "crin_api:api_crin_rules_settings_versions": _p(CRIN, get=ANALYST),
    "crin_api:api_crin_rules_settings_activate": _p(CRIN, post=RULE_ADMIN),
    # --- session
    "bosch_logout": {"GET": ((), DENY), "POST": ((), VIEWER)},  # sign-out only by POST (CSRF)
}


def require_csrf_marker(request, *args, **kwargs):
    """Marker without a csrf_exempt attribute for Django's CSRF middleware."""


def session_roles(request):
    return frozenset(request.session.get(ROLE_SESSION_KEY, ()))


def has_role(request, workspace, rank):
    roles = session_roles(request)
    return any(f"EDAX.{workspace}.{role}" in roles for role in ROLE_NAMES[rank:])


def policy_for(route, method):
    """(workspaces, minimum rank) for a route and method, or None when denied/unlisted."""
    entry = POLICY.get(route)
    if entry is None:
        return None
    m = "GET" if method in SAFE_METHODS else method
    rule = entry.get(m)
    if rule is None or rule[1] is DENY:
        return None
    return rule


class EnforcedCsrfMiddleware(CsrfViewMiddleware):
    def process_view(self, request, callback, callback_args, callback_kwargs):
        # The legacy JSON APIs are csrf_exempt; with session authentication every unsafe
        # request must carry the CSRF token, so the exemption is ignored here.
        return super().process_view(request, require_csrf_marker, callback_args, callback_kwargs)


class WorkspaceAccessMiddleware(MiddlewareMixin):
    def _deny(self, request, api, status, message, route):
        LOG.warning("EDAX access denied user_id=%s route=%s method=%s status=%s",
                    getattr(request.user, "pk", None), route, request.method, status)
        request.edax_denied = True
        if api:
            return JsonResponse({"error": message}, status=status)
        return HttpResponseForbidden(message)

    def process_view(self, request, view, args, kwargs):
        match = request.resolver_match
        route = match.view_name if match else None
        api = request.path_info.startswith("/api/")
        if route in PUBLIC and request.method in SAFE_METHODS:
            return None
        if route is None and request.path_info.startswith("/static/") and request.method in SAFE_METHODS:
            return None  # only reachable with DEBUG; production serves static files directly

        if not request.user.is_authenticated:
            if api:
                return JsonResponse({"error": "Authentication required."}, status=401)
            return redirect_to_login(request.get_full_path(), reverse("bosch_login"))

        if route == "home" and not has_role(request, "CRI", VIEWER) and has_role(request, "CRIN", VIEWER):
            return redirect("crin:dashboard")

        rule = policy_for(route, request.method)
        if rule is None:
            reason = DENIED_REASON.get(route) if route in POLICY else None
            return self._deny(request, api, 403, reason or "This action is not available.", route)
        workspaces, rank = rule
        if not all(has_role(request, ws, rank) for ws in workspaces):
            need = " and ".join(f"EDAX.{ws}.{ROLE_NAMES[rank]}" for ws in workspaces)
            return self._deny(request, api, 403, f"You do not have access to this action (needs {need}).", route)
        request.edax_route = (route, workspaces)
        return None

    def process_response(self, request, response):
        routed = getattr(request, "edax_route", None)
        if routed and request.method not in SAFE_METHODS:
            route, workspaces = routed
            LOG.info("EDAX change user_id=%s workspace=%s route=%s method=%s status=%s",
                     getattr(request.user, "pk", None), "+".join(workspaces) or "-", route,
                     request.method, response.status_code)
        match = getattr(request, "resolver_match", None)
        if not match or match.view_name not in {"api_health", "crin_api:api_crin_health"}:
            # results, history and reports must not stay in shared or browser caches
            add_never_cache_headers(response)
            response.headers.setdefault("Pragma", "no-cache")
        return response
