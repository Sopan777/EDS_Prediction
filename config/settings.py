"""
Django settings for Spectral Lab - MaterialID project.
"""

import os
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-spectral-lab-materialid-key-v2.4-deterministic-scoring-platform'
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DJANGO_DEBUG', 'True') == 'True'

ALLOWED_HOSTS = ['*']

CSRF_TRUSTED_ORIGINS = [
    'http://localhost:8000',
    'http://127.0.0.1:8000',
    'http://localhost:8001',
    'http://127.0.0.1:8001',
    'http://localhost:8080',
    'http://127.0.0.1:8080',
    'http://localhost:5000',
    'http://127.0.0.1:5000',
]

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Domain apps
    'apps.analyzer.apps.AnalyzerConfig',
    'apps.knowledge.apps.KnowledgeConfig',
    'apps.history.apps.HistoryConfig',
    'apps.users.apps.UsersConfig',
    'apps.reports.apps.ReportsConfig',
    'apps.feedback.apps.FeedbackConfig',
    'apps.crin.apps.CRINConfig',
    'apps.rules.apps.RulesConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'services.audit.terminal_logger.ColoredRequestLoggingMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Database: Using existing SQLite database 'spectral_lab.db' for CRI and 'crin_lab.db' for CRIN
# TEST.NAME: file-based test databases (pytest-django creates and migrates
# them). File-based, not in-memory, so the raw sqlite3 connections opened by
# database.py reach the same test database as the ORM.
# DHATU_TEST_DB_SUFFIX lets a nested pytest run (tests/test_preservation.py
# 3.8) use its own test files instead of the parent session's.
_TEST_DB_SUFFIX = os.environ.get('DHATU_TEST_DB_SUFFIX', '')
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'spectral_lab.db',
        'TEST': {'NAME': BASE_DIR / '.pytest_dbs' / f'test_spectral_lab{_TEST_DB_SUFFIX}.db'},
    },
    'crin': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'crin_lab.db',
        'TEST': {'NAME': BASE_DIR / '.pytest_dbs' / f'test_crin_lab{_TEST_DB_SUFFIX}.db'},
    },
}

DATABASE_ROUTERS = ['config.db_router.CRINDatabaseRouter']

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files (Uploaded EDS reports, Spectra)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Writable application data. EDAX_DATA_DIR is set by deployment profiles that keep
# databases and generated files on persistent storage (config/settings_bosch.py).
EDAX_DATA_DIR = None
EDAX_OUTPUT_DIR = BASE_DIR / 'outputs'   # historic batch workbook

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Upload limits (allow up to 25MB for large SEM/EDS reports)
DATA_UPLOAD_MAX_MEMORY_SIZE = 26214400
FILE_UPLOAD_MAX_MEMORY_SIZE = 26214400

# Colorized Terminal Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'colored_terminal': {
            '()': 'services.audit.terminal_logger.ColoredFormatter',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'colored_terminal',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'django.server': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'dhatu_bodh': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

