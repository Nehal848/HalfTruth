# Generated Settings & Defaults (`config/settings/base.py`)

> Auto-generated from `config/settings/base.py`. Secret-like values are redacted.

| Setting Key | Default Summary |
|---|---|
| `ALLOWED_HOSTS` | `<env-configured>` |
| `ASGI_APPLICATION` | `'config.asgi.application'` |
| `AUTH_PASSWORD_VALIDATORS` | `[{'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'}, ...` |
| `BASE_DIR` | `<env-configured>` |
| `CHANNEL_LAYERS` | `<env-configured>` |
| `CSP_REPORT_LIMIT_PER_MIN` | `60` |
| `CSP_REPORT_ONLY` | `False` |
| `CSRF_COOKIE_SAMESITE` | `'Lax'` |
| `CSRF_TRUSTED_ORIGINS` | `<env-configured>` |
| `DATABASES` | `<env-configured>` |
| `DEBUG` | `<env-configured>` |
| `DEFAULT_AUTO_FIELD` | `'django.db.models.BigAutoField'` |
| `DEMO_MODE` | `False` |
| `ENGINE_VERSION` | `'1'` |
| `ENV_CONFIG` | `{'easy': {'heat_start': 10, 'base_rate': 0.42, 'vault_rate': 0.72, 'vent_cooling': 0.48...` |
| `ENV_COORDINATOR_ACTION_MIN_INTERVAL_MS` | `400` |
| `ENV_DEFAULTS` | `{'easy': {'heat_start': 10, 'base_rate': 0.35, 'vault_rate': 0.6, 'vent_cooling': 0.55,...` |
| `ENV_SWEEP_INTERVAL_MS` | `500` |
| `FINISHED_SESSION_RETENTION_DAYS` | `30` |
| `GAME_ABANDON_SECONDS` | `120` |
| `GAME_DURATION_SECONDS` | `{'3P': {'easy': 720, 'normal': 720, 'hard': 720}, '4P': {'easy': 720, 'normal': 720, 'h...` |
| `GAME_MAX_MESSAGE_BYTES` | `8192` |
| `GAME_MAX_TOTAL_EXTENSION_SECONDS` | `120` |
| `HT_ABANDON_WAITING_S` | `1800` |
| `HT_AI_API_KEY` | `''` |
| `HT_AI_CACHE_DAYS` | `7` |
| `HT_AI_CONCURRENCY` | `5` |
| `HT_AI_DAILY_BUDGET_USD` | `5.0` |
| `HT_AI_ENABLED` | `True` |
| `HT_AI_JOB_TIMEOUT_S` | `60` |
| `HT_AI_MAX_TOKENS` | `3000` |
| `HT_AI_MODEL` | `'claude-haiku-4-5'` |
| `HT_AI_PROVIDER` | `'anthropic'` |
| `HT_AI_TIMEOUT_S` | `20` |
| `HT_FAKE_AI` | `False` |
| `HT_HEAT_HINT` | `4.0` |
| `HT_HEAT_REVIEW` | `8.0` |
| `HT_HINTS` | `{'easy': 3, 'normal': 2, 'hard': 1}` |
| `HT_HINT_COST_S` | `{'easy': 5, 'normal': 10, 'hard': 15}` |
| `HT_HOST_TRANSFER_S` | `60` |
| `HT_JUDGE_COOKIE_TTL_S` | `14400` |
| `HT_PASS_MARK` | `0.6` |
| `HT_QUIZ_BUDGET` | `{'easy': 90, 'normal': 60, 'hard': 45}` |
| `HT_RESCUE_HINTS` | `{'easy': 3, 'normal': 2, 'hard': 1}` |
| `HT_RESCUE_HINT_COST_S` | `{'easy': 5, 'normal': 10, 'hard': 15}` |
| `HT_REVIEW_TOKENS` | `{'easy': 2, 'normal': 2, 'hard': 1}` |
| `HT_ROUND_BANNER_S` | `3` |
| `HT_START_COUNTDOWN_S` | `3` |
| `INSTALLED_APPS` | `['daphne', 'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes'...` |
| `JUDGE_EVENT_BACKLOG` | `200` |
| `JUDGE_FAILED_ATTEMPTS_LIMIT` | `10` |
| `JUDGE_FAILED_ATTEMPTS_WINDOW_SECONDS` | `300` |
| `JUDGE_MAX_SPECTATORS` | `20` |
| `JUDGE_METRICS_INTERVAL_SECONDS` | `2.0` |
| `JUDGE_MSG_RATE_PER_SEC` | `5` |
| `LANGUAGE_CODE` | `'en-us'` |
| `LOBBY_ACTION_LIMIT_PER_MIN` | `60` |
| `LOGGING` | `{'version': 1, 'disable_existing_loggers': False, 'filters': {'redact_tokens': {'()': '...` |
| `LOG_FORMAT` | `'json'` |
| `METRICS_AUTH_TOKEN` | `''` |
| `METRICS_WINDOW_SIZE` | `200` |
| `MIDDLEWARE` | `['django.middleware.security.SecurityMiddleware', 'whitenoise.middleware.WhiteNoiseMidd...` |
| `PRESENCE_STALE_SECONDS` | `25` |
| `PUZZLE_DIFFICULTY` | `{'easy': {'wire_count': 4, 'rule_count': 4, 'otp_length': 4, 'max_strikes': 4}, 'normal...` |
| `PUZZLE_MAX_GENERATION_ATTEMPTS` | `50` |
| `PUZZLE_VALIDATOR_ALTERNATIVES` | `64` |
| `QUESTION_GENERATOR_BACKEND` | `'none'` |
| `REDIS_URL` | `<env-configured>` |
| `REPLAY_CACHE_TTL` | `3600` |
| `REPLAY_IDLE_GAP_SECONDS` | `15` |
| `REPLAY_MAX_FRAMES` | `2000` |
| `REPLAY_NEAR_MISS_HEAT` | `90` |
| `REPLAY_RATE_LIMIT_PER_MIN` | `60` |
| `ROOM_CLEANUP_ACTIVE_GRACE_SECONDS` | `60` |
| `ROOM_CLEANUP_WAITING_MAX_AGE_SECONDS` | `7200` |
| `ROOM_CREATE_LIMIT_PER_HOUR` | `10` |
| `ROOM_CREATE_MAX_ACTIVE_PER_IP` | `3` |
| `ROOM_JOIN_LIMIT_PER_10M` | `30` |
| `ROOM_JOIN_UNKNOWN_LIMIT_PER_10M` | `8` |
| `ROOT_URLCONF` | `'config.urls'` |
| `SECRET_KEY` | `<redacted>` |
| `SECURE_CONTENT_TYPE_NOSNIFF` | `True` |
| `SECURE_CROSS_ORIGIN_OPENER_POLICY` | `'same-origin'` |
| `SECURE_REFERRER_POLICY` | `'same-origin'` |
| `SENTRY_DSN` | `''` |
| `SENTRY_TRACES_SAMPLE_RATE` | `0.0` |
| `SESSION_COOKIE_AGE` | `43200` |
| `SESSION_COOKIE_HTTPONLY` | `True` |
| `SESSION_COOKIE_SAMESITE` | `'Lax'` |
| `SESSION_SAVE_EVERY_REQUEST` | `False` |
| `STATICFILES_DIRS` | `[WindowsPath('D:/HalfTruth/static')]` |
| `STATIC_ROOT` | `WindowsPath('D:/HalfTruth/staticfiles')` |
| `STATIC_URL` | `'static/'` |
| `STRIKE_TIME_PENALTY_SECONDS` | `0` |
| `SUPERVISOR_MAX_SLEEP_SECONDS` | `1.0` |
| `SYSTEM_RESCUE_DURATION_SECONDS` | `{'easy': 720, 'normal': 720, 'hard': 720}` |
| `TEMPLATES` | `[{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [WindowsPath('D...` |
| `TIME_ZONE` | `'UTC'` |
| `TRUSTED_PROXY_COUNT` | `0` |
| `USE_I18N` | `True` |
| `USE_TZ` | `True` |
| `WEBRTC_ICE_SERVERS` | `[{'urls': ['stun:stun.l.google.com:19302']}, {'urls': ['turn:a.relay.metered.ca:80', 't...` |
| `WEBRTC_STUN_URLS` | `['stun:stun.l.google.com:19302']` |
| `WEBRTC_TURN_CREDENTIAL` | `'ZhihtTxpdEdKBz/j'` |
| `WEBRTC_TURN_URLS` | `['turn:a.relay.metered.ca:80', 'turns:a.relay.metered.ca:443?transport=tcp']` |
| `WEBRTC_TURN_USERNAME` | `'f39e7878fb19608757b4db6e'` |
| `WSGI_APPLICATION` | `'config.wsgi.application'` |
| `WS_MAX_CONCURRENT_PER_IP` | `20` |
| `WS_MAX_DICT_KEYS` | `32` |
| `WS_MAX_JSON_DEPTH` | `6` |
| `WS_MAX_STRING_LEN` | `512` |
| `WS_NEW_PER_MIN_PER_IP` | `10` |
| `WS_OUTBOUND_MAX_BYTES` | `1048576` |
| `WS_OUTBOUND_MAX_MESSAGES` | `100` |
| `X_FRAME_OPTIONS` | `'DENY'` |
