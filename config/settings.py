import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default, *, legacy=None):
    """Legge una variabile booleana, prova il nome precedente se indicato e usa il default se entrambi mancano."""
    value = os.environ.get(name)
    if value is None and legacy:
        value = os.environ.get(legacy)
    if value is None:
        return default
    value = value.strip().lower()
    if value in ("true", "1", "yes", "on"):
        return True
    if value in ("false", "0", "no", "off"):
        return False
    raise ImproperlyConfigured(f"{name} deve essere un valore booleano.")


DEBUG = env_bool("DEBUG", True, legacy="DJANGO_DEBUG")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("django-insecure-local-development-only" if DEBUG else None)
if not SECRET_KEY:
    raise ImproperlyConfigured("Impostare DJANGO_SECRET_KEY.")

ALLOW_LOCAL_HOSTS = env_bool("ALLOW_LOCAL_HOSTS", True)
DEBUG_DOMAIN = os.environ.get("DEBUG_DOMAIN", "").strip()
ALLOWED_HOSTS = [
    host.strip() for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
if ALLOW_LOCAL_HOSTS:
    ALLOWED_HOSTS.extend(["localhost", "127.0.0.1", "[::1]"])
if DEBUG and DEBUG_DOMAIN:
    ALLOWED_HOSTS.append(DEBUG_DOMAIN)
ALLOWED_HOSTS = list(dict.fromkeys(ALLOWED_HOSTS))
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("Impostare DJANGO_ALLOWED_HOSTS quando gli host locali sono disabilitati.")

FULL_URL = os.environ.get("FULL_URL", "http://127.0.0.1:8000/").strip()

INSTALLED_APPS = [
    'modeltranslation',
    'warehouse.apps.WarehouseAdminConfig',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'accounts',
    'shop',
    'promotions',
    'product_packaging',
    'warehouse.apps.WarehouseConfig',
    'blog',
    'pages',
    'logger',
    'mail',
]

MIDDLEWARE = [
    'logger.middlewares.CurrentUserMiddleware',
    'logger.middlewares.ErrorMiddleware',
    'django.middleware.security.SecurityMiddleware',
    "config.geoip.ClientGeoIPMiddleware",
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'shop.context_processors.cart_item_count',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DB_IS_SQLITE = env_bool("DB_IS_SQLITE", True)
if DB_IS_SQLITE:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("DB_NAME", "tenute_carnevale"),
        "USER": os.environ.get("DB_USER", "tenute_carnevale"),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ.get("DB_HOST", "localhost"),
        "PORT": os.environ.get("DB_PORT", "5432"),
    }}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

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
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'it'
LANGUAGES = [('it', 'Italiano'), ('en', 'English'), ('da', 'Dansk'), ('de', 'Deutsch')]
LOCALE_PATHS = [BASE_DIR / 'locale']
MODELTRANSLATION_DEFAULT_LANGUAGE = 'it'
MODELTRANSLATION_FALLBACK_LANGUAGES = ('it',)

TIME_ZONE = 'Europe/Rome'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:profile"
LOGOUT_REDIRECT_URL = "pages:home"
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
CONSOLE_BACKEND = "django.core.mail.backends.console.EmailBackend"
SMTP_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
legacy_email_backend = os.environ.get("DJANGO_EMAIL_BACKEND", CONSOLE_BACKEND)
CONSOLE_EMAIL = env_bool("CONSOLE_EMAIL", legacy_email_backend == CONSOLE_BACKEND)
DEBUG_EMAIL = env_bool("DEBUG_EMAIL", False)
EMAIL_TRANSPORT_BACKEND = (
    (CONSOLE_BACKEND if CONSOLE_EMAIL else SMTP_BACKEND)
    if "CONSOLE_EMAIL" in os.environ else legacy_email_backend
)
EMAIL_BACKEND = "mail.backends.DebugEmailBackend" if DEBUG_EMAIL else EMAIL_TRANSPORT_BACKEND
DEFAULT_FROM_EMAIL = os.environ.get("DJANGO_FROM_EMAIL", "info@tenute-carnevale.it")
EMAIL_HOST = os.environ.get("DJANGO_EMAIL_HOST", "localhost")
EMAIL_USE_SSL = env_bool("DJANGO_EMAIL_SSL", False)
EMAIL_USE_TLS = env_bool("DJANGO_EMAIL_TLS", not EMAIL_USE_SSL)
if EMAIL_USE_SSL and EMAIL_USE_TLS:
    raise ImproperlyConfigured("DJANGO_EMAIL_SSL e DJANGO_EMAIL_TLS sono mutuamente esclusivi.")
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "465" if EMAIL_USE_SSL else "587"))
EMAIL_HOST_USER = os.environ.get("DJANGO_EMAIL_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("DJANGO_EMAIL_PASSWORD", "")
SESSION_COOKIE_AGE = 14 * 24 * 60 * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_SECURE = not DEBUG
LANGUAGE_COOKIE_AGE = 365 * 24 * 60 * 60
LANGUAGE_COOKIE_SECURE = not DEBUG
LANGUAGE_COOKIE_HTTPONLY = True
LANGUAGE_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG
CONTACT_EMAIL = os.environ.get("DJANGO_CONTACT_EMAIL", "info@tenute-carnevale.it")


LOG_TYPE = os.environ.get("LOG_TYPE", "CONSOLE").strip().upper()
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").strip().upper()
CLOG_LEVEL = os.environ.get("CLOG_LEVEL", os.environ.get("DJANGO_DATABASE_LOG_LEVEL", "INFO")).strip().upper()

if LOG_TYPE == "CONSOLE":
    log_handler = {"class": "logging.StreamHandler", "stream": "ext://sys.stdout"}
elif LOG_TYPE == "FILE":
    LOG_FILE = BASE_DIR / os.environ.get("LOG_FILE", "debug.log")
    log_handler = {"class": "logging.FileHandler", "filename": LOG_FILE, "encoding": "utf-8"}
else:
    raise ImproperlyConfigured("LOG_TYPE deve essere CONSOLE o FILE.")

logging_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
if LOG_LEVEL not in logging_levels or CLOG_LEVEL not in logging_levels:
    raise ImproperlyConfigured("LOG_LEVEL e CLOG_LEVEL devono essere livelli da DEBUG a CRITICAL.")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"application": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"application": {**log_handler, "formatter": "application", "level": LOG_LEVEL}},
    "root": {"handlers": ["application"], "level": LOG_LEVEL},
    "loggers": {
        name: {"handlers": ["application"], "level": LOG_LEVEL, "propagate": False}
        for name in ("django", "django.server")
    },
}
DEFAULT_REPLY_TO_EMAIL = os.environ.get("DJANGO_REPLY_TO_EMAIL", DEFAULT_FROM_EMAIL)
MAIL_REDIRECT_TO = os.environ.get("DJANGO_MAIL_REDIRECT_TO", "").strip()
DEBUG_EMAIL_RECIPIENT = MAIL_REDIRECT_TO or os.environ.get("DJANGO_REPLY_TO_EMAIL", "").strip()
if DEBUG_EMAIL and not DEBUG_EMAIL_RECIPIENT:
    raise ImproperlyConfigured("Con DEBUG_EMAIL=True, impostare DJANGO_MAIL_REDIRECT_TO.")
MAIL_ATTACHMENTS_ROOT = os.environ.get("DJANGO_MAIL_ATTACHMENTS_ROOT", "")

GEOIP_PATH = os.environ.get("DJANGO_GEOIP_PATH", "").strip()
FORCED_LOCATION = os.environ.get("FORCED_LOCATION") or None
TRUSTED_PROXY_NETWORKS = tuple(
    network.strip()
    for network in os.environ.get("DJANGO_TRUSTED_PROXY_NETWORKS", "").split(",")
    if network.strip()
)

ECOPARCEL_API_TOKEN = os.environ.get("ECOPARCEL_API_TOKEN", "").strip()
ECOPARCEL_SHIPPER_DETAILS = os.environ.get("ECOPARCEL_SHIPPER_DETAILS", "")
ECOPARCEL_LOG_ORDER_PAYLOAD = env_bool("ECOPARCEL_LOG_ORDER_PAYLOAD", False)

STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "").strip()
STRIPE_PUBLIC_BASE_URL = os.environ.get(
    "STRIPE_PUBLIC_BASE_URL", FULL_URL if "FULL_URL" in os.environ or DEBUG else "",
).strip().rstrip("/")
