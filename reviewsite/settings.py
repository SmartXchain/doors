"""Settings for the requirements review site.

Runs locally (127.0.0.1). Environment variables make the later Docker step easy:
  REVIEW_DB          path of the SQLite database (default: BASE_DIR/db.sqlite3)
  REVIEW_DEBUG       1 or 0 (default 1)
  REVIEW_SECRET_KEY  secret key (default: a fixed development key)
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent      # the folder holding manage.py

SECRET_KEY = os.environ.get("REVIEW_SECRET_KEY", "dev-only-not-secret-requirements-review")
DEBUG = os.environ.get("REVIEW_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "translator",
    "reviews",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "reviewsite.urls"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "reviews.context.nav",
        "django.contrib.messages.context_processors.messages",
    ]},
}]

WSGI_APPLICATION = "reviewsite.wsgi.application"

DATABASES = {"default": {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": os.environ.get("REVIEW_DB", str(BASE_DIR / "db.sqlite3")),
}}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/Chicago"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SESSION_ENGINE = "django.contrib.sessions.backends.signed_cookies"
MESSAGE_STORAGE = "django.contrib.messages.storage.cookie.CookieStorage"
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
