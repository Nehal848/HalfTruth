# Stage 1: Compile Tailwind CSS using pinned standalone CLI binary
FROM debian:bookworm-slim AS css-builder

ARG TARGETARCH=amd64
ENV TAILWIND_VERSION=v3.4.17

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY tailwind.config.js ./
COPY static/css/input.css ./static/css/input.css
COPY templates ./templates
COPY static/js ./static/js

RUN case "${TARGETARCH}" in \
        amd64) TW_ARCH="linux-x64"; TW_SHA="7d24f7fa191d2193b78cd5f5a42a6093e14409521908529f42d80b11fde1f1d4" ;; \
        arm64) TW_ARCH="linux-arm64"; TW_SHA="69b1378b8133192d7d2feb12a116fa12d035594f58db3eff215879e4ad8cf39b" ;; \
        *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && curl -fsSL "https://github.com/tailwindlabs/tailwindcss/releases/download/${TAILWIND_VERSION}/tailwindcss-${TW_ARCH}" -o /tmp/tailwindcss \
    && echo "${TW_SHA}  /tmp/tailwindcss" | sha256sum -c - \
    && chmod +x /tmp/tailwindcss \
    && /tmp/tailwindcss -c tailwind.config.js -i static/css/input.css -o static/css/app.css --minify \
    && rm -f /tmp/tailwindcss

# Stage 2: Runtime Python ASGI image
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && addgroup --system app && adduser --system --ingroup app app

COPY requirements.txt requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock

COPY --chown=app:app . .
COPY --from=css-builder --chown=app:app /build/static/css/app.css ./static/css/app.css

RUN mkdir -p /app/staticfiles \
    && DJANGO_SETTINGS_MODULE=config.settings.prod \
       SECRET_KEY=build-only-placeholder-secret-key-not-used-at-runtime-0123456789 \
       ALLOWED_HOSTS=localhost \
       DATABASE_URL=postgres://halftruth:halftruth@localhost:5432/halftruth \
       REDIS_URL=redis://localhost:6379/0 \
       python manage.py collectstatic --noinput \
    && chown -R app:app /app/staticfiles

USER app

EXPOSE 8000

CMD ["daphne", "--no-server-name", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]

# Stage 3: Dev & Test image (pytest, linters, node for JS unit tests)
FROM runtime AS dev

USER root

RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

USER app
