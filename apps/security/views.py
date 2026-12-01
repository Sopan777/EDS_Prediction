import hashlib
import logging
import time
from functools import lru_cache

from authlib.integrations.base_client import OAuthError
from authlib.integrations.django_client import OAuth
from authlib.oidc.core import UserInfo
from joserfc.errors import JoseError
from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from requests.exceptions import RequestException

LOG = logging.getLogger("django.bosch_sso")
ROLE_SESSION_KEY = "bosch_oidc_roles"
APP_ROLES = frozenset(
    f"EDAX.{workspace}.{role}"
    for workspace in ("CRI", "CRIN")
    for role in ("Viewer", "Analyst", "RuleAdmin")
)


@lru_cache
def oidc_client(issuer, client_id, client_secret):
    registry = OAuth()
    return registry.register(
        "bosch",
        client_id=client_id,
        client_secret=client_secret,
        server_metadata_url=f"{issuer}/.well-known/openid-configuration",
        client_kwargs={"scope": "openid", "code_challenge_method": "S256"},
    )


def client():
    return oidc_client(settings.OIDC_ISSUER, settings.OIDC_CLIENT_ID, settings.OIDC_CLIENT_SECRET)


@require_GET
@never_cache
def sign_in(request):
    return render(request, "security/login.html", {"next": request.GET.get("next", "")})


@require_GET
@never_cache
def start(request):
    target = request.GET.get("next", "")
    allowed = url_has_allowed_host_and_scheme(target, allowed_hosts=set(), require_https=True)
    request.session["bosch_oidc_next"] = target if allowed and target.startswith("/") else ""
    try:
        return client().authorize_redirect(request, settings.APP_ORIGIN + reverse("bosch_callback"))
    except (OAuthError, RequestException, ValueError):
        LOG.warning("Bosch OIDC authorization could not start")
        return HttpResponse("Bosch sign-in is temporarily unavailable.", status=503)


@require_GET
@never_cache
def callback(request):
    try:
        token = client().authorize_access_token(
            request, claims_options={"iss": {"essential": True, "value": settings.OIDC_ISSUER}}
        )
    except (OAuthError, JoseError, RequestException, ValueError):
        LOG.warning("Bosch OIDC callback did not validate")
        return HttpResponseForbidden("Bosch sign-in could not be verified.")
    claims = token.get("userinfo")
    if not token.get("id_token") or not isinstance(claims, UserInfo):
        return HttpResponseForbidden("Bosch sign-in could not be verified.")
    subject = claims.get("sub")
    expiry = claims.get("exp")
    assigned = claims.get("roles")
    roles = (
        sorted(APP_ROLES.intersection(role for role in assigned if isinstance(role, str)))
        if isinstance(assigned, list) else []
    )
    remaining = int(expiry - time.time()) if isinstance(expiry, (int, float)) else 0
    if (claims.get("iss") != settings.OIDC_ISSUER
            or not isinstance(subject, str)
            or not subject or not roles or remaining <= 0):
        return HttpResponseForbidden("Your Bosch account has no authorized EDAX session.")

    identity = hashlib.sha256(f"{settings.OIDC_ISSUER}\0{subject}".encode()).hexdigest()
    user, _ = get_user_model().objects.get_or_create(username=f"bosch-{identity}", defaults={"password": "!"})
    if not user.is_active:
        return HttpResponseForbidden("Your EDAX account is disabled.")

    target = request.session.pop("bosch_oidc_next", "")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session[ROLE_SESSION_KEY] = roles
    request.session.set_expiry(min(remaining, 3600))
    LOG.info("Bosch user signed in user_id=%s", user.pk)
    default = "home" if any(role.startswith("EDAX.CRI.") for role in roles) else "crin:dashboard"
    response = redirect(target or default)
    response["Clear-Site-Data"] = '"storage"'
    return response


@require_POST
def sign_out(request):
    logout(request)
    response = redirect("bosch_login")
    response["Clear-Site-Data"] = '"storage"'
    add_never_cache_headers(response)
    return response
