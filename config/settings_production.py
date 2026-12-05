"""Fail-closed settings for production."""
import ipaddress
import os
import re
import ssl
from pathlib import Path
from urllib.parse import urlsplit

if os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings_production":
    raise RuntimeError("Production requires DJANGO_SETTINGS_MODULE=config.settings_production")
if not os.environ.get("DJANGO_SECRET_KEY", "").strip():
    raise RuntimeError("Production requires DJANGO_SECRET_KEY")

from .settings import *  # noqa: F401,F403


def _required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Production requires {name}")
    return value


def _csv(name):
    values = [item.strip() for item in _required(name).split(",") if item.strip()]
    if not values:
        raise RuntimeError(f"Production requires {name}")
    return values


def _flag(name, default="0"):
    value = os.environ.get(name, default).strip().lower()
    if value not in {"0", "1"}:
        raise RuntimeError(f"{name} must be 0 or 1")
    return value == "1"


def _host(value, setting):
    if not value or value != value.strip() or any(char in value for char in "/?#@%"):
        raise RuntimeError(f"{setting} must be an explicit DNS name or IP address")
    try:
        ipaddress.ip_address(value)
        return value
    except ValueError:
        pass
    if len(value) > 253 or value.endswith("."):
        raise RuntimeError(f"{setting} must be an explicit DNS name or IP address")
    try:
        ascii_name = value.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise RuntimeError(f"{setting} must be an explicit DNS name or IP address") from exc
    labels = ascii_name.split(".")
    if any(
        not label
        or len(label) > 63
        or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
        for label in labels
    ):
        raise RuntimeError(f"{setting} must be an explicit DNS name or IP address")
    return value


def _canonical_host(value, setting):
    _host(value, setting)
    try:
        return ipaddress.ip_address(value).compressed.lower()
    except ValueError:
        return value.encode('idna').decode('ascii').lower()


def _origin(value):
    try:
        parsed = urlsplit(value)
    except ValueError as exc:
        raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must be canonical HTTPS origins") from exc
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.path
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must be canonical HTTPS origins")
    try:
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must be canonical HTTPS origins") from exc
    if not hostname:
        raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must be canonical HTTPS origins")
    canonical_host = _canonical_host(hostname, "DJANGO_CSRF_TRUSTED_ORIGINS")
    host_text = f"[{canonical_host}]" if ":" in canonical_host else canonical_host
    canonical = f"https://{host_text}"
    if port is not None:
        if not 1 <= port <= 65535:
            raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must use a valid port")
        canonical += f":{port}"
    if value != canonical:
        raise RuntimeError("DJANGO_CSRF_TRUSTED_ORIGINS must be canonical HTTPS origins")
    return value

SECRET_KEY = _required("DJANGO_SECRET_KEY")
if len(SECRET_KEY) < 50 or len(set(SECRET_KEY)) < 5:
    raise RuntimeError("DJANGO_SECRET_KEY must be at least 50 characters with 5 distinct characters")
if SECRET_KEY.lower().startswith(("django-insecure-", "change-", "replace-", "insecure", "secret")):
    raise RuntimeError("DJANGO_SECRET_KEY cannot use an insecure/example prefix")
if _flag("DJANGO_DEBUG"):
    raise RuntimeError("DJANGO_DEBUG cannot be enabled in production")
DEBUG = False

ALLOWED_HOSTS = _csv("DJANGO_ALLOWED_HOSTS")
if "*" in ALLOWED_HOSTS:
    raise RuntimeError("DJANGO_ALLOWED_HOSTS cannot contain wildcard hosts")
ALLOWED_HOSTS = [_host(host, "DJANGO_ALLOWED_HOSTS") for host in ALLOWED_HOSTS]

CSRF_TRUSTED_ORIGINS = [_origin(origin) for origin in _required("DJANGO_CSRF_TRUSTED_ORIGINS").split(",")]

DB_ENGINE = os.environ.get("DB_ENGINE", "").strip().lower()
if DB_ENGINE != "mysql":
    raise RuntimeError("Production requires DB_ENGINE=mysql; SQLite is forbidden")

db_name = _required("DB_NAME")
db_user = _required("DB_USER")
db_password = _required("DB_PASSWORD")
if db_password.lower().startswith(("change-", "replace-")):
    raise RuntimeError("DB_PASSWORD cannot be an example value")

db_host = _host(_required("DB_HOST"), "DB_HOST")
db_identity = _host(_required("DB_SSL_SERVER_IDENTITY"), "DB_SSL_SERVER_IDENTITY")
if db_identity != db_host:
    raise RuntimeError("DB_SSL_SERVER_IDENTITY must match DB_HOST")

db_port_text = os.environ.get("DB_PORT", "")
if not db_port_text:
    raise RuntimeError("Production requires DB_PORT")
if not re.fullmatch(r"[0-9]+", db_port_text, flags=re.ASCII):
    raise RuntimeError("DB_PORT must be numeric ASCII decimal")
db_port = int(db_port_text)
if not 1 <= db_port <= 65535:
    raise RuntimeError("DB_PORT must be between 1 and 65535")

db_ca = Path(_required("DB_SSL_CA")).expanduser()
if not db_ca.is_file():
    raise RuntimeError("DB_SSL_CA must point to an existing CA file")
try:
    ssl.create_default_context(cafile=str(db_ca))
except (OSError, ssl.SSLError) as exc:
    raise RuntimeError("DB_SSL_CA must be a valid CA certificate bundle") from exc
if not _flag("DB_SSL_VERIFY_IDENTITY", "1"):
    raise RuntimeError("DB_SSL_VERIFY_IDENTITY must be 1")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": db_name,
        "USER": db_user,
        "PASSWORD": db_password,
        "HOST": db_host,
        "PORT": db_port,
        "OPTIONS": {
            "charset": "utf8mb4",
            "ssl": {
                "ca": str(db_ca),
                "check_hostname": True,
                "verify_mode": ssl.CERT_REQUIRED,
            },
        },
    }
}

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
try:
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "31536000"))
except ValueError as exc:
    raise RuntimeError("DJANGO_SECURE_HSTS_SECONDS must be numeric") from exc
if SECURE_HSTS_SECONDS < 31536000:
    raise RuntimeError("DJANGO_SECURE_HSTS_SECONDS must be at least one year")
SECURE_HSTS_INCLUDE_SUBDOMAINS = _flag("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", "1")
SECURE_HSTS_PRELOAD = _flag("DJANGO_SECURE_HSTS_PRELOAD", "0")
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.dummy.EmailBackend"}}
