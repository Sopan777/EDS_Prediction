import time
from unittest.mock import Mock

from authlib.oidc.core import UserInfo
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, override_settings

from apps.security import views


def bosch_client():
    return Client(enforce_csrf_checks=True)


def set_roles(client, user, *roles):
    client.force_login(user)
    session = client.session
    session[views.ROLE_SESSION_KEY] = roles
    session.save()


security_profile = override_settings(
    ROOT_URLCONF="config.urls_bosch",
    APP_ORIGIN="https://edax.example.test",
    OIDC_ISSUER="https://identity.example.test/tenant",
    MIDDLEWARE=[
        "apps.security.middleware.EnforcedCsrfMiddleware"
        if middleware == "django.middleware.csrf.CsrfViewMiddleware" else middleware
        for middleware in settings.MIDDLEWARE
    ] + ["apps.security.middleware.WorkspaceAccessMiddleware"],
)


@security_profile
def test_workspace_boundaries_and_anonymous_access():
    client = bosch_client()
    assert client.get("/crin/").url.startswith("/sso/login/")
    assert client.get("/api/crin/history").status_code == 401
    assert client.get("/api/health").status_code == 200

    user = get_user_model().objects.create_user(username="crin-viewer")
    set_roles(client, user, "EDAX.CRIN.Viewer")
    assert client.get("/").url == "/crin/"
    assert client.get("/crin/history/").status_code == 200
    assert client.get("/api/history").status_code == 403
    assert client.get("/crin/analyze/").status_code == 403
    assert client.get("/api/crin/batch-report/latest").status_code == 403
    assert client.get("/crin/history/").has_header("Cache-Control")


@security_profile
def test_legacy_exempt_api_requires_csrf_and_role_permissions():
    client = bosch_client()
    user = get_user_model().objects.create_user(username="cri-analyst")
    set_roles(client, user, "EDAX.CRI.Analyst")
    client.get("/")
    csrf = client.cookies["csrftoken"].value

    assert client.post("/api/extract").status_code == 403
    assert client.post("/api/extract", HTTP_X_CSRFTOKEN=csrf).status_code == 400
    assert client.post("/api/rules/settings/reset", HTTP_X_CSRFTOKEN=csrf).status_code == 403
    assert client.post("/api/crin/extract", HTTP_X_CSRFTOKEN=csrf).status_code == 403

    set_roles(client, user, "EDAX.CRI.RuleAdmin")
    client.get("/")
    csrf = client.cookies["csrftoken"].value
    response = client.post("/api/rules/settings/reset", HTTP_X_CSRFTOKEN=csrf)
    assert response.status_code == 201


@security_profile
def test_oidc_callback_requires_approved_issuer_and_role(monkeypatch):
    client = bosch_client()
    remote = Mock()
    monkeypatch.setattr(views, "client", lambda: remote)
    claims = {"iss": settings.OIDC_ISSUER, "sub": "demo-user", "exp": time.time() + 300}
    remote.authorize_access_token.return_value = {"id_token": "test-token", "userinfo": claims}

    remote.authorize_access_token.return_value["userinfo"] = UserInfo(claims)
    assert client.get("/sso/callback/").status_code == 403
    claims["roles"] = ["EDAX.CRIN.Analyst", "Unrelated.Role"]
    claims["iss"] = "https://untrusted.example.test"
    remote.authorize_access_token.return_value["userinfo"] = UserInfo(claims)
    assert client.get("/sso/callback/").status_code == 403

    claims["iss"] = settings.OIDC_ISSUER
    remote.authorize_access_token.return_value["userinfo"] = claims
    assert client.get("/sso/callback/").status_code == 403
    remote.authorize_access_token.return_value["userinfo"] = UserInfo(claims)
    response = client.get("/sso/callback/")
    assert response.url == "/crin/"
    assert client.session[views.ROLE_SESSION_KEY] == ["EDAX.CRIN.Analyst"]
    assert client.session.get_expiry_age() <= 300
    assert client.get("/crin/analyze/").status_code == 200
    assert client.get("/analyzer/").status_code == 403

    csrf = client.cookies["csrftoken"].value
    assert client.post("/sso/logout/", HTTP_X_CSRFTOKEN=csrf).url == "/sso/login/"
    assert client.get("/api/crin/history").status_code == 401
