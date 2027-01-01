#!/bin/bash
# Production entrypoint (Docker image).
# Fail fast: a broken schema seed or agent seed must NOT be silently ignored
# (DX-011: previously `python scripts/seed_agents.py || true` hid failures).
set -euo pipefail

echo "[entrypoint] seeding local admin..."
python scripts/seed_local_admin.py

echo "[entrypoint] seeding built-in agents..."
python scripts/seed_agents.py

echo "[entrypoint] starting server..."
exec gunicorn app.main:app \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --workers 4 \
    --timeout 120
