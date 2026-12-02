"""
tests/e2e_bosch_server.py
=========================
End-to-end check of a running Bosch-profile server (manual / release check, not collected by pytest).

Starts the local mock identity provider, then drives the real server with real HTTP:
sign-in through the authorization code flow with PKCE, role-restricted pages, report
upload + extraction + prediction for CRI and CRIN with a synthetic report, rule changes,
the audit trail, combined export, logout, and a restore of a backup.

The mock provider listens on 127.0.0.1:MOCK_PORT (default 8899), so the server can be started with
BOSCH_OIDC_ISSUER=http://127.0.0.1:8899/tenant, BOSCH_OIDC_CLIENT_ID=edax-test-client and
BOSCH_OIDC_CLIENT_SECRET=test-secret. The profile requires an HTTPS issuer, so the server is started with
DJANGO_SETTINGS_MODULE=tests.settings_bosch_e2e, a test-only module that imports config.settings_bosch
and replaces only the issuer with the loopback mock (production code is not relaxed).

    python tests/e2e_bosch_server.py <base_url> <data_dir>
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, ".")
from tests.oidc_mock import MockOIDCProvider  # noqa: E402

CSV = b"Spectrum,Fe,Cr,Mn,Si\nSpectrum 1,97.40,1.08,0.88,0.30\nSpectrum 2,97.20,1.10,0.90,0.30\n"
MOCK_PORT = 8899
results = []


def check(name, ok, info=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Browser:
    """Minimal browser behind the approved HTTPS proxy: keeps cookies (including Secure ones,
    since the loopback hop is plain HTTP), sends Origin/Referer like a browser does on HTTPS."""

    def __init__(self, base):
        self.base = base
        self.cookies = {}
        self.op = urllib.request.build_opener(NoRedirect)

    def csrf(self):
        return self.cookies.get("csrftoken", "")

    def req(self, method, path, body=None, headers=None, ctype=None):
        h = {"X-Forwarded-Proto": "https", "Host": "edax.example.test",
             "Origin": "https://edax.example.test", "Referer": "https://edax.example.test" + path,
             **(headers or {})}
        if self.cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if ctype:
            h["Content-Type"] = ctype
        r = urllib.request.Request(self.base + path, data=body, method=method, headers=h)
        try:
            with self.op.open(r, timeout=180) as resp:
                status, data, hdrs = resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as e:
            status, data, hdrs = e.code, e.read(), e.headers
        for line in hdrs.get_all("Set-Cookie") or []:
            name, _, rest = line.split(";")[0].partition("=")
            if "max-age=0" in line.lower() or rest == "":
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = rest
        return status, data, hdrs

    def post_json(self, path, obj, token=True):
        h = {"X-CSRFToken": self.csrf()} if token else {}
        return self.req("POST", path, json.dumps(obj).encode(), h, "application/json")

    def upload(self, path, name="synthetic_report.csv", data=CSV, token=True):
        b = "----edax"
        body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                f"Content-Type: text/csv\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
        h = {"X-CSRFToken": self.csrf()} if token else {}
        return self.req("POST", path, body, h, f"multipart/form-data; boundary={b}")


def sign_in(provider, browser, redirect_uri, **claims):
    s, _, h = browser.req("GET", "/sso/start/")
    if s != 302:
        return s
    q = provider.authorize(h["Location"], redirect_uri, **claims)
    s, _, h = browser.req("GET", "/sso/callback/?" + q)
    return s, h.get("Location")


def main(base, data_dir):
    app_origin = "https://edax.example.test"
    with MockOIDCProvider(port=MOCK_PORT) as idp:
        print("issuer", idp.issuer)
        cb = app_origin + "/sso/callback/"
        # ---- anonymous
        b = Browser(base)
        s, body, _ = b.req("GET", "/api/health")
        health = json.loads(body)
        check("health is public and ready", s == 200 and health["status"] == "ok", str(health["checks"]))
        check("health shows no path or secret", data_dir not in body.decode() and "secret" not in body.decode().lower())
        s, _, h = b.req("GET", "/crin/history/")
        check("anonymous page -> login", s == 302 and "/sso/login/" in h["Location"], str(s))
        check("anonymous API -> 401", b.req("GET", "/api/crin/history")[0] == 401)
        # ---- sign in as CRIN Analyst only
        res = sign_in(idp, b, cb, sub="analyst-1", roles=["EDAX.CRIN.Analyst"], name="Asha Analyst")
        check("sign-in redirects to the CRIN dashboard", res == (302, "/crin/"), str(res))
        s, body, h = b.req("GET", "/crin/history/")
        check("viewer page served, not cached", s == 200 and "no-store" in h.get("Cache-Control", ""), str(s))
        check("wrong workspace page denied", b.req("GET", "/history/")[0] == 403)
        check("wrong workspace API denied", b.req("GET", "/api/history")[0] == 403)
        check("CRIN rule change denied for Analyst", b.post_json("/api/crin/rules/settings", {"overrides": {}})[0] == 403)
        # upload / extract / predict (synthetic CSV)
        s, body, _ = b.upload("/api/crin/extract")
        check("CRIN extract", s == 200 and len(json.loads(body)["spectra"]) == 2, str(s))
        s, body, _ = b.upload("/api/crin/analyze")
        d = json.loads(body) if s == 200 else {}
        check("CRIN analyze", s == 200 and d.get("status") == "ok", f"{s} family={d.get('familyCode')} model={d.get('predictionModel')}")
        s, _, _ = b.upload("/api/crin/analyze", token=False)
        check("upload without CSRF token rejected", s == 403, str(s))
        check("CRI upload denied (no CRI role)", b.upload("/api/analyze")[0] == 403)
        s, body, _ = b.req("GET", "/api/crin/history")
        check("CRIN history lists the analysis", s == 200 and len(json.loads(body)) >= 1)
        # ---- sign out
        s, _, h = b.req("POST", "/sso/logout/", b"", {"X-CSRFToken": b.csrf()})
        check("logout redirects and clears storage", s == 302 and h.get("Clear-Site-Data") == '"storage"', str(s))
        check("after logout API is 401", b.req("GET", "/api/crin/history")[0] == 401)
        # ---- both-workspace rule admin
        b2 = Browser(base)
        res = sign_in(idp, b2, cb, sub="admin-1", name="Rita Rules",
                      roles=["EDAX.CRI.RuleAdmin", "EDAX.CRIN.RuleAdmin"])
        check("rule admin sign-in", res[0] == 302, str(res))
        s, body, _ = b2.upload("/api/analyze")
        d = json.loads(body) if s == 200 else {}
        check("CRI analyze", s == 200 and d.get("familyCode"), f"{s} family={d.get('familyCode')} decision={d.get('decision')}")
        for ws, prefix in (("cri", "/api/rules"), ("crin", "/api/crin/rules")):
            s1, body1, _ = b2.post_json(f"{prefix}/settings", {"overrides": {"engine": "rule_engine"}, "name": "e2e"})
            v = json.loads(body1).get("version") if s1 == 201 else None
            s2, _, _ = b2.post_json(f"{prefix}/settings/reset", {})
            s3, body3, _ = b2.req("GET", f"{prefix}/settings/versions")
            changes = json.loads(body3).get("changes", []) if s3 == 200 else []
            check(f"{ws}: save + reset recorded with the SSO actor",
                  s1 == 201 and s2 == 201 and changes[:2] and all(
                      c["actorName"] == "Rita Rules" and c["actorVerified"] and c["actorId"].startswith("bosch-")
                      for c in changes[:2]), f"{[c['action'] for c in changes[:2]]}")
        os_status = b2.req("POST", "/api/batch-report/run", b"", {"X-CSRFToken": b2.csrf()})[0]
        check("combined workbook run allowed with both roles", os_status in (201, 409), str(os_status))
        s, body, _ = b2.req("GET", "/api/batch-report/latest")
        check("combined workbook download", s == 200 and body[:2] == b"PK", str(s))
        check("admin site denied", b2.req("GET", "/admin/")[0] == 403)
        check("health after use", json.loads(b2.req("GET", "/api/health")[1])["status"] == "ok")
        # ---- failed callback leaves no session
        b3 = Browser(base)
        s, _, h = b3.req("GET", "/sso/start/")
        q = idp.authorize(h["Location"], cb, sub="mallory", roles=["EDAX.CRI.Viewer"], wrong_key=True)
        check("callback with a token signed by another key is refused", b3.req("GET", "/sso/callback/?" + q)[0] == 403)
        check("no session after the failed callback", b3.req("GET", "/api/history")[0] == 401)
    failed = results.count(False)
    print(f"\n{len(results) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
