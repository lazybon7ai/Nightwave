"""Django settings for Nightwave.

The project is intentionally configured so it can run in three places:
1. A local development server.
2. The Freecode preview (which supplies FREECODE_PREVIEW_HOST).
3. A Docker host such as Render (which supplies environment variables).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Environment helpers
# ---------------------------------------------------------------------------


def env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str) -> list[str]:
    value = os.environ.get(name, "")
    return [item.strip() for item in value.split(",") if item.strip()]


# ---------------------------------------------------------------------------
# Core security settings
# ---------------------------------------------------------------------------

DEBUG = env_bool("DJANGO_DEBUG", default=True)

# A development fallback is fine locally. Production must provide a real key.
SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "dev-only-nightwave-key-change-me-before-deploying",
)

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "0.0.0.0", "testserver"]
ALLOWED_HOSTS += env_list("DJANGO_ALLOWED_HOSTS")

# The preview tool uses a cloud hostname. Adding it here lets Django accept the
# Host header without opening the app up to every possible hostname.
_preview_host = os.environ.get("FREECODE_PREVIEW_HOST", "").strip()
if _preview_host:
    ALLOWED_HOSTS.append(_preview_host)

# Render provides this automatically for every web service. Using it means the
# first deploy works without hand-editing the hostname.
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host:
    ALLOWED_HOSTS.append(_render_host)

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
if _preview_host:
    CSRF_TRUSTED_ORIGINS.append(f"https://{_preview_host}")
if _render_host:
    CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    # Render's internal health check arrives over plain HTTP, so let it through
    # without a redirect loop. Everything user-facing still upgrades to HTTPS.
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]

# ---------------------------------------------------------------------------
# Applications and middleware
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "converter",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "nightwave.urls"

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
            ],
        },
    },
]

WSGI_APPLICATION = "nightwave.wsgi.application"
ASGI_APPLICATION = "nightwave.asgi.application"

# ---------------------------------------------------------------------------
# Database and storage
# ---------------------------------------------------------------------------

DATABASE_PATH = Path(
    os.environ.get("DATABASE_PATH", str(BASE_DIR / "data" / "nightwave.sqlite3"))
)
DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATABASE_PATH,
        "OPTIONS": {"timeout": 20},
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

MEDIA_ROOT = Path(
    os.environ.get("NIGHTWAVE_MEDIA_ROOT", str(BASE_DIR / "media"))
)
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

# Temporary working folders are deliberately separate from MEDIA_ROOT.
CONVERSION_TMP_ROOT = Path(
    os.environ.get("NIGHTWAVE_TMP_ROOT", str(Path(tempfile.gettempdir()) / "nightwave-work"))
)
CONVERSION_TMP_ROOT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        # In development and tests, serve files directly. In production the
        # Docker build runs collectstatic, which creates the manifest used for
        # fingerprinted, compressed asset URLs.
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}

# ---------------------------------------------------------------------------
# Nightwave product limits
# ---------------------------------------------------------------------------

# Only these source platforms are accepted. Subdomains are allowed, so
# "m.youtube.com" matches "youtube.com". Add your own domain through the
# environment variable when you want to convert media you host yourself.
DEFAULT_SOURCE_HOSTS = [
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "soundcloud.com",
    "archive.org",
    "commons.wikimedia.org",
    "upload.wikimedia.org",
    "download.blender.org",
    "media.w3.org",
]
SOURCE_HOSTS = DEFAULT_SOURCE_HOSTS + env_list("NIGHTWAVE_EXTRA_SOURCE_HOSTS")

# Direct file links are only accepted from these hosts. This keeps the server
# from being used to fetch arbitrary addresses on its private network.
DIRECT_MEDIA_HOSTS = [
    "archive.org",
    "upload.wikimedia.org",
    "download.blender.org",
    "media.w3.org",
] + env_list("NIGHTWAVE_EXTRA_DIRECT_MEDIA_HOSTS")

DIRECT_MEDIA_EXTENSIONS = {
    ".mp4",
    ".m4v",
    ".webm",
    ".mov",
    ".mkv",
    ".m4a",
    ".mp3",
    ".wav",
    ".flac",
    ".ogg",
}

MAX_SOURCE_DURATION_SECONDS = int(os.environ.get("NIGHTWAVE_MAX_DURATION", "1800"))
MAX_DOWNLOAD_BYTES = int(os.environ.get("NIGHTWAVE_MAX_DOWNLOAD_MB", "200")) * 1024 * 1024
MAX_OUTPUT_BYTES = int(os.environ.get("NIGHTWAVE_MAX_OUTPUT_MB", "300")) * 1024 * 1024
OUTPUT_EXPIRY_MINUTES = int(os.environ.get("NIGHTWAVE_EXPIRY_MINUTES", "60"))
FFMPEG_TIMEOUT_SECONDS = int(os.environ.get("NIGHTWAVE_FFMPEG_TIMEOUT", "180"))

RATE_LIMIT_MAX_JOBS = int(os.environ.get("NIGHTWAVE_RATE_LIMIT", "3"))
RATE_LIMIT_WINDOW_SECONDS = int(os.environ.get("NIGHTWAVE_RATE_WINDOW", "600"))

# Tests and some local experiments can run the pipeline inline instead of in a
# background thread. The preview and production use the thread.
NIGHTWAVE_SYNC_CONVERSION = env_bool("NIGHTWAVE_SYNC_CONVERSION", default=False)

# The built-in clip gives every new visitor a safe way to try the product
# without fetching someone else's media. It is generated with FFmpeg and
# contains a simple synthesised tone.
DEMO_CLIP_PATH = BASE_DIR / "assets" / "demo" / "nightwave-demo.mp4"

FORMAT_OPTIONS = {
    "mp3": {
        "label": "MP3",
        "description": "Small files, plays everywhere",
        "extension": "mp3",
        "qualities": [
            {"value": "128", "label": "128 kbps"},
            {"value": "192", "label": "192 kbps"},
            {"value": "256", "label": "256 kbps"},
            {"value": "320", "label": "320 kbps"},
        ],
        "default_quality": "192",
    },
    "m4a": {
        "label": "M4A",
        "description": "AAC audio for Apple devices",
        "extension": "m4a",
        "qualities": [
            {"value": "128", "label": "128 kbps"},
            {"value": "192", "label": "192 kbps"},
            {"value": "256", "label": "256 kbps"},
        ],
        "default_quality": "192",
    },
    "wav": {
        "label": "WAV",
        "description": "Uncompressed, editing-friendly",
        "extension": "wav",
        "qualities": [{"value": "lossless", "label": "Lossless"}],
        "default_quality": "lossless",
    },
    "flac": {
        "label": "FLAC",
        "description": "Lossless with smaller files",
        "extension": "flac",
        "qualities": [{"value": "lossless", "label": "Lossless"}],
        "default_quality": "lossless",
    },
}
