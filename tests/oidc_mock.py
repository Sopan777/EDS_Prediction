"""
tests/oidc_mock.py
==================
Local OpenID Connect provider for the Bosch SSO tests (no network, no real identities).

Serves discovery, JWKS and a token endpoint on 127.0.0.1. ``authorize(query, ...)``
plays the user's sign-in at the provider: it checks the authorization request (client,
redirect URI, PKCE S256 challenge, nonce, state) and returns the callback query. The
token endpoint checks the client secret and the PKCE verifier and returns an RS256-signed
ID token. Options let a test break one property (signature key, audience, nonce, issuer,
expiry, roles) to check that the application rejects it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode

from joserfc import jwk, jwt


class MockOIDCProvider:
    def __init__(self, client_id="edax-test-client", client_secret="test-secret", port=0):
        self.client_id, self.client_secret = client_id, client_secret
        self.key = jwk.RSAKey.generate_key(2048, parameters={"kid": "edax-test-1"})
        self.other_key = jwk.RSAKey.generate_key(2048, parameters={"kid": "edax-test-1"})
        self.codes = {}
        self.server = ThreadingHTTPServer(("127.0.0.1", port), self._handler())
        self.issuer = f"http://127.0.0.1:{self.server.server_address[1]}/tenant"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    # --- the user's sign-in at the provider -----------------------------------------
    def authorize(self, location: str, redirect_uri: str, *, sub="user-123", roles=("EDAX.CRI.Analyst",),
                  name="Test Analyst", **claim_overrides) -> str:
        query = parse_qs(location.split("?", 1)[1])
        q = {k: v[0] for k, v in query.items()}
        assert q["response_type"] == "code" and q["client_id"] == self.client_id
        assert q["redirect_uri"] == redirect_uri
        assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) >= 43
        assert "openid" in q["scope"].split() and q.get("nonce") and q.get("state")
        code = secrets.token_urlsafe(16)
        self.codes[code] = {"challenge": q["code_challenge"], "nonce": q["nonce"], "sub": sub,
                            "roles": list(roles) if roles is not None else None, "name": name,
                            "redirect_uri": redirect_uri, "overrides": claim_overrides}
        return urlencode({"code": code, "state": q["state"]})

    # --- HTTP endpoints ----------------------------------------------------------------
    def _id_token(self, rec):
        now = int(time.time())
        claims = {"iss": self.issuer, "aud": self.client_id, "sub": rec["sub"], "nonce": rec["nonce"],
                  "iat": now, "exp": now + 600, "name": rec["name"]}
        if rec["roles"] is not None:
            claims["roles"] = rec["roles"]
        ov = dict(rec["overrides"])
        key = self.other_key if ov.pop("wrong_key", False) else self.key
        claims.update(ov)
        return jwt.encode({"alg": "RS256", "kid": "edax-test-1"}, claims, key)

    def _handler(self):
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _json(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/tenant/.well-known/openid-configuration":
                    base = provider.issuer
                    return self._json(200, {
                        "issuer": base, "authorization_endpoint": base + "/authorize",
                        "token_endpoint": base + "/token", "jwks_uri": base + "/jwks",
                        "response_types_supported": ["code"], "subject_types_supported": ["public"],
                        "id_token_signing_alg_values_supported": ["RS256"],
                        "code_challenge_methods_supported": ["S256"],
                    })
                if self.path == "/tenant/jwks":
                    return self._json(200, {"keys": [provider.key.as_dict(private=False)]})
                return self._json(404, {"error": "not_found"})

            def do_POST(self):
                if self.path != "/tenant/token":
                    return self._json(404, {"error": "not_found"})
                form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                auth = self.headers.get("Authorization", "")
                if auth.startswith("Basic "):
                    cid, _, secret = base64.b64decode(auth[6:]).decode().partition(":")
                else:
                    cid, secret = form.get("client_id", ""), form.get("client_secret", "")
                if cid != provider.client_id or secret != provider.client_secret:
                    return self._json(401, {"error": "invalid_client"})
                rec = provider.codes.pop(form.get("code", ""), None)
                if rec is None or form.get("redirect_uri") != rec["redirect_uri"]:
                    return self._json(400, {"error": "invalid_grant"})
                digest = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
                if digest.rstrip(b"=").decode() != rec["challenge"]:
                    return self._json(400, {"error": "invalid_grant", "error_description": "PKCE verification failed"})
                return self._json(200, {"access_token": secrets.token_urlsafe(16), "token_type": "Bearer",
                                        "expires_in": 600, "id_token": provider._id_token(rec)})

        return Handler
