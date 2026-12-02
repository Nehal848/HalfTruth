#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${1:-${BACKUP_DIR}/halftruth-${TIMESTAMP}.dump}"

mkdir -p "$(dirname "${OUT_FILE}")"

if [[ -z "${DATABASE_URL:-}" ]]; then
    echo "DATABASE_URL must be set (e.g., postgres://user:pass@host:5432/dbname)." >&2
    exit 1
fi

echo "Creating PostgreSQL custom-format backup: ${OUT_FILE}"
pg_dump --format=custom --no-owner --no-privileges --dbname="${DATABASE_URL}" --file="${OUT_FILE}"

if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
else
    shasum -a 256 "${OUT_FILE}" > "${OUT_FILE}.sha256"
fi

echo "Backup complete and checksummed:"
cat "${OUT_FILE}.sha256"
