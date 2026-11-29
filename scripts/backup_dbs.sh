#!/usr/bin/env bash
# Sichert epg.db, imdb.db und app.db konsistent per SQLite-Backup-API.
#
#   ./scripts/backup_dbs.sh [--dest ZIELORDNER]
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -x .venv/bin/python ]; then
  PYTHON="${PYTHON:-.venv/bin/python}"
else
  PYTHON="${PYTHON:-python3}"
fi

exec "$PYTHON" -m tvguide backup "$@"
