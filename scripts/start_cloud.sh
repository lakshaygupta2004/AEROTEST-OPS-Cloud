#!/usr/bin/env bash
set -euo pipefail

# Ensure SQLite and artifact directories exist and are writable by non-root user
DB_PATH="${AEROTEST_SQLITE_PATH:-/tmp/aerotest-data/aerotest_ops.db}"
ART_DIR="${AEROTEST_ARTIFACTS_DIR:-/tmp/aerotest-data/artifacts}"

mkdir -p "$(dirname "$DB_PATH")" "$ART_DIR"

export AEROTEST_RUNTIME_PROFILE="${AEROTEST_RUNTIME_PROFILE:-cloud}"
export AEROTEST_DEPLOYMENT_MODE="${AEROTEST_DEPLOYMENT_MODE:-protected_cloud}"
export AEROTEST_HOST="${AEROTEST_HOST:-0.0.0.0}"
export PORT="${PORT:-10000}"

echo "[AEROTEST OPS] Starting profile=${AEROTEST_RUNTIME_PROFILE} mode=${AEROTEST_DEPLOYMENT_MODE} host=${AEROTEST_HOST} port=${PORT} persistent=${AEROTEST_STORAGE_PERSISTENT:-false}"
exec python /app/app.py
