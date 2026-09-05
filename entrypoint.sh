#!/bin/sh
set -e

# Nivara Autonomous Corporate Financial Controller
# Container Entrypoint Script

DATA_DIR="${NIVARA_DATA_DIR:-/app/data}"

# 1. Initialize persistent storage directory structure
mkdir -p "${DATA_DIR}/companies"
mkdir -p "${DATA_DIR}/logs"
mkdir -p "${DATA_DIR}/contexts"
mkdir -p "${DATA_DIR}/backups"

# 2. Check environment configuration and security constraints
echo "[Nivara Entrypoint] Running pre-flight configuration audit..."
python scripts/check_env.py || {
    echo "================================================================================"
    echo " [CRITICAL CONFIGURATION ERROR]                                                "
    echo " Pre-flight environment audit failed. Resolve errors above before starting.   "
    echo "================================================================================"
    exit 1
}

# 3. Execute database migrations
echo "[Nivara Entrypoint] Applying schema migrations..."
python -m src.db_migrations || {
    echo "[Nivara Entrypoint] Warning: Schema migration command returned non-zero code. Continuing startup..."
}

echo "[Nivara Entrypoint] Initialization complete. Executing command: $@"
exec "$@"
