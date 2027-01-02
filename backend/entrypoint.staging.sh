#!/bin/bash
# PRIVATE STAGING entrypoint (Update 4.0).
# Does NOT run the production gunicorn entrypoint: staging serves the read-only MCP HTTP gateway
# on port 8790 with its own CONCIENCIA_HOME (SQLite inside the staging volume).
set -euo pipefail

export CONCIENCIA_HOME="${CONCIENCIA_HOME:-/data}"
mkdir -p "$CONCIENCIA_HOME"

echo "[staging] bootstrap (idempotent) ..."
conciencia setup --local --json >/dev/null

echo "[staging] starting conciencia hub (read-only dashboard) on 0.0.0.0:8791 (container-internal; host loopback only)"
conciencia hub --host 0.0.0.0 --port 8791 >/tmp/hub.log 2>&1 &

echo "[staging] starting conciencia mcp serve-http on 0.0.0.0:8790 (container-internal; published on host loopback only)"
exec conciencia mcp serve-http --host 0.0.0.0 --port 8790
