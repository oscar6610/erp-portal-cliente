"""
Django settings for config project.

Los valores sensibles se leen de variables de entorno. El modo depuracion esta
desactivado por defecto: en produccion no se activa nunca, y en desarrollo se
habilita con DJANGO_DEBUG=1 en el archivo .env.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _flag(nombre, por_defecto="0"):
    """Lee un booleano de entorno aceptando 1/true/yes/on."""
    return os.environ.get(nombre, por_defecto).strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- Seguridad basica
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("Falta DJANGO_SECRET_KEY: copia .env.example a .env")

# En produccion la depuracion queda apagada salvo que se pida explicitamente.
DEBUG = _flag("DJANGO_DEBUG", "0")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

# Render publica el dominio del servicio en esta variable.
_host_render = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _host_render and _host_render not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_host_render)

CSRF_TRUSTED_ORIGINS = [
    origen.strip()
    for origen in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if origen.strip()
]
if _host_render:
    CSRF_TRUSTED_ORIGINS.append("https://" + _host_render)


# ---------------------------------------------------------------- Aplicaciones
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "portal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise sirve los estaticos en produccion, sin un servidor web aparte.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# ---------------------------------------------------------------- Base de datos
# Prioridad: DATABASE_URL (nube) > variables DB_* (desarrollo local).
_url_base = os.environ.get("DATABASE_URL", "").strip()

if _url_base:
    try:
        import dj_database_url
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "DATABASE_URL esta definida pero falta dj-database-url en requirements.txt"
        ) from exc

    DATABASES = {
        "default": dj_database_url.parse(
            _url_base,
            conn_max_age=int(os.environ.get("DB_CONN_MAX_AGE", "600")),
            ssl_require=_url_base.startswith("postgres"),
        )
    }
else:
    DB_ENGINE = os.environ.get("DB_ENGINE", "sqlite").lower()

    if DB_ENGINE == "mysql":
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.mysql",
                "NAME": os.environ.get("DB_NAME"),
                "USER": os.environ.get("DB_USER"),
                "PASSWORD": os.environ.get("DB_PASSWORD"),
                "HOST": os.environ.get("DB_HOST", "127.0.0.1"),
                "PORT": os.environ.get("DB_PORT", "3306"),
                "OPTIONS": {"charset": "utf8mb4"},
            }
        }
    else:
        DATABASES = {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": BASE_DIR / "db.sqlite3",
            }
        }


# ---------------------------------------------------------------- Contrasenas
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# ---------------------------------------------------------------- Internacional
LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------- Estaticos
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Sin manifiesto: si falta un archivo, la pagina sigue funcionando.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "media/"


# ---------------------------------------------------------------- Endurecimiento
# Render termina TLS y reenvia la peticion por HTTP con esta cabecera.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

if not DEBUG:
    SECURE_SSL_REDIRECT = _flag("DJANGO_SECURE_SSL_REDIRECT", "1")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # HSTS queda en 0 por defecto para no bloquear el dominio antes de validarlo.
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "0"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
    SECURE_HSTS_PRELOAD = False

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"


# ---------------------------------------------------------------- API
# Limite de peticiones por token y minuto, aplicado en el cache local.
API_MAX_POR_MINUTO = int(os.environ.get("API_MAX_POR_MINUTO", "60"))
API_MAX_RESULTADOS = int(os.environ.get("API_MAX_RESULTADOS", "20"))


# ---------------------------------------------------------------- Registro
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{levelname} {asctime} {name} {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": os.environ.get("LOG_LEVEL", "INFO")},
}
