"""
tests/test_bosch_security.py
============================
Bosch profile: sign-in, workspace roles, CSRF, sessions, audit identity, health, backup.

The identity provider is a local mock (tests/oidc_mock.py); report data is synthetic.
"""
import json
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import get_resolver
from django.utils import timezone

from apps.security import middleware as M
from apps.security import views
from services.audit.identity import NAME_SESSION_KEY, ROLE_SESSION_KEY

APP_ORIGIN = "https://edax.example.test"
CALLBACK = APP_ORIGIN + "/sso/callback/"
SYNTHETIC_CSV = b"Spectrum,Fe,Cr,Mn,Si\nSpectrum 1,97.40,1.08,0.88,0.30\nSpectrum 2,97.20,1.10,0.90,0.30\n"
SPECTRA = [{"Fe": 97.4, "Cr": 1.08, "Mn": 0.88, "Si": 0.3}, {"Fe": 97.2, "Cr": 1.1, "Mn": 0.9, "Si": 0.3}]


def bosch_middleware():
    mw = [
        "apps.security.middleware.EnforcedCsrfMiddleware"
        if m == "django.middleware.csrf.CsrfViewMiddleware" else m
        for m in settings.MIDDLEWARE
        if m != "services.audit.terminal_logger.ColoredRequestLoggingMiddleware"
    ]
    mw.insert(mw.index("django.contrib.auth.middleware.AuthenticationMiddleware") + 1,
              "services.audit.identity.ActorContextMiddleware")
    return mw + ["apps.security.middleware.WorkspaceAccessMiddleware"]


def profile(**extra):
    return override_settings(ROOT_URLCONF="config.urls_bosch", APP_ORIGIN=APP_ORIGIN,
                             OIDC_ISSUER=extra.pop("OIDC_ISSUER", "https://identity.example.test/tenant"),
                             OIDC_CLIENT_ID="edax-test-client", OIDC_CLIENT_SECRET="test-secret",
                             MIDDLEWARE=bosch_middleware(), **extra)


def signed_in(*roles, name="Test User", username="bosch-test"):
    client = Client(enforce_csrf_checks=True)
    user, _ = get_user_model().objects.get_or_create(username=username)
    client.force_login(user)
    s = client.session
    s[ROLE_SESSION_KEY] = sorted(roles)
    s[NAME_SESSION_KEY] = name
    s.save()
    return client


def csrf(client):
    """CSRF token as a page sets it: cookie plus the same value in the X-CSRFToken header."""
    from django.middleware.csrf import _get_new_csrf_string

    if settings.CSRF_COOKIE_NAME not in client.cookies:
        client.cookies[settings.CSRF_COOKIE_NAME] = _get_new_csrf_string()
    return client.cookies[settings.CSRF_COOKIE_NAME].value


def post_json(client, url, body, token=True):
    kw = {"HTTP_X_CSRFTOKEN": csrf(client)} if token else {}
    return client.post(url, data=json.dumps(body), content_type="application/json", **kw)


# ---------------------------------------------------------------------------
# route inventory
# ---------------------------------------------------------------------------
def _routes():
    def walk(patterns, ns=None):
        for p in patterns:
            if hasattr(p, "url_patterns"):
                yield from walk(p.url_patterns, p.namespace or ns)
            elif p.name:
                v = getattr(p.callback, "view_class", None)
                methods = ({m.upper() for m in ("get", "post", "put", "delete") if hasattr(v, m)}
                           if v else {"GET", "POST"})
                yield ((f"{ns}:" if ns else "") + p.name), methods, ns
    return list(walk(get_resolver("config.urls_bosch").url_patterns))


def test_every_route_has_an_explicit_policy():
    missing = [name for name, _, ns in _routes()
               if ns != "admin" and name not in M.POLICY and name not in M.PUBLIC]
    assert not missing, f"routes without an access policy (denied until classified): {missing}"
    for name, methods, ns in _routes():
        if ns == "admin" or name in M.PUBLIC:
            continue
        for method in methods:
            assert method in M.POLICY[name] or method == "PATCH", (name, method)


@profile()
def test_unlisted_and_admin_routes_are_denied_even_for_rule_admins():
    c = signed_in("EDAX.CRI.RuleAdmin", "EDAX.CRIN.RuleAdmin")
    assert c.get("/admin/").status_code == 403
    for url, method in (("/api/families/F1a", "put"), ("/api/components/MAGNET_CORE", "put"),
                        ("/api/indirect-kb", "put"), ("/api/users", "post"), ("/api/users/u1", "put"),
                        ("/api/crin/components/INJECTOR_BODY", "put")):
        r = getattr(c, method)(url, data="{}", content_type="application/json", HTTP_X_CSRFTOKEN=csrf(c))
        assert r.status_code == 403, (url, r.status_code)
    assert c.get("/media/uploads/x.pdf").status_code in (403, 404)


# ---------------------------------------------------------------------------
# anonymous, wrong workspace, roles
# ---------------------------------------------------------------------------
@profile()
def test_anonymous_requests_are_redirected_or_rejected():
    c = Client(enforce_csrf_checks=True)
    assert c.get("/api/health").status_code == 200
    assert c.get("/sso/login/").status_code == 200
    for page in ("/", "/history/", "/crin/", "/crin/history/", "/settings/rules/", "/crin/settings/rules/"):
        r = c.get(page)
        assert r.status_code == 302 and r.url.startswith("/sso/login/"), page
    for api in ("/api/history", "/api/crin/history", "/api/batch-report/latest", "/api/rules/settings",
                "/api/audit-logs", "/api/reports", "/api/v2/reconciliation"):
        assert c.get(api).status_code == 401, api
    assert c.post("/api/analyze", data="{}", content_type="application/json").status_code in (401, 403)


@profile()
def test_viewer_reads_only_its_workspace():
    c = signed_in("EDAX.CRIN.Viewer")
    assert c.get("/").url == "/crin/"
    assert c.get("/crin/history/").status_code == 200
    assert c.get("/api/crin/history").status_code == 200
    assert c.get("/crin/reports/").status_code == 200
    assert c.get("/crin/analyze/").status_code == 403
    assert post_json(c, "/api/crin/analyze", {"spectra": SPECTRA}).status_code == 403
    # wrong workspace
    assert c.get("/history/").status_code == 403
    assert c.get("/api/history").status_code == 403
    assert post_json(c, "/api/analyze", {"spectra": SPECTRA}).status_code == 403
    # rule settings need Analyst to read, RuleAdmin to change
    assert c.get("/api/crin/rules/settings").status_code == 403


@profile()
def test_analyst_uploads_and_predicts_but_cannot_change_rules():
    c = signed_in("EDAX.CRI.Analyst")
    r = c.post("/api/extract", {"file": _upload()}, HTTP_X_CSRFTOKEN=csrf(c))
    assert r.status_code == 200 and len(r.json()["spectra"]) == 2
    r = c.post("/api/analyze", {"file": _upload()}, HTTP_X_CSRFTOKEN=csrf(c))
    assert r.status_code == 200 and r.json()["familyCode"]
    assert post_json(c, "/api/analyze", {"spectra": SPECTRA}).status_code == 200
    assert post_json(c, "/api/predict-spectrum", {"spectrum": SPECTRA[0], "spectrum_index": 1}).status_code == 200
    assert c.get("/api/rules/settings").status_code == 200
    assert post_json(c, "/api/rules/settings", {"overrides": {}}).status_code == 403
    assert post_json(c, "/api/rules/settings/reset", {}).status_code == 403
    assert post_json(c, "/api/rules/settings/versions/1/activate", {}).status_code == 403
    assert post_json(c, "/api/crin/analyze", {"spectra": SPECTRA}).status_code == 403


def _upload():
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile("synthetic_report.csv", SYNTHETIC_CSV, content_type="text/csv")


@profile()
@pytest.mark.parametrize("ws, prefix, other", [("CRI", "/api/rules", "/api/crin/rules"),
                                               ("CRIN", "/api/crin/rules", "/api/rules")])
def test_rule_admin_saves_activates_rolls_back_and_resets_with_verified_actor(ws, prefix, other):
    from services.rules import ruleset as R

    c = signed_in(f"EDAX.{ws}.RuleAdmin", name="Rule Admin One", username=f"bosch-admin-{ws}")
    v1 = post_json(c, f"{prefix}/settings", {"overrides": {"engine": "rule_engine"}, "name": "a"})
    assert v1.status_code == 201, v1.content
    v2 = post_json(c, f"{prefix}/settings", {"overrides": {"engine": "combined"}, "name": "b"})
    assert v2.status_code == 201
    back = post_json(c, f"{prefix}/settings/versions/{v1.json()['version']}/activate", {})
    assert back.status_code == 200
    reset = post_json(c, f"{prefix}/settings/reset", {})
    assert reset.status_code == 201
    # the other workspace is out of reach
    assert post_json(c, f"{other}/settings", {"overrides": {}}).status_code == 403
    changes = R.list_changes(ws.lower())
    assert [e["action"] for e in changes[:4]] == ["reset", "rollback", "save", "save"]
    for e in changes[:4]:
        assert e["actorVerified"] and e["actorName"] == "Rule Admin One" and e["actorId"] == f"bosch-admin-{ws}"
        assert e["workspace"] == ws.lower() and e["occurredAt"]
    assert changes[1]["version"] == v1.json()["version"] and changes[1]["previousVersion"] == v2.json()["version"]
    versions = c.get(f"{prefix}/settings/versions").json()
    assert [v["createdBy"] for v in versions["versions"][:3]] == ["Rule Admin One"] * 3
    assert len(versions["changes"]) >= 4
    # a browser-supplied analyst header does not change the recorded actor
    post_json(c, f"{prefix}/settings/reset", {}) if False else None
    r = c.post(f"{prefix}/settings/reset", HTTP_X_CSRFTOKEN=csrf(c), HTTP_X_ANALYST_NAME="Mallory")
    assert r.status_code == 201 and R.list_changes(ws.lower())[0]["actorName"] == "Rule Admin One"


def test_rule_change_events_are_append_only():
    from apps.rules.models import CRIRuleChangeEvent
    from services.rules import ruleset as R

    R.save_ruleset("cri", {"engine": "rule_engine"}, user="local")
    e = CRIRuleChangeEvent.objects.first()
    assert e.actor_verified is False and e.actor_name == "local"
    with pytest.raises(ValueError):
        e.save()
    with pytest.raises(ValueError):
        e.delete()


# ---------------------------------------------------------------------------
# combined export
# ---------------------------------------------------------------------------
@pytest.fixture
def workbook(tmp_path):
    (tmp_path / "historic_batch_latest.xlsx").write_bytes(b"PK\x03\x04synthetic")
    return tmp_path


@pytest.mark.parametrize("roles, status", [
    (("EDAX.CRI.Viewer",), 403), (("EDAX.CRIN.RuleAdmin",), 403),
    (("EDAX.CRI.Viewer", "EDAX.CRIN.Viewer"), 200)])
def test_combined_workbook_needs_both_workspaces(workbook, roles, status):
    with profile(EDAX_OUTPUT_DIR=workbook):
        c = signed_in(*roles)
        for url in ("/api/batch-report/latest", "/api/crin/batch-report/latest"):
            assert c.get(url).status_code == status, (url, roles)
        r = c.get("/api/batch-report/latest")
        if status == 200:
            assert "no-store" in r["Cache-Control"] or "no-cache" in r["Cache-Control"]
        run = c.post("/api/batch-report/run", HTTP_X_CSRFTOKEN=csrf(c))
        assert run.status_code == 403  # Viewers may not start the batch job


# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------
UNSAFE = [("/api/analyze", "CRI.Analyst"), ("/api/extract", "CRI.Analyst"), ("/api/predict-spectrum", "CRI.Analyst"),
          ("/api/feedback", "CRI.Analyst"), ("/api/reports", "CRI.Analyst"), ("/api/audit-logs", "CRI.Analyst"),
          ("/api/v2/predict", "CRI.Analyst"), ("/api/indirect-predict", "CRI.Analyst"),
          ("/api/rules/settings", "CRI.RuleAdmin"), ("/api/rules/settings/reset", "CRI.RuleAdmin"),
          ("/api/rules/settings/validate", "CRI.RuleAdmin"), ("/api/presets", "CRI.RuleAdmin"),
          ("/api/crin/analyze", "CRIN.Analyst"), ("/api/crin/extract", "CRIN.Analyst"),
          ("/api/crin/feedback", "CRIN.Analyst"), ("/api/crin/predict-spectrum", "CRIN.Analyst"),
          ("/api/crin/rules/settings", "CRIN.RuleAdmin"), ("/api/crin/rules/settings/reset", "CRIN.RuleAdmin"),
          ("/sso/logout/", "CRI.Viewer")]


@profile()
@pytest.mark.parametrize("url, role", UNSAFE)
def test_unsafe_requests_without_csrf_token_are_rejected(url, role):
    c = signed_in(f"EDAX.{role}")
    r = c.post(url, data="{}", content_type="application/json")
    assert r.status_code == 403 and b"CSRF" in r.content, (url, r.status_code)


@profile()
def test_gate_edits_need_csrf_and_rule_admin():
    c = signed_in("EDAX.CRI.Analyst")
    assert c.put("/api/gates/F4", data="[]", content_type="application/json",
                 HTTP_X_CSRFTOKEN=csrf(c)).status_code == 403
    c = signed_in("EDAX.CRI.RuleAdmin")
    assert c.put("/api/gates/F4", data="[]", content_type="application/json").status_code == 403  # no token


# ---------------------------------------------------------------------------
# sessions, logout, role changes
# ---------------------------------------------------------------------------
@profile()
def test_expired_session_requires_sign_in_again():
    c = signed_in("EDAX.CRI.Viewer")
    assert c.get("/api/history").status_code == 200
    s = c.session
    s.set_expiry(timezone.now() - timedelta(seconds=1))
    s.save()
    assert c.get("/api/history").status_code == 401
    assert c.get("/history/").status_code == 302


@profile()
def test_logout_ends_the_session_and_is_post_only():
    c = signed_in("EDAX.CRI.Viewer")
    assert c.get("/sso/logout/").status_code in (403, 405)
    old = c.cookies[settings.SESSION_COOKIE_NAME].value
    r = c.post("/sso/logout/", HTTP_X_CSRFTOKEN=csrf(c))
    assert r.status_code == 302 and r.url == "/sso/login/" and r["Clear-Site-Data"] == '"storage"'
    assert c.get("/api/history").status_code == 401
    replay = Client()
    replay.cookies[settings.SESSION_COOKIE_NAME] = old
    assert replay.get("/api/history").status_code == 401


# ---------------------------------------------------------------------------
# OpenID Connect flow against the local mock provider
# ---------------------------------------------------------------------------
@pytest.fixture
def idp():
    from tests.oidc_mock import MockOIDCProvider

    views.oidc_client.cache_clear()
    with MockOIDCProvider() as p:
        yield p
    views.oidc_client.cache_clear()


def _sign_in(idp, client=None, next_url="", **claims):
    c = client or Client(enforce_csrf_checks=True)
    start = c.get("/sso/start/" + (f"?next={next_url}" if next_url else ""))
    assert start.status_code == 302 and start.url.startswith(idp.issuer + "/authorize?"), start
    return c, c.get("/sso/callback/?" + idp.authorize(start.url, CALLBACK, **claims))


def test_oidc_sign_in_links_the_stable_subject_and_maps_roles(idp):
    with profile(OIDC_ISSUER=idp.issuer):
        c, r = _sign_in(idp, roles=["EDAX.CRIN.Analyst", "Unrelated.Role"], name="Asha Analyst")
        assert r.status_code == 302 and r.url == "/crin/"
        assert c.session[ROLE_SESSION_KEY] == ["EDAX.CRIN.Analyst"]
        assert c.session[NAME_SESSION_KEY] == "Asha Analyst"
        assert 0 < c.session.get_expiry_age() <= 600
        user = get_user_model().objects.get(pk=c.session["_auth_user_id"])
        assert user.username.startswith("bosch-") and len(user.username) == 6 + 64
        assert c.get("/crin/analyze/").status_code == 200 and c.get("/analyzer/").status_code == 403
        # same subject again: same account; roles follow the new token
        c2, _ = _sign_in(idp, roles=["EDAX.CRI.Viewer"])
        assert c2.session["_auth_user_id"] == c.session["_auth_user_id"]
        assert c2.session[ROLE_SESSION_KEY] == ["EDAX.CRI.Viewer"]
        assert c2.get("/crin/analyze/").status_code == 403  # role removed at the provider
        # safe relative redirect target only
        c3, r3 = _sign_in(idp, next_url="/history/", roles=["EDAX.CRI.Viewer"])
        assert r3.url == "/history/"
        c4, r4 = _sign_in(idp, next_url="https://evil.example/", roles=["EDAX.CRI.Viewer"])
        assert r4.url == "/"


@pytest.mark.parametrize("claims", [
    {"wrong_key": True}, {"aud": "another-client"}, {"nonce": "replayed"}, {"iss": "https://untrusted.example"},
    {"exp": int(time.time()) - 60}, {"roles": None}, {"roles": ["Other.App.Admin"]}, {"sub": ""},
])
def test_failed_oidc_callbacks_do_not_sign_in(idp, claims):
    with profile(OIDC_ISSUER=idp.issuer):
        c, r = _sign_in(idp, **claims)
        assert r.status_code == 403, (claims, r.status_code)
        assert "_auth_user_id" not in c.session
        assert c.get("/api/history").status_code == 401


def test_oidc_callback_rejects_wrong_state_replayed_code_and_unavailable_provider(idp):
    with profile(OIDC_ISSUER=idp.issuer):
        c = Client(enforce_csrf_checks=True)
        start = c.get("/sso/start/")
        query = idp.authorize(start.url, CALLBACK)
        tampered = query.replace("state=", "state=x")
        assert c.get("/sso/callback/?" + tampered).status_code == 403
        assert c.get("/sso/callback/?error=access_denied").status_code == 403
        c2, ok = _sign_in(idp)
        assert ok.status_code == 302
    with profile(OIDC_ISSUER="http://127.0.0.1:9/unreachable"):
        views.oidc_client.cache_clear()
        assert Client().get("/sso/start/").status_code == 503


# ---------------------------------------------------------------------------
# audit identity comes from the session, not from the browser
# ---------------------------------------------------------------------------
@profile()
def test_audit_records_use_the_sso_identity_not_browser_supplied_names():
    from apps.crin.models import CRINAuditLog
    from apps.history.models import AuditLog

    c = signed_in("EDAX.CRI.Analyst", "EDAX.CRIN.Analyst", name="Verified Person", username="bosch-verified")
    r = post_json(c, "/api/audit-logs", {"user": "Mallory", "userRole": "Admin", "action": "x"})
    assert r.status_code == 200
    log = AuditLog.objects.get(id=r.json()["id"])
    assert (log.user_name, log.user_id) == ("Verified Person", "bosch-verified") and "Admin" not in log.user_role
    r = post_json(c, "/api/crin/feedback", {"analyst_name": "Mallory", "analysis_id": "a1",
                                            "confirmed_component": "INJECTOR_BODY"})
    assert r.status_code in (200, 201), r.content
    entry = CRINAuditLog.objects.using("crin").order_by("-timestamp").first()
    assert entry.user_name == "Verified Person" and entry.user_id == "bosch-verified"
    post_json(c, "/api/analyze", {"spectra": SPECTRA})
    last = AuditLog.objects.order_by("-timestamp").first()
    assert last.user_name == "Verified Person"


# ---------------------------------------------------------------------------
# confidentiality headers, health
# ---------------------------------------------------------------------------
@profile()
def test_responses_with_data_are_not_cached():
    c = signed_in("EDAX.CRI.Viewer", "EDAX.CRIN.Viewer")
    for url in ("/history/", "/api/history", "/crin/history/", "/api/crin/history", "/reports/"):
        r = c.get(url)
        assert r.status_code == 200 and "no-store" in r["Cache-Control"], url


@profile()
def test_health_is_public_and_reveals_no_paths_or_settings():
    r = Client().get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and all(isinstance(v, bool) for v in body["checks"].values())
    text = r.content.decode()
    for secret in (str(settings.BASE_DIR), "test-secret", "edax-test-client", ".db", "sqlite"):
        assert secret not in text
    crin = Client().get("/api/crin/health")
    assert crin.status_code == 200 and crin.json()["checks"]["database_crin"] is True


def test_health_reports_unwritable_storage_as_degraded(tmp_path):
    blocker = tmp_path / "file-not-dir"
    blocker.write_text("x")
    with override_settings(EDAX_DATA_DIR=blocker / "sub", EDAX_OUTPUT_DIR=blocker / "out"):
        r = Client().get("/api/health")
        assert r.status_code == 503 and r.json()["checks"]["storage_writable"] is False


# ---------------------------------------------------------------------------
# backup and restore
# ---------------------------------------------------------------------------
def test_backup_and_restore_round_trip(tmp_path):
    from apps.crin.models import CRINRuleSet
    from apps.rules.models import CRIRuleSet
    from services.rules import ruleset as R

    out = tmp_path / "outputs"
    out.mkdir()
    (out / "historic_batch_latest.xlsx").write_bytes(b"synthetic workbook")
    with override_settings(EDAX_OUTPUT_DIR=out, MEDIA_ROOT=tmp_path / "media"):
        keep_cri = R.save_ruleset("cri", {"engine": "rule_engine"}, user="before")["version"]
        keep_crin = R.save_ruleset("crin", {"engine": "rule_engine"}, user="before")["version"]
        call_command("backup_data", "--dest", str(tmp_path / "bk"))
        backup = next((tmp_path / "bk").iterdir())
        manifest = json.loads((backup / "manifest.json").read_text())
        assert set(manifest["databases"]) == {"default", "crin"} and "outputs/historic_batch_latest.xlsx" in manifest["files"]
        # changes after the backup
        R.save_ruleset("cri", {"engine": "combined"}, user="after")
        R.save_ruleset("crin", {"engine": "combined"}, user="after")
        (out / "historic_batch_latest.xlsx").write_bytes(b"changed")
        # verification only without --yes
        with pytest.raises(Exception, match="--yes"):
            call_command("restore_data", "--from", str(backup))
        call_command("restore_data", "--from", str(backup), "--yes")
        assert CRIRuleSet.objects.filter(is_active=True).get().version == keep_cri
        assert CRINRuleSet.objects.using("crin").filter(is_active=True).get().version == keep_crin
        assert not CRIRuleSet.objects.filter(created_by="after").exists()
        assert (out / "historic_batch_latest.xlsx").read_bytes() == b"synthetic workbook"
        assert list(Path(settings.DATABASES["default"]["NAME"]).parent.glob("*.pre-restore-*"))
        # a tampered backup is refused before anything changes
        (backup / "databases" / "crin.sqlite3").write_bytes(b"tampered")
        with pytest.raises(Exception, match="does not match the manifest"):
            call_command("restore_data", "--from", str(backup), "--yes")
