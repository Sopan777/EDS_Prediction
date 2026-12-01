"""
Bosch deployment profile. Activate with DJANGO_SETTINGS_MODULE=config.settings_bosch.

Sign-in with the Bosch identity provider (OpenID Connect, apps/security), server-side
workspace roles, CSRF on every unsafe request, secure sessions, and all writable data
(both databases, generated workbooks, uploads) under BOSCH_DATA_DIR on persistent
storage. Every value comes from the environment or the approved secret manager; see
docs/bosch-security.md for the full list.
"""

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
# "__Host-" cookies are only sent over HTTPS, to this exact host, for every path.
SESSION_COOKIE_NAME = "__Host-edax_session"
# Upper bound of a session; the ID token's expiry is used when it is earlier.
BOSCH_SESSION_MAX_SECONDS = int(os.environ.get("BOSCH_SESSION_MAX_SECONDS", "3600"))
SESSION_COOKIE_AGE = BOSCH_SESSION_MAX_SECONDS
SECURE_HSTS_SECONDS = int(os.environ.get("BOSCH_HSTS_SECONDS", "31536000"))
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# Largest accepted report upload (default 25 MB); the proxy should enforce the same limit.
_max_upload = int(os.environ.get("BOSCH_MAX_UPLOAD_MB", "25")) * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = FILE_UPLOAD_MAX_MEMORY_SIZE = _max_upload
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
EDAX_DATA_DIR = data_root
EDAX_OUTPUT_DIR = data_root / "outputs"

MIDDLEWARE = [
    "apps.security.middleware.EnforcedCsrfMiddleware"
    if middleware == "django.middleware.csrf.CsrfViewMiddleware" else middleware
    for middleware in base.MIDDLEWARE
    if middleware != "services.audit.terminal_logger.ColoredRequestLoggingMiddleware"
]
_auth = MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware")
MIDDLEWARE.insert(_auth + 1, "services.audit.identity.ActorContextMiddleware")
MIDDLEWARE += ["apps.security.middleware.WorkspaceAccessMiddleware"]

# Logs: access decisions and rule changes (edax.security) at INFO; the application's
# prediction and audit chatter (dhatu_bodh.*) only at WARNING, so compositions and
# report names do not reach the log store. Forward stdout to the approved log system.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "edax": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        "dhatu_bodh": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}
