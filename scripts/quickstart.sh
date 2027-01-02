#!/usr/bin/env sh
# Quickstart Docker local de Conciencia (HTTP, sin TLS, secretos generados).
#
# Genera un SECRET_KEY aleatorio (si .env no tiene uno), levanta
# docker-compose.quickstart.yml y muestra las URLs.
# No requiere certificados TLS ni credenciales externas.
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

if [ ! -f .env ] || ! grep -q '^SECRET_KEY=.\+' .env; then
  SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))' 2>/dev/null || python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  printf '\nSECRET_KEY=%s\n' "$SECRET" >> .env
  echo "==> SECRET_KEY aleatorio agregado a .env"
fi

echo "    docker compose -f docker-compose.quickstart.yml up -d --build"
docker compose -f docker-compose.quickstart.yml up -d --build

echo ""
echo "Conciencia arriba:"
echo "  Frontend: http://localhost:8080"
echo "  API docs: http://localhost:8000/docs"
