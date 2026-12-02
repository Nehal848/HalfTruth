#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
    echo "Usage: $0 <path-to-backup.dump>" >&2
    exit 1
fi

DUMP_FILE="$1"
CHECKSUM_FILE="${DUMP_FILE}.sha256"

if [[ -z "${DATABASE_URL:-}" ]]; then
    echo "DATABASE_URL must be set." >&2
    exit 1
fi

if [[ ! -f "${DUMP_FILE}" ]]; then
    echo "Dump file not found: ${DUMP_FILE}" >&2
    exit 1
fi

if [[ ! -f "${CHECKSUM_FILE}" ]]; then
    echo "Checksum file missing: ${CHECKSUM_FILE}" >&2
    exit 1
fi

echo "Verifying SHA-256 checksum..."
if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c "${CHECKSUM_FILE}"
else
    shasum -a 256 -c "${CHECKSUM_FILE}"
fi

echo "Restoring database from ${DUMP_FILE}..."
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="${DATABASE_URL}" "${DUMP_FILE}"

echo "Verifying schema migrations and restored row count..."
python manage.py migrate --noinput
python manage.py shell -c "from apps.game.models import GameSession; print('Restored GameSession count:', GameSession.objects.count())"
