# Bosch deployment: sign-in, access control and data protection

`config.settings_bosch` is the profile for company-approved hosting. It is independent of the
default settings and of the public Render demo (`deploy/render`). Everything below applies only
to this profile; the default profile (local development) has no sign-in.

## 1. Open items for Bosch IT

The local integration is complete and tested against a mock provider. These points still need
Bosch IT's answer before go-live. None of them was verified against a live Bosch service.

| # | Question | What this implementation assumes |
|---|---|---|
| 1 | Which identity provider and protocol does Bosch approve for this app (OpenID Connect, SAML, or an identity gateway)? | OpenID Connect, authorization code flow with PKCE (S256), confidential web client. If Bosch requires SAML or a gateway, only `apps/security/views.py` changes (see section 7); the roles, policy, audit and storage controls stay. |
| 2 | Exact issuer URL and discovery document | `BOSCH_OIDC_ISSUER` is compared exactly with the `iss` claim; discovery is read from `<issuer>/.well-known/openid-configuration`. |
| 3 | Client registration | Confidential client; client ID and secret supplied by Bosch; secret in the approved secret manager. |
| 4 | Callback URL | `https://<app-host>/sso/callback/`, registered exactly. |
| 5 | How are the application roles delivered? | A `roles` array in the **ID token** with the values in section 3. Bosch must create these app roles or groups and map them. If roles arrive in another claim (for example `groups`), the claim name and value mapping in `callback()` need a small change. |
| 6 | Is the subject (`sub`) stable and unique per person for this issuer? | Yes. Accounts are keyed on `sha256(issuer, sub)`. If Bosch recommends another identifier (for example an object ID claim), replace `sub` in `callback()`. |
| 7 | Is "CIA" also the name of a Bosch internal service? | Not assumed. In this guide CIA means Confidentiality, Integrity, Availability. If Bosch has an internal "CIA" service with integration requirements (for example central audit or classification), those requirements are not implemented; please supply them. |
| 8 | Approved log and audit system, and the log forwarding method | The application writes security events to standard output (section 5). |
| 9 | Approved persistent storage, backup target and retention | `BOSCH_DATA_DIR` on a persistent volume; backup commands in section 6. |
| 10 | Reverse proxy: TLS termination, upload size limit, access-log masking of the callback query | Section 4. |
| 11 | Data classification of real reports and where they may be processed | Real Bosch reports must stay on approved infrastructure. This repository contains no Bosch data apart from the sample reports already in `data/reports/`; check whether those may stay in the repository. |
| 12 | Single sign-out at the provider | Sign-out ends only the EDAX session. |

## 2. Identity provider setup

- Register a confidential web application with the redirect URI `https://<app-host>/sso/callback/`.
- Scopes: `openid` only. The ID token should carry `sub`, `iss`, `aud` (the client ID), `exp`,
  `nonce`, `roles`, and (optional) `name`, shown in the audit trail.
- Require assignment to the application, so only users with a role can sign in.
- The application validates the ID token (signature against the provider's JWKS, audience,
  expiry, nonce, issuer pinned to `BOSCH_OIDC_ISSUER`) and the PKCE verifier. A user without
  a recognised role is refused.

## 3. Roles

Roles are per workspace and independent: a role in CRI gives no access to CRIN.

| Role value | Allowed |
|---|---|
| `EDAX.CRI.Viewer`, `EDAX.CRIN.Viewer` | Read history, results and reports of that workspace |
| `EDAX.CRI.Analyst`, `EDAX.CRIN.Analyst` | Viewer, plus upload, extraction, prediction, feedback, audit-note entry, and starting the batch workbook job (needs both workspaces) |
| `EDAX.CRI.RuleAdmin`, `EDAX.CRIN.RuleAdmin` | Analyst, plus save, validate, reset, activate and roll back rule sets; edit ratio gates and presets (CRI); open the settings pages and the audit log |

Exports containing both workspaces (`/api/batch-report/latest`, `/api/crin/batch-report/latest`,
`/api/batch-report/run`) require the role in **both** workspaces.

Every route and method has an explicit entry in `apps/security/middleware.py` (`POLICY`).
A route that is not listed is denied; `tests/test_bosch_security.py` fails when a route has no
entry. These legacy writes are **disabled** in this profile because they edit the local user
list or the knowledge files shipped with the release, which are neither versioned nor on
persistent storage: user management (`/api/users`), `PUT/POST` on `/api/families`,
`/api/components`, `/api/indirect-kb` and `/api/crin/components`. Use the versioned rule
sets instead. Django admin (`/admin/`) is denied for everyone.

**Role changes.** Roles are read from the ID token at sign-in and kept in the session. A
removed role takes effect at the next sign-in; the session ends at the earlier of the ID
token expiry and `BOSCH_SESSION_MAX_SECONDS` (default 3600). For faster revocation shorten
that value or disable the user at the provider.

## 4. Deployment settings

Set through the host's environment or secret manager. Nothing is read from a file in the
repository.

| Variable | Required | Value |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | yes | `config.settings_bosch` |
| `DJANGO_SECRET_KEY` | yes | Random secret, unique per deployment |
| `BOSCH_APP_ORIGIN` | yes | Approved HTTPS origin without a path, for example `https://edax.example.bosch.com` |
| `BOSCH_OIDC_ISSUER` | yes | Exact issuer of the discovery document (HTTPS) |
| `BOSCH_OIDC_CLIENT_ID` | yes | Client ID |
| `BOSCH_OIDC_CLIENT_SECRET` | yes | Client secret (secret manager) |
| `BOSCH_DATA_DIR` | yes | Existing absolute directory on persistent storage (section 6) |
| `BOSCH_TRUST_HTTPS_PROXY` | no | `1` only if a trusted proxy strips incoming `X-Forwarded-Proto` and sets it |
| `BOSCH_SESSION_MAX_SECONDS` | no | Upper bound of a session, default `3600` |
| `BOSCH_MAX_UPLOAD_MB` | no | Largest accepted upload, default `25` |
| `BOSCH_HSTS_SECONDS` | no | `Strict-Transport-Security` max-age, default `31536000` |

The callback path is `/sso/callback/`; the other session routes are `/sso/login/`,
`/sso/start/` and `POST /sso/logout/`.

Install and start:

```bash
pip install -r requirements.txt            # includes Authlib and requests
python manage.py migrate
python manage.py migrate --database=crin
python manage.py collectstatic --noinput
gunicorn config.wsgi:application --bind 127.0.0.1:8000   # behind the approved proxy
```

The proxy must: terminate TLS, route only HTTPS to the application, serve the collected
static files (`staticfiles/`) directly, enforce the same upload limit as `BOSCH_MAX_UPLOAD_MB`,
and keep the query string of `/sso/callback/` out of its access logs. `/media/` is not
served to browsers by the proxy; uploads are processed and not exposed.

Session and browser protections in this profile: `__Host-` session cookie (Secure, HttpOnly,
SameSite=Lax), session rotated at sign-in, CSRF token required on **every** unsafe request
(including the legacy JSON endpoints, which are `csrf_exempt` in the default profile),
HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, same-origin referrer and
opener policies, and `Cache-Control: no-store` on every response except the health checks.
Sign-out is a POST with CSRF and sends `Clear-Site-Data: "storage"`.

## 5. CIA controls

### Confidentiality

- Workspace roles are enforced on the server for every route (section 3); the browser's
  hiding of buttons is not relied on.
- Reports, history, results and exports are returned with `no-store` headers.
- No report or history data is in `static/` (only code, styles and images). Uploaded files are
  processed in memory; generated workbooks are in `BOSCH_DATA_DIR/outputs`, outside the web root.
- Logs: the `edax.*` loggers write access decisions and change events (user id, workspace,
  route, status) and never request bodies, compositions or file names. The application's
  prediction and audit chatter (`dhatu_bodh.*`) is limited to warnings in this profile.
- Keep real Bosch reports, databases and backups on approved infrastructure only. Use the
  synthetic or sample data in this repository for tests.

### Integrity

- The actor of every audit record comes from the SSO session (stable id
  `bosch-<sha256(issuer, sub)>`, display name from the ID token, roles), not from the
  browser. The legacy endpoints that accepted `analyst_name`, `created_by`, `user`/`userRole`
  (`/api/audit-logs`, `/api/feedback`, `/api/crin/feedback`, `/api/reports`, `/api/presets`)
  now ignore those fields when a user is signed in.
- Each rule save, reset, activation and roll-back writes one **append-only** change event
  (`cri_rule_change_events` in `spectral_lab.db`, `crin_rule_change_events` in `crin_lab.db`):
  time, workspace, action (`save`, `reset`, `activate`, `rollback`), version, previous
  version, checksum, actor id, name, roles, and whether the actor was verified. Rows cannot be
  updated or deleted through the application. Read them with `GET /api/rules/settings/versions`
  (`changes`) or `GET /api/crin/rules/settings/versions`.
- Rule versions stay immutable and keep their history; activation switches the active
  version in one transaction. Prediction behaviour is unchanged (the representative predictions
  equal those of `main`).

### Availability

- Both databases, uploads and generated workbooks live under `BOSCH_DATA_DIR`:

  | Path | Content |
  |---|---|
  | `$BOSCH_DATA_DIR/spectral_lab.db` | CRI database |
  | `$BOSCH_DATA_DIR/crin_lab.db` | CRIN database |
  | `$BOSCH_DATA_DIR/media/` | uploads |
  | `$BOSCH_DATA_DIR/outputs/` | batch workbooks |

  Mount this directory on persistent, backed-up storage. The knowledge and model files are
  part of the release image (read-only) and are not written at runtime in this profile.
- `GET /api/health` and `GET /api/crin/health` are public and return `200` with
  `{"status": "ok", "checks": {...}}` when both databases answer, the model and knowledge
  files exist, and the data and output directories are writable; otherwise `503` with
  `"status": "degraded"` and the failed check. They return no report data, paths, settings
  or error text. Use them as the readiness probe.

## 6. Backup and restore

Backup (can run while the service is running; uses SQLite's online backup API):

```bash
python manage.py backup_data --dest /backup/edax
```

This creates `/backup/edax/edax-backup-<UTC time>/` with `databases/cri.sqlite3`,
`databases/crin.sqlite3`, copies of `outputs/` and `media/`, and `manifest.json` (SHA-256 of
every file, applied migrations, row counts). Copy the folder to the approved backup target.
Run it at least daily and before each upgrade.

Restore (stop the service first):

```bash
python manage.py restore_data --from /backup/edax/edax-backup-<UTC time>            # verify only
python manage.py restore_data --from /backup/edax/edax-backup-<UTC time> --yes      # replace
python manage.py migrate && python manage.py migrate --database=crin                # if the app is newer
```

The restore checks every file against the manifest and both databases with SQLite's
integrity check before changing anything, keeps the current databases as
`<name>.pre-restore-<time>`, restores, and checks again. Every restore leaves one `<name>.pre-restore-<time>` copy per database next to the live
files; delete old copies after checking the restored data. A round trip is covered by
`test_backup_and_restore_round_trip` and was repeated on a fresh checkout with real
databases. Run a restore into a staging copy after setup and after
each upgrade.

## 7. If Bosch requires SAML or an identity gateway

Replace the `start` and `callback` views in `apps/security/views.py` with the SAML
assertion-consumer or gateway-header handling. Keep what follows after sign-in unchanged:
create or find the account from the provider's stable identifier, store the roles in
`request.session["bosch_oidc_roles"]` and the display name in
`request.session["bosch_display_name"]`, set the session expiry, and redirect. If a gateway
authenticates the user and forwards identity in headers, accept those headers only from the
gateway's network address and strip them at the edge.

## 8. Go-live checklist

1. Items 1-12 in section 1 answered, and the settings in section 4 set.
2. `python manage.py check --deploy` with the real settings. Expected remaining messages: W003 (it does not recognise `EnforcedCsrfMiddleware`, a subclass of Django's CSRF middleware that enforces the token on every unsafe request), and W005/W021 (HSTS `includeSubDomains` and preload; enable them only if Bosch confirms every subdomain is HTTPS-only). W009 means the secret key is too short or not random.
3. Migrations for both databases applied; `/api/health` returns 200 behind the proxy.
4. Test with a real Bosch test account for each role in each workspace (the automated tests
   use a local mock provider, not a Bosch service).
5. Backup and restore tested on the real storage.
6. Logs reach the approved audit system.

## 9. How this was tested

| Check | Where | What it covers |
|---|---|---|
| `tests/test_bosch_security.py` (48 tests) | pytest | route policy, anonymous, wrong workspace, Viewer / Analyst / Rule Admin, combined exports, CSRF on every unsafe request, expired session, logout and replay, role removal at the next sign-in, OIDC flow with a local mock provider (PKCE, state, nonce, audience, issuer, signature, expiry, roles, subject), audit identity, no-store headers, health, backup and restore |
| `tests/e2e_bosch_server.py` | against a running server | the same flows over real HTTP on a fresh clone, with `tests.settings_bosch_e2e` (loopback mock issuer; the production profile still requires an HTTPS issuer) |
| Full suite | pytest | the application tests of `main` still pass on this branch |

The identity provider in all of these is a local mock (`tests/oidc_mock.py`) and all report data
is synthetic. Nothing here was run against a Bosch identity service.
