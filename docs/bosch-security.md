# Bosch SSO and EDAX access

The Bosch settings profile is intended for company-approved hosting. The existing default settings and separate Render demo branch are independent of this profile.

## Identity provider

Ask Bosch IT to confirm whether its preferred service exposes OpenID Connect. This implementation uses the authorization code flow with PKCE and a confidential web client. If Bosch requires SAML or an identity gateway, the login integration needs to follow that service's requirements.

Register the exact HTTPS callback `https://<app-host>/sso/callback/`. Configure the identity provider to emit app roles in the **ID token**. Assign Bosch groups to the app roles below. For Microsoft Entra, use the specific tenant's v2 issuer and require assignment to the enterprise application.

| App role values | Access |
| --- | --- |
| `EDAX.CRI.Viewer`, `EDAX.CRIN.Viewer` | View the assigned workspace and its reports and history |
| `EDAX.CRI.Analyst`, `EDAX.CRIN.Analyst` | Viewer access, plus extraction, prediction and feedback |
| `EDAX.CRI.RuleAdmin`, `EDAX.CRIN.RuleAdmin` | Analyst access, plus rule and knowledge changes in the assigned workspace |

A combined historical workbook contains both workspaces and requires roles in both. Sign-out ends the EDAX session. The identity provider's separate sign-out flow can be configured after Bosch confirms its requirements. EDAX checks access again on the next sign-in, and its session expires at the earlier of one hour or the ID token's expiry.

## Django deployment

Set these values through the host's environment or secret manager.

| Variable | Value |
| --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings_bosch` |
| `DJANGO_SECRET_KEY` | Deployment-specific random secret |
| `BOSCH_APP_ORIGIN` | Approved HTTPS origin, without a path |
| `BOSCH_OIDC_ISSUER` | Exact issuer from the approved OIDC discovery document |
| `BOSCH_OIDC_CLIENT_ID`, `BOSCH_OIDC_CLIENT_SECRET` | Registered app's client ID and secret |
| `BOSCH_DATA_DIR` | Existing writable absolute directory on persistent storage |
| `BOSCH_TRUST_HTTPS_PROXY` | Set to `1` only when the trusted proxy strips incoming forwarded headers and sets `X-Forwarded-Proto` |

Run `python manage.py migrate` and `python manage.py migrate --database=crin`, then `python manage.py collectstatic --noinput`. The approved production server should serve collected static assets, only route HTTPS traffic to application endpoints, and apply its report upload size limit. Keep the OIDC callback query string out of proxy and server access logs.

Forward the application's security logs to Bosch's approved audit system. Rule versions also retain the authenticated actor for saves and resets. Back up both SQLite databases using a consistent SQLite backup mechanism, and test a restore. Include editable knowledge-base files in the backup if the deployment permits file-based edits. Monitor `/api/health` and exercise a signed-in workflow in staging before go-live.
