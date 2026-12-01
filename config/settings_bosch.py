"""Company deployment settings. Activate with DJANGO_SETTINGS_MODULE=config.settings_bosch."""

import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from . import settings as base
from .settings import *  # noqa: F403


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise ImproperlyConfigured(f"{name} is required for Bosch SSO")
    return value


def https_url(name, *, origin_only=False):
    value = required(name).rstrip("/")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment or (origin_only and parsed.path)):
        raise ImproperlyConfigured(f"{name} must be an HTTPS {'origin' if origin_only else 'URL'}")
    return value


SECRET_KEY = required("DJANGO_SECRET_KEY")
DEBUG = False
APP_ORIGIN = https_url("BOSCH_APP_ORIGIN", origin_only=True)
ALLOWED_HOSTS = [urlsplit(APP_ORIGIN).hostname]
CSRF_TRUSTED_ORIGINS = [APP_ORIGIN]
OIDC_ISSUER = https_url("BOSCH_OIDC_ISSUER")
OIDC_CLIENT_ID = required("BOSCH_OIDC_CLIENT_ID")
OIDC_CLIENT_SECRET = required("BOSCH_OIDC_CLIENT_SECRET")

# Set only when a trusted proxy strips incoming Forwarded headers and sets this one.
if os.environ.get("BOSCH_TRUST_HTTPS_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_REDIRECT_EXEMPT = [r"^api/health$"]
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
LOGIN_URL = "bosch_login"
ROOT_URLCONF = "config.urls_bosch"

data_root = Path(required("BOSCH_DATA_DIR"))
if not data_root.is_absolute() or not data_root.is_dir():
    raise ImproperlyConfigured("BOSCH_DATA_DIR must point to an existing absolute directory")
DATABASES = {
    alias: {**database, "NAME": data_root / Path(database["NAME"]).name}
    for alias, database in base.DATABASES.items()
}
MEDIA_ROOT = data_root / "media"

MIDDLEWARE = [
    "apps.security.middleware.EnforcedCsrfMiddleware"
    if middleware == "django.middleware.csrf.CsrfViewMiddleware" else middleware
    for middleware in base.MIDDLEWARE
    if middleware != "services.audit.terminal_logger.ColoredRequestLoggingMiddleware"
]
MIDDLEWARE += ["apps.security.middleware.WorkspaceAccessMiddleware"]
