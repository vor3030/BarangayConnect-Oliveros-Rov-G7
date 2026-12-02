import os
import sys
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY in .env or the environment.")

DEBUG = os.getenv("DJANGO_DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]
RENDER_EXTERNAL_HOSTNAME = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if RENDER_EXTERNAL_HOSTNAME:
    render_origin = f"https://{RENDER_EXTERNAL_HOSTNAME}"
    if render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(render_origin)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "documents",
    "concerns",
    "announcements",
    "records",
    "analytics",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "accounts.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.middleware.RoleBasedAdminMiddleware",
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
                "announcements.context_processors.unread_notifications",
            ],
        },
    },
]
WSGI_APPLICATION = "config.wsgi.application"

POSTGRES_CONN_MAX_AGE = int(os.getenv("POSTGRES_CONN_MAX_AGE", "0"))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == "test"
TEST_DATABASE_URL = os.getenv("DJANGO_TEST_DATABASE_URL", "").strip()
USE_SQLITE_FOR_TESTS = (
    RUNNING_TESTS
    and os.getenv("DJANGO_TEST_USE_SQLITE", "True").lower() == "true"
    and os.getenv("DJANGO_TEST_USE_POSTGRES", "False").lower() != "true"
)


def _parse_database_url(url):
    is_sqlite = url.lower().startswith("sqlite:")
    if is_sqlite:
        return dj_database_url.parse(url, conn_max_age=0)
    ssl_mode = os.getenv("POSTGRES_SSLMODE", "").strip().lower()
    ssl_require = (
        ssl_mode not in {"disable", "allow", "prefer"} if ssl_mode else not DEBUG
    )
    return dj_database_url.parse(
        url,
        conn_max_age=POSTGRES_CONN_MAX_AGE,
        ssl_require=ssl_require,
    )


if RUNNING_TESTS and TEST_DATABASE_URL:
    DATABASES = {"default": _parse_database_url(TEST_DATABASE_URL)}
elif USE_SQLITE_FOR_TESTS:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "test_db.sqlite3",
        }
    }
elif DATABASE_URL:
    DATABASES = {"default": _parse_database_url(DATABASE_URL)}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("POSTGRES_DB", "barangay_connect"),
            "USER": os.getenv("POSTGRES_USER", "barangay_connect"),
            "PASSWORD": os.getenv("POSTGRES_PASSWORD", ""),
            "HOST": os.getenv("POSTGRES_HOST", "127.0.0.1"),
            "PORT": os.getenv("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": POSTGRES_CONN_MAX_AGE,
            "OPTIONS": {"sslmode": os.getenv("POSTGRES_SSLMODE", "prefer")},
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{validator}"}
    for validator in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"


def _normalize_admin_url_prefix(raw_prefix):
    cleaned = (raw_prefix or "").strip().strip("/")
    if not cleaned or ".." in cleaned or "\\" in cleaned:
        return "admin/"
    return f"{cleaned}/"


ADMIN_URL_PREFIX = _normalize_admin_url_prefix(os.getenv("DJANGO_ADMIN_URL", "admin/"))
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = (
    not DEBUG
    and not RUNNING_TESTS
    and os.getenv("DJANGO_SECURE_SSL_REDIRECT", "True").lower() == "true"
)
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]
SECURE_HSTS_SECONDS = int(
    os.getenv("DJANGO_SECURE_HSTS_SECONDS", "31536000" if (not DEBUG and not RUNNING_TESTS) else "0")
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG and not RUNNING_TESTS
# Keep HSTS preload disabled on shared PaaS domains (*.onrender.com); enable via env only for a custom apex domain.
SECURE_HSTS_PRELOAD = os.getenv("DJANGO_SECURE_HSTS_PRELOAD", "False").lower() == "true"
if not SECURE_HSTS_PRELOAD:
    SILENCED_SYSTEM_CHECKS = ["security.W021"]
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 60 * 60 * 8
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

AUTH_RATE_LIMIT_ENABLED = os.getenv("DJANGO_AUTH_RATE_LIMIT_ENABLED", "True").lower() == "true"
LOGIN_RATE_LIMIT_ACCOUNT_MAX = 5
LOGIN_RATE_LIMIT_IP_MAX = 15
LOGIN_RATE_LIMIT_WINDOW_SECONDS = 600
REGISTER_RATE_LIMIT_IP_MAX = 5
REGISTER_RATE_LIMIT_WINDOW_SECONDS = 900

LANGUAGE_CODE = "en"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
