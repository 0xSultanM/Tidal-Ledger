"""
Django settings for the B2B CRM + ERP project.

Scope note: WP-0.1 (Wave W1) is a skeleton only. Production concerns
(WhiteNoise, dj-database-url, Vercel) arrive in WP-5.1.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-secret-key")
# Shared secret for the simulated WhatsApp/Messenger webhooks (01 §2.7).
INTAKE_TOKEN = os.environ.get("INTAKE_TOKEN", "dev-intake-token")
# Shared secret for the Vercel Cron → /worker/run/ endpoint (01 §2.5).
WORKER_CRON_SECRET = os.environ.get("WORKER_CRON_SECRET", "dev-cron-secret")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Project apps (01 §3)
    "core",
    "accounts",
    "inventory",
    "supplychain",
    "finance",
    "support",
    "sales",
    "automation",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.RoleRouteMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.nav",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ---------------------------------------------------------------------------
# Database — SQLite for local development (01 §2.3)
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {"timeout": 20},
    }
}

# Production switch (Vercel + Neon) — enabled in WP-5.1 with dj-database-url.
# Do NOT install dj-database-url before then.
#
# import dj_database_url
# if db_url := os.environ.get("DATABASE_URL"):
#     DATABASES = {"default": dj_database_url.parse(db_url, conn_max_age=600)}
#
# Local SQLite also enables WAL after connection (WP-5.1 adds the signal):
#   PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;

# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 10},
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/login/"

# Session / cookie hardening (WP-1.1). CSRF_COOKIE_HTTPONLY stays False so
# same-origin fetch() calls can read the token from the cookie; the session
# cookie is never exposed to JavaScript.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False
SESSION_EXPIRE_AT_BROWSER_CLOSE = False

# Cache-backed login throttle (per e-mail + client IP). The default LocMemCache
# is sufficient for the single-process demo; no extra dependency is added.
LOGIN_THROTTLE_ATTEMPTS = int(os.environ.get("LOGIN_THROTTLE_ATTEMPTS", "5"))
LOGIN_THROTTLE_WINDOW = int(os.environ.get("LOGIN_THROTTLE_WINDOW", "300"))

# ---------------------------------------------------------------------------
# I18N / static / email
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Email delivery (03 §3 WP-3.8). Local dev/demo uses the console backend so
# `runworker` prints messages offline. To send through Gmail later, export:
#   EMAIL_HOST_USER=you@gmail.com
#   EMAIL_HOST_PASSWORD=<16-char Google App Password>   # not the account password
#   EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
#   DEFAULT_FROM_EMAIL="Your Name <you@gmail.com>"
# Gmail requires an app password (2FA) and has a ~100 messages/day cap — the
# 20-contact demo segment stays well inside it. Port 587 + TLS is standard.
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_BACKEND = os.environ.get(
    "EMAIL_BACKEND",
    (
        "django.core.mail.backends.smtp.EmailBackend"
        if EMAIL_HOST_USER
        else "django.core.mail.backends.console.EmailBackend"
    ),
)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "1") == "1"
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "0") == "1"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "noreply@example.com")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"