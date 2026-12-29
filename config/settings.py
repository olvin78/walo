from datetime import timedelta
from pathlib import Path
import os

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
)

env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(env_file)

SECRET_KEY = env("SECRET_KEY")
DEBUG = env.bool("DEBUG", default=False)
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", default="https://igualo.com")
GOOGLE_TAG_MANAGER_ID = env("GOOGLE_TAG_MANAGER_ID", default="").strip()

PAYPAL_MODE = env("PAYPAL_MODE", default="sandbox")
PAYPAL_CLIENT_ID = env("PAYPAL_CLIENT_ID", default="")
PAYPAL_SECRET = env("PAYPAL_SECRET", default="")
PAYPAL_PLAN_ID = env("PAYPAL_PLAN_ID", default="")
PAYPAL_API_BASE = (
    "https://api-m.paypal.com" if PAYPAL_MODE == "live" else "https://api-m.sandbox.paypal.com"
)
PAYPAL_PRO_PRICE = env("PAYPAL_PRO_PRICE", default="2.99")
PAYPAL_PRO_CURRENCY = env("PAYPAL_PRO_CURRENCY", default="USD")

STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", default="")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", default="")
PAYPAL_WEBHOOK_ID = env("PAYPAL_WEBHOOK_ID", default="")
# Fichas ✦: tipo de cambio solo para MOSTRAR el equivalente en córdobas (se cobra en USD)
USD_NIO_RATE = env.float("USD_NIO_RATE", default=36.6)
# Filtro con IA ✦ del buscador (applications/core/assistant.py). Sin IA interpreta por reglas.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", default="").strip()
# Opción gratis, si no hay clave de Claude: modelo libre en Groq (console.groq.com). Unas 100 consultas al día en total
GROQ_API_KEY = env("GROQ_API_KEY", default="").strip()
GROQ_MODEL = env("GROQ_MODEL", default="openai/gpt-oss-120b")
ASSISTANT_MODEL = env("ASSISTANT_MODEL", default="claude-opus-5-6")
# Consultas con IA por día; al agotarse, sigue funcionando por reglas
ASSISTANT_DAILY_ANON = env.int("ASSISTANT_DAILY_ANON", default=30)
ASSISTANT_DAILY_USER = env.int("ASSISTANT_DAILY_USER", default=40)
ASSISTANT_DAILY_TOTAL = env.int("ASSISTANT_DAILY_TOTAL", default=500)
# WhatsApp del equipo de IGUALO para pagos por transferencia/efectivo (solo dígitos, con 505)
SUPPORT_WHATSAPP = env("SUPPORT_WHATSAPP", default="")
# Correos que reciben avisos (p. ej. comprobantes de transferencia): ADMIN_EMAILS=a@x.com,b@y.com
ADMINS = [(e, e) for e in env.list("ADMIN_EMAILS", default=[])]


# El dominio canónico es igualo.com (sin www, ver PUBLIC_BASE_URL / Site.domain).
# www.igualo.com se mantiene aquí a propósito: si queda tráfico entrante a la
# versión con www (enlaces viejos, marcadores), Django debe poder servirlo en
# vez de devolver 400/403 — el canonical de cada página sigue apuntando a
# igualo.com de todas formas, así que no genera contenido duplicado indexable.
ALLOWED_HOSTS = env.list(
    "ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1", "igualo.com", "www.igualo.com"],
)

CSRF_TRUSTED_ORIGINS = env.list(
    "CSRF_TRUSTED_ORIGINS",
    default=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "https://igualo.com",
        "https://www.igualo.com",
    ],
)

CORS_ALLOWED_ORIGINS = env.list(
    "CORS_ALLOWED_ORIGINS",
    default=[PUBLIC_BASE_URL, "http://localhost:3000", "http://127.0.0.1:3000"],
)

CORS_ALLOW_CREDENTIALS = False

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sites",
    "django.contrib.sitemaps",
    "django.contrib.postgres",
    "corsheaders",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.apple",
    "allauth.socialaccount.providers.facebook",
    "applications.core",
    "applications.api",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.CanonicalHostMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    # "config.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Caché de página (DatabaseCache: persistente y multiproceso)
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "igualo_cache",
        "TIMEOUT": 300,
    }
}

# Tiempos de caché para páginas públicas (segundos)
CACHE_HOME_TTL = env.int("CACHE_HOME_TTL", default=120)
CACHE_CATEGORY_TTL = env.int("CACHE_CATEGORY_TTL", default=300)
CACHE_CITY_TTL = env.int("CACHE_CITY_TTL", default=300)
CACHE_LISTING_TTL = env.int("CACHE_LISTING_TTL", default=120)

if DEBUG:
    MIDDLEWARE.insert(2, "config.middleware.HostRedirectMiddleware")
    MIDDLEWARE.insert(6, "config.middleware.AllauthDebugMiddleware")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.context_processors.tracking",
                "config.context_processors.system_alert",
            ],
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST"),
        "PORT": env("DB_PORT", default="5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "es"
TIME_ZONE = "America/Managua"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [
    BASE_DIR / "static",
]
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ] + (["rest_framework.renderers.BrowsableAPIRenderer"] if DEBUG else []),
    "DEFAULT_PAGINATION_CLASS": "applications.api.pagination.DefaultPagination",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

LOGIN_URL = "/accounts/login/"

SITE_ID = 1

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=not DEBUG)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0 if DEBUG else 31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=not DEBUG)
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=False)

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = "/"

ACCOUNT_DEFAULT_HTTP_PROTOCOL = "http" if DEBUG else "https"
ACCOUNT_SIGNUP_FIELDS = ['email*', 'username*', 'password1*', 'password2*']
ACCOUNT_LOGIN_METHODS = {'email', 'username'}
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_USERNAME_MIN_LENGTH = 3
ACCOUNT_USERNAME_VALIDATORS = "applications.core.views_account.username_validators"
ACCOUNT_USERNAME_BLACKLIST = ["admin", "administrador", "igualo", "soporte", "support", "staff", "root", "api", "ayuda", "moderador", "sistema"]

SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_LOGIN_ON_GET = True

# Email Configuration
if DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    # En producción configurarás tu SMTP real aquí
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST", default="smtp.gmail.com")
    EMAIL_PORT = env.int("EMAIL_PORT", default=587)
    EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
    EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "SCOPE": [
            "profile",
            "email",
        ],
        "AUTH_PARAMS": {
            "access_type": "online",
        },
    }
}

# Entrar con Google: basta con poner GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET en el .env
# (se crean en Google Cloud Console → Credenciales → ID de cliente OAuth «Aplicación web»).
GOOGLE_CLIENT_ID = env("GOOGLE_CLIENT_ID", default="").strip()
GOOGLE_CLIENT_SECRET = env("GOOGLE_CLIENT_SECRET", default="").strip()
if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET:
    SOCIALACCOUNT_PROVIDERS["google"]["APP"] = {"client_id": GOOGLE_CLIENT_ID, "secret": GOOGLE_CLIENT_SECRET, "key": ""}

# Entrar con Apple (requiere cuenta de Apple Developer): Services ID, Team ID, Key ID y la clave .p8
APPLE_CLIENT_ID = env("APPLE_CLIENT_ID", default="").strip()        # Services ID, ej. com.igualo.web
APPLE_TEAM_ID = env("APPLE_TEAM_ID", default="").strip()
APPLE_KEY_ID = env("APPLE_KEY_ID", default="").strip()
APPLE_PRIVATE_KEY = env("APPLE_PRIVATE_KEY", default="").replace("\\n", "\n").strip()  # contenido del .p8
if APPLE_CLIENT_ID and APPLE_TEAM_ID and APPLE_KEY_ID and APPLE_PRIVATE_KEY:
    SOCIALACCOUNT_PROVIDERS["apple"] = {"APPS": [{
        "client_id": APPLE_CLIENT_ID, "secret": APPLE_KEY_ID, "key": APPLE_TEAM_ID,
        "settings": {"certificate_key": APPLE_PRIVATE_KEY},
    }]}

# Aviso a Bing y otros buscadores al publicar (IndexNow): solo en la web publicada
INDEXNOW_ENABLED = not DEBUG and PUBLIC_BASE_URL.startswith("https://")
# Código de Google Search Console (método «Etiqueta HTML»): solo el valor de content="…"
GOOGLE_SITE_VERIFICATION = env("GOOGLE_SITE_VERIFICATION", default="").strip()

# Notificaciones push en el navegador (gratis). Se crea con: python manage.py push_key
VAPID_PRIVATE_KEY = env("VAPID_PRIVATE_KEY", default="").strip()

# Entrar con Facebook: App ID y App Secret de developers.facebook.com
FACEBOOK_APP_ID = env("FACEBOOK_APP_ID", default="").strip()
FACEBOOK_APP_SECRET = env("FACEBOOK_APP_SECRET", default="").strip()
SOCIALACCOUNT_PROVIDERS["facebook"] = {
    "METHOD": "oauth2",
    "SCOPE": ["email", "public_profile"],
    "FIELDS": ["id", "email", "first_name", "last_name", "name", "picture"],
    "VERIFIED_EMAIL": False,
}
if FACEBOOK_APP_ID and FACEBOOK_APP_SECRET:
    SOCIALACCOUNT_PROVIDERS["facebook"]["APP"] = {"client_id": FACEBOOK_APP_ID, "secret": FACEBOOK_APP_SECRET, "key": ""}

SOCIALACCOUNT_EMAIL_AUTHENTICATION = True  # si ya existe una cuenta con ese correo, entra en ella
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
