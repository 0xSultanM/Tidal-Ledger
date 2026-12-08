"""Production settings — Vercel + Neon Postgres (01 §2.3, §2.12).

Usage::

    DJANGO_SETTINGS_MODULE=config.settings_prod python manage.py check --deploy

Local development keeps ``config.settings`` (SQLite + ``DEBUG``). This module
only changes deployment concerns: Postgres via ``DATABASE_URL``, WhiteNoise
static serving, secure cookies/redirects, and stderr logging for Vercel's log
collector.

Required environment variables in production:

    DATABASE_URL           Neon pooled Postgres URL (``?sslmode=require``)
    DJANGO_SECRET_KEY      long random string (never the dev default)
    WORKER_CRON_SECRET     secret shared with Vercel Cron (or CRON_SECRET)
    INTAKE_TOKEN           secret for the simulated social webhooks

Optional:

    DJANGO_ALLOWED_HOSTS            comma-separated extra hosts
    DJANGO_CSRF_TRUSTED_ORIGINS     comma-separated extra origins
    DJANGO_SECURE_SSL_REDIRECT      ``0`` to disable redirects (local smoke)
    DJANGO_SECURE_HSTS_SECONDS      default ``31536000``
    EMAIL_* / DEFAULT_FROM_EMAIL    SMTP delivery (01 §2.5)
"""

from __future__ import annotations

import os
import sys

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F401,F403

DEBUG = False


def _csv_env(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------------------
# Secret key — refuse to boot with the development fallback
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
if len(SECRET_KEY) < 50 or SECRET_KEY == "dev-only-insecure-secret-key":
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a random value of at least 50 "
        "characters in production. Generate one with:\n"
        "  python -c \"import secrets; print(secrets.token_urlsafe(50))\""
    )

# ---------------------------------------------------------------------------
# Database — Neon Postgres through dj-database-url (01 §2.3)
# ---------------------------------------------------------------------------
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise ImproperlyConfigured(
        "DATABASE_URL is required by config.settings_prod. Create a Neon "
        "project and export its pooled connection string (see docs/deploy.md)."
    )

DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=600,
        conn_health_checks=True,
    )
}

# ---------------------------------------------------------------------------
# Hosts / CSRF — Vercel preview + custom domains
# ---------------------------------------------------------------------------
ALLOWED_HOSTS = [".vercel.app"]
ALLOWED_HOSTS += _csv_env("DJANGO_ALLOWED_HOSTS")
for vercel_host in (
    os.environ.get("VERCEL_URL"),
    os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
):
    if vercel_host and vercel_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(vercel_host)

CSRF_TRUSTED_ORIGINS = ["https://*.vercel.app"]
CSRF_TRUSTED_ORIGINS += _csv_env("DJANGO_CSRF_TRUSTED_ORIGINS")
for vercel_host in (
    os.environ.get("VERCEL_URL"),
    os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
):
    origin = f"https://{vercel_host}" if vercel_host else ""
    if origin and origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(origin)

# Vercel terminates TLS at the edge and forwards the original scheme.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------------------------------------------------------------------------
# HTTPS / cookies / headers
# ---------------------------------------------------------------------------
SECURE_SSL_REDIRECT = _bool_env("DJANGO_SECURE_SSL_REDIRECT", True)
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "31536000"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False  # same-origin fetch() reads the CSRF cookie
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# ---------------------------------------------------------------------------
# Cron secret — fail closed if the deployment forgot to set it
# ---------------------------------------------------------------------------
WORKER_CRON_SECRET = (
    os.environ.get("WORKER_CRON_SECRET", "").strip()
    or os.environ.get("CRON_SECRET", "").strip()
)
if not WORKER_CRON_SECRET or WORKER_CRON_SECRET == "dev-cron-secret":
    raise ImproperlyConfigured(
        "WORKER_CRON_SECRET (or CRON_SECRET on Vercel) must be set to a "
        "non-default secret in production; /worker/run/ refuses to run without it."
    )

# ---------------------------------------------------------------------------
# Static files — WhiteNoise replaces Vercel's read-only edge static layer
# ---------------------------------------------------------------------------
MIDDLEWARE = list(MIDDLEWARE)
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        # Compressed but not manifest-hashed: templates keep plain {% static %}
        # paths and collectstatic cannot fail on a missed reference.
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}
WHITENOISE_MAX_AGE = 31536000 if not DEBUG else 0

# ---------------------------------------------------------------------------
# Logging — Vercel captures stdout/stderr; never write log files
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {
            "format": "{levelname} {asctime} {name} {message}",
            "style": "{",
        }
    },
    "handlers": {
        "stderr": {
            "class": "logging.StreamHandler",
            "stream": sys.stderr,
            "formatter": "plain",
        }
    },
    "root": {"handlers": ["stderr"], "level": "INFO"},
    "loggers": {
        "django.request": {
            "handlers": ["stderr"],
            "level": "WARNING",
            "propagate": False,
        },
        "django.security": {
            "handlers": ["stderr"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}