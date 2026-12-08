"""Base settings shared across all environments."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
)

env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(env_file)

SECRET_KEY = env("SECRET_KEY", default="unsafe-dev-key-change-me")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "channels",
    "apps.core",
    "apps.lobby",
    "apps.game",
    "apps.spectate",
    "apps.replay",
    "apps.demo",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.RequestCorrelationMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.SecurityHeadersAndCSPMiddleware",
]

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
                "apps.core.context_processors.csp_nonce",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": env.db(
        "DATABASE_URL",
        default="postgres://halftruth:halftruth@localhost:5432/halftruth",
    )
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
if "postgresql" in DATABASES["default"].get("ENGINE", ""):
    db_options = dict(DATABASES["default"].get("OPTIONS") or {})
    db_options.setdefault(
        "options",
        env("PG_OPTIONS", default="-c lock_timeout=2000 -c statement_timeout=5000"),
    )
    DATABASES["default"]["OPTIONS"] = db_options

REDIS_URL = env("REDIS_URL", default="redis://localhost:6379/0")

CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
            "capacity": env.int("CHANNEL_LAYER_CAPACITY", default=500),
            "expiry": env.int("CHANNEL_LAYER_EXPIRY", default=15),
        },
    },
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 43200
SESSION_SAVE_EVERY_REQUEST = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

CSP_REPORT_ONLY = env.bool("CSP_REPORT_ONLY", default=False)
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=0)

ROOM_CREATE_LIMIT_PER_HOUR = env.int("ROOM_CREATE_LIMIT_PER_HOUR", default=10)
ROOM_CREATE_MAX_ACTIVE_PER_IP = env.int("ROOM_CREATE_MAX_ACTIVE_PER_IP", default=3)
ROOM_JOIN_LIMIT_PER_10M = env.int("ROOM_JOIN_LIMIT_PER_10M", default=30)
ROOM_JOIN_UNKNOWN_LIMIT_PER_10M = env.int("ROOM_JOIN_UNKNOWN_LIMIT_PER_10M", default=8)
LOBBY_ACTION_LIMIT_PER_MIN = env.int("LOBBY_ACTION_LIMIT_PER_MIN", default=60)
CSP_REPORT_LIMIT_PER_MIN = env.int("CSP_REPORT_LIMIT_PER_MIN", default=60)
WS_MAX_CONCURRENT_PER_IP = env.int("WS_MAX_CONCURRENT_PER_IP", default=20)
WS_NEW_PER_MIN_PER_IP = env.int("WS_NEW_PER_MIN_PER_IP", default=10)
WS_MAX_JSON_DEPTH = env.int("WS_MAX_JSON_DEPTH", default=6)
WS_MAX_DICT_KEYS = env.int("WS_MAX_DICT_KEYS", default=32)
WS_MAX_STRING_LEN = env.int("WS_MAX_STRING_LEN", default=512)
WS_OUTBOUND_MAX_MESSAGES = env.int("WS_OUTBOUND_MAX_MESSAGES", default=100)
WS_OUTBOUND_MAX_BYTES = env.int("WS_OUTBOUND_MAX_BYTES", default=1_048_576)

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

GAME_DURATION_SECONDS = {
    "3P": {"easy": 720, "normal": 600, "hard": 480},
    "4P": {"easy": 840, "normal": 720, "hard": 600},
}

ROOM_CLEANUP_WAITING_MAX_AGE_SECONDS = env.int(
    "ROOM_CLEANUP_WAITING_MAX_AGE_SECONDS",
    default=7200,
)
ROOM_CLEANUP_ACTIVE_GRACE_SECONDS = env.int(
    "ROOM_CLEANUP_ACTIVE_GRACE_SECONDS",
    default=60,
)

PUZZLE_DIFFICULTY = {
    "easy": {
        "wire_count": 4,
        "rule_count": 4,
        "otp_length": 4,
        "max_strikes": 4,
    },
    "normal": {
        "wire_count": 5,
        "rule_count": 5,
        "otp_length": 6,
        "max_strikes": 3,
    },
    "hard": {
        "wire_count": 6,
        "rule_count": 6,
        "otp_length": 8,
        "max_strikes": 2,
    },
}
PUZZLE_VALIDATOR_ALTERNATIVES = 64
PUZZLE_MAX_GENERATION_ATTEMPTS = 50

GAME_MAX_MESSAGE_BYTES = 8192
SUPERVISOR_MAX_SLEEP_SECONDS = env.float("SUPERVISOR_MAX_SLEEP_SECONDS", default=1.0)
PRESENCE_STALE_SECONDS = env.int("PRESENCE_STALE_SECONDS", default=25)
GAME_ABANDON_SECONDS = env.int("GAME_ABANDON_SECONDS", default=120)
GAME_MAX_TOTAL_EXTENSION_SECONDS = env.int("GAME_MAX_TOTAL_EXTENSION_SECONDS", default=120)
STRIKE_TIME_PENALTY_SECONDS = env.int("STRIKE_TIME_PENALTY_SECONDS", default=0)

ENV_DEFAULTS = {
    "easy": {
        "heat_start": 10,
        "base_rate": 0.35,
        "vault_rate": 0.6,
        "vent_cooling": 0.55,
        "max_open_vents": 2,
        "vent_cooldown_s": 10,
        "action_heat": 1.5,
        "overheat_at": 100,
        "reset_to": 50,
        "lockout_s": 6,
        "override_bonus_s": 45,
        "override_heat": 20,
        "override_max_heat_to_use": 75,
    },
    "normal": {
        "heat_start": 20,
        "base_rate": 0.5,
        "vault_rate": 0.8,
        "vent_cooling": 0.55,
        "max_open_vents": 2,
        "vent_cooldown_s": 12,
        "action_heat": 2,
        "overheat_at": 100,
        "reset_to": 55,
        "lockout_s": 8,
        "override_bonus_s": 40,
        "override_heat": 25,
        "override_max_heat_to_use": 70,
    },
    "hard": {
        "heat_start": 25,
        "base_rate": 0.6,
        "vault_rate": 1.0,
        "vent_cooling": 0.5,
        "max_open_vents": 2,
        "vent_cooldown_s": 15,
        "action_heat": 2.5,
        "overheat_at": 100,
        "reset_to": 60,
        "lockout_s": 10,
        "override_bonus_s": 30,
        "override_heat": 30,
        "override_max_heat_to_use": 65,
    },
}

ENV_CONFIG = {diff: dict(vals) for diff, vals in ENV_DEFAULTS.items()}
# Phase 7 Step 9 balance tuning for 'easy' (strictly within +-25% of ENV_DEFAULTS):
ENV_CONFIG["easy"].update(
    {
        "base_rate": 0.42,  # +20.0% from 0.35
        "vault_rate": 0.72,  # +20.0% from 0.60
        "vent_cooling": 0.48,  # -12.7% from 0.55
    }
)
ENV_SWEEP_INTERVAL_MS = env.int("ENV_SWEEP_INTERVAL_MS", default=500)
ENV_COORDINATOR_ACTION_MIN_INTERVAL_MS = env.int(
    "ENV_COORDINATOR_ACTION_MIN_INTERVAL_MS",
    default=400,
)

JUDGE_MAX_SPECTATORS = env.int("JUDGE_MAX_SPECTATORS", default=20)
JUDGE_MSG_RATE_PER_SEC = env.int("JUDGE_MSG_RATE_PER_SEC", default=5)
JUDGE_EVENT_BACKLOG = env.int("JUDGE_EVENT_BACKLOG", default=200)
JUDGE_METRICS_INTERVAL_SECONDS = env.float("JUDGE_METRICS_INTERVAL_SECONDS", default=2.0)
JUDGE_FAILED_ATTEMPTS_LIMIT = env.int("JUDGE_FAILED_ATTEMPTS_LIMIT", default=10)
JUDGE_FAILED_ATTEMPTS_WINDOW_SECONDS = env.int(
    "JUDGE_FAILED_ATTEMPTS_WINDOW_SECONDS",
    default=300,
)
METRICS_WINDOW_SIZE = env.int("METRICS_WINDOW_SIZE", default=200)

ENGINE_VERSION = env("ENGINE_VERSION", default="1")
QUESTION_GENERATOR_BACKEND = env("QUESTION_GENERATOR_BACKEND", default="none")
DEMO_MODE = env.bool("DEMO_MODE", default=False)
REPLAY_IDLE_GAP_SECONDS = env.int("REPLAY_IDLE_GAP_SECONDS", default=15)
REPLAY_NEAR_MISS_HEAT = env.int("REPLAY_NEAR_MISS_HEAT", default=90)
REPLAY_CACHE_TTL = env.int("REPLAY_CACHE_TTL", default=3600)
REPLAY_MAX_FRAMES = env.int("REPLAY_MAX_FRAMES", default=2000)
REPLAY_RATE_LIMIT_PER_MIN = env.int("REPLAY_RATE_LIMIT_PER_MIN", default=60)
FINISHED_SESSION_RETENTION_DAYS = env.int("FINISHED_SESSION_RETENTION_DAYS", default=30)

# Master Project v2: Education, Hints, Review Tokens, Lifecycle, and AI Generation Defaults
HT_QUIZ_BUDGET = {
    "easy": env.int("HT_QUIZ_BUDGET_EASY", default=90),
    "normal": env.int("HT_QUIZ_BUDGET_NORMAL", default=60),
    "hard": env.int("HT_QUIZ_BUDGET_HARD", default=45),
}
HT_HINTS = {
    "easy": env.int("HT_HINTS_EASY", default=3),
    "normal": env.int("HT_HINTS_NORMAL", default=2),
    "hard": env.int("HT_HINTS_HARD", default=1),
}
HT_HINT_COST_S = {
    "easy": env.int("HT_HINT_COST_S_EASY", default=5),
    "normal": env.int("HT_HINT_COST_S_NORMAL", default=10),
    "hard": env.int("HT_HINT_COST_S_HARD", default=15),
}
HT_REVIEW_TOKENS = {
    "easy": env.int("HT_REVIEW_TOKENS_EASY", default=2),
    "normal": env.int("HT_REVIEW_TOKENS_NORMAL", default=2),
    "hard": env.int("HT_REVIEW_TOKENS_HARD", default=1),
}
HT_PASS_MARK = env.float("HT_PASS_MARK", default=0.60)
HT_HEAT_HINT = env.float("HT_HEAT_HINT", default=4.0)
HT_HEAT_REVIEW = env.float("HT_HEAT_REVIEW", default=8.0)

# Mission: System Rescue timers & hints
SYSTEM_RESCUE_DURATION_SECONDS = {
    "easy": env.int("SYSTEM_RESCUE_DURATION_EASY", default=1200),
    "normal": env.int("SYSTEM_RESCUE_DURATION_NORMAL", default=900),
    "hard": env.int("SYSTEM_RESCUE_DURATION_HARD", default=720),
}
HT_RESCUE_HINTS = {
    "easy": env.int("HT_RESCUE_HINTS_EASY", default=3),
    "normal": env.int("HT_RESCUE_HINTS_NORMAL", default=2),
    "hard": env.int("HT_RESCUE_HINTS_HARD", default=1),
}
HT_RESCUE_HINT_COST_S = {
    "easy": env.int("HT_RESCUE_HINT_COST_EASY", default=5),
    "normal": env.int("HT_RESCUE_HINT_COST_NORMAL", default=10),
    "hard": env.int("HT_RESCUE_HINT_COST_HARD", default=15),
}
HT_START_COUNTDOWN_S = env.int("HT_START_COUNTDOWN_S", default=3)
HT_ROUND_BANNER_S = env.int("HT_ROUND_BANNER_S", default=3)
HT_ABANDON_WAITING_S = env.int("HT_ABANDON_WAITING_S", default=1800)
HT_HOST_TRANSFER_S = env.int("HT_HOST_TRANSFER_S", default=60)
HT_JUDGE_COOKIE_TTL_S = env.int("HT_JUDGE_COOKIE_TTL_S", default=14400)

HT_AI_ENABLED = env.bool("HT_AI_ENABLED", default=True)
HT_AI_PROVIDER = env("HT_AI_PROVIDER", default="anthropic")
HT_AI_API_KEY = env("HT_AI_API_KEY", default="")
HT_AI_MODEL = env("HT_AI_MODEL", default="claude-haiku-4-5")
HT_AI_TIMEOUT_S = env.int("HT_AI_TIMEOUT_S", default=20)
HT_AI_MAX_TOKENS = env.int("HT_AI_MAX_TOKENS", default=3000)
HT_AI_CONCURRENCY = env.int("HT_AI_CONCURRENCY", default=5)
HT_AI_JOB_TIMEOUT_S = env.int("HT_AI_JOB_TIMEOUT_S", default=60)
HT_AI_DAILY_BUDGET_USD = env.float("HT_AI_DAILY_BUDGET_USD", default=5.00)
HT_AI_CACHE_DAYS = env.int("HT_AI_CACHE_DAYS", default=7)
HT_FAKE_AI = env.bool("HT_FAKE_AI", default=False)

LOG_FORMAT = env("LOG_FORMAT", default="json")
METRICS_AUTH_TOKEN = env("METRICS_AUTH_TOKEN", default="")

# WebRTC Voice Comms (STUN/TURN)
WEBRTC_STUN_URLS = env.list("WEBRTC_STUN_URLS", default=["stun:stun.l.google.com:19302"])
WEBRTC_TURN_URLS = env.list("WEBRTC_TURN_URLS", default=[])
WEBRTC_TURN_USERNAME = env("WEBRTC_TURN_USERNAME", default="")
WEBRTC_TURN_CREDENTIAL = env("WEBRTC_TURN_CREDENTIAL", default="")
WEBRTC_ICE_SERVERS: list[dict[str, object]] = []
if WEBRTC_STUN_URLS:
    WEBRTC_ICE_SERVERS.append({"urls": WEBRTC_STUN_URLS})
if WEBRTC_TURN_URLS:
    _turn_entry: dict[str, object] = {"urls": WEBRTC_TURN_URLS}
    if WEBRTC_TURN_USERNAME:
        _turn_entry["username"] = WEBRTC_TURN_USERNAME
    if WEBRTC_TURN_CREDENTIAL:
        _turn_entry["credential"] = WEBRTC_TURN_CREDENTIAL
    WEBRTC_ICE_SERVERS.append(_turn_entry)
SENTRY_DSN = env("SENTRY_DSN", default="")
SENTRY_TRACES_SAMPLE_RATE = env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.0)
if SENTRY_DSN:
    from apps.core.sentry import init_sentry

    init_sentry(SENTRY_DSN, traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "redact_tokens": {
            "()": "apps.core.logging.TokenRedactingFilter",
        },
    },
    "formatters": {
        "simple": {
            "format": "[{levelname}] {name}: {message}",
            "style": "{",
        },
        "json": {
            "()": "apps.core.logging.JsonStructuredFormatter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": LOG_FORMAT if LOG_FORMAT in ("json", "simple") else "json",
            "filters": ["redact_tokens"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django.server": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "daphne": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "apps": {"handlers": ["console"], "level": "INFO", "propagate": False},
    },
}
