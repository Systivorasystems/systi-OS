from pathlib import Path

import environ
from celery.schedules import crontab

BASE_DIR = Path(__file__).resolve().parents[2]
env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.common",
    "apps.accounts",
    "apps.audit",
    "apps.organization",
    "apps.service_catalog",
    "apps.leads",
    "apps.prospecting",
    "apps.website_audit",
    "apps.crm",
    "apps.clients",
    "apps.outreach",
    "apps.proposals",
    "apps.projects",
    "apps.finance",
    "apps.support",
    "apps.knowledge",
    "apps.ai",
    "apps.analytics",
    "apps.notifications",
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
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
DATABASES = {"default": env.db("DATABASE_URL")}
AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = env("REDIS_URL")
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}
}
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_TIME_LIMIT = 300
CELERY_BEAT_SCHEDULE = {
    "heartbeat": {"task": "apps.common.tasks.heartbeat", "schedule": 60.0},
    "proposal-expiry": {"task": "apps.proposals.tasks.expire_proposals", "schedule": 3600.0},
    "outreach": {"task": "apps.outreach.tasks.run_schedule", "schedule": 300.0},
    # Times are UTC. 04:00 UTC is 09:00 in Pakistan.
    "daily-reminders": {
        "task": "apps.notifications.tasks.daily_reminders",
        "schedule": crontab(hour=4, minute=0),
    },
    "weekly-briefing": {
        "task": "apps.notifications.tasks.weekly_briefing",
        "schedule": crontab(day_of_week=1, hour=4, minute=15),
    },
    "notification-emails": {"task": "apps.notifications.tasks.send_emails", "schedule": 300.0},
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 25,
    "EXCEPTION_HANDLER": "apps.common.exceptions.error_envelope",
    "DEFAULT_THROTTLE_RATES": {
        "login": "5/min",
        "password_reset": "5/hour",
        "website_audit": "20/hour",
    },
    "NUM_PROXIES": 0,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Systivora OS API",
    "DESCRIPTION": "Internal API for Systivora OS.",
    "VERSION": "0.1.0",
    "ENUM_NAME_OVERRIDES": {
        "LeadStatusEnum": "apps.leads.models.Lead.Status",
        "SearchRunStatusEnum": "apps.prospecting.models.SearchRun.Status",
        "WebsiteAuditStatusEnum": "apps.website_audit.models.WebsiteAudit.Status",
        "TaskPriorityEnum": "apps.projects.models.Task.Priority",
        "TicketPriorityEnum": "apps.support.models.Ticket.Priority",
        "NotificationKindEnum": "apps.notifications.models.Kind",
    },
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAdminUser"],
}
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173")
EMAIL_CONFIG = env.email_url("EMAIL_URL", default="smtp://localhost:25")
vars().update(EMAIL_CONFIG)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@localhost")
PASSWORD_RESET_TIMEOUT = 3600

# "mock" calls no AI model. Real providers: claude, openai, gemini.
AI_PROVIDER = env("AI_PROVIDER", default="mock")
AI_MODEL = env("AI_MODEL", default="")
AI_API_KEY = env("AI_API_KEY", default="")
AI_DAILY_LIMIT = env.int("AI_DAILY_LIMIT", default=50)

# Outreach stays in test mode (emails only appear in the worker log) unless switched on.
OUTREACH_LIVE = env.bool("OUTREACH_LIVE", default=False)
OUTREACH_TEST_BACKEND = "django.core.mail.backends.console.EmailBackend"
OUTREACH_WEBHOOK_SECRET = env("OUTREACH_WEBHOOK_SECRET", default="")
PUBLIC_API_URL = env("PUBLIC_API_URL", default="http://localhost:8000")
if OUTREACH_LIVE and not PUBLIC_API_URL.startswith("https://"):
    raise ValueError("OUTREACH_LIVE needs an https PUBLIC_API_URL for unsubscribe links.")
