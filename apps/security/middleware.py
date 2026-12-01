import logging

from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponseForbidden, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.deprecation import MiddlewareMixin

from .views import ROLE_SESSION_KEY

LOG = logging.getLogger("django.bosch_access")
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
PUBLIC_VIEWS = frozenset({"api_health", "crin_api:api_crin_health", "bosch_login", "bosch_start", "bosch_callback"})
ANALYST_VIEWS = frozenset({
    "analyzer_page", "crin:analyzer", "api_analyze", "api_extract", "api_predict_spectrum",
    "api_indirect_predict", "api_v2_predict", "api_feedback", "crin_api:api_crin_analyze",
    "crin_api:api_crin_extract", "crin_api:api_crin_predict_spectrum", "crin_api:api_crin_feedback",
})
ADMIN_READS = frozenset({"users_page", "settings_page", "api_users", "gate_editor", "api_audit_logs"})
CROSS_WORKSPACE = frozenset({"api_batch_report_latest", "api_batch_report_run", "crin_api:api_crin_batch_report_latest"})


def require_csrf_marker(request, *args, **kwargs):
    """Marker without a csrf_exempt attribute for Django's CSRF middleware."""


def has_role(request, workspace, rank):
    allowed = ("Viewer", "Analyst", "RuleAdmin")[rank:]
    roles = request.session.get(ROLE_SESSION_KEY, ())
    return any(f"EDAX.{workspace}.{role}" in roles for role in allowed)


class EnforcedCsrfMiddleware(CsrfViewMiddleware):
    def process_view(self, request, callback, callback_args, callback_kwargs):
        # All unsafe browser requests in this session-based profile require CSRF.
        return super().process_view(request, require_csrf_marker, callback_args, callback_kwargs)


class WorkspaceAccessMiddleware(MiddlewareMixin):
    def process_view(self, request, view, args, kwargs):
        match = request.resolver_match
        route = match.view_name
        if route in PUBLIC_VIEWS and request.method in SAFE_METHODS:
            return None

        api = request.path_info.startswith("/api/")
        if not request.user.is_authenticated:
            if api:
                return JsonResponse({"error": "Authentication required."}, status=401)
            return redirect_to_login(request.get_full_path(), reverse("bosch_login"))

        # Administration is managed by the identity provider, outside legacy Django admin.
        if match.namespace == "admin":
            return HttpResponseForbidden()
        if route == "bosch_logout":
            return None

        workspace = "CRIN" if match.namespace in {"crin", "crin_api"} else "CRI"
        safe = request.method in SAFE_METHODS
        rank = 1 if route in ANALYST_VIEWS else (2 if not safe or route in ADMIN_READS else 0)
        workspaces = ("CRI", "CRIN") if route in CROSS_WORKSPACE else (workspace,)

        if route == "home" and not has_role(request, "CRI", 0) and has_role(request, "CRIN", 0):
            return redirect("crin:dashboard")
        if not all(has_role(request, name, rank) for name in workspaces):
            if api:
                return JsonResponse({"error": "You do not have access to this action."}, status=403)
            return HttpResponseForbidden("You do not have access to this workspace or action.")
        if not safe:
            request.bosch_audit_route = route
        return None

    def process_response(self, request, response):
        route = getattr(request, "bosch_audit_route", None)
        if route and 200 <= response.status_code < 300:
            LOG.info("EDAX change user_id=%s route=%s status=%s", request.user.pk, route, response.status_code)
        if getattr(request, "resolver_match", None) and request.resolver_match.view_name not in PUBLIC_VIEWS:
            add_never_cache_headers(response)
        return response
