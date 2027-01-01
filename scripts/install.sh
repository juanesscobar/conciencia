#!/usr/bin/env sh
# Instalador local de Conciencia Platform (Linux / macOS).
#
# Perfil A (Local CLI / Quick Demo): crea un entorno virtual aislado, instala
# el paquete (extras opcionales) y ejecuta `conciencia setup --local`.
#
# - NO descarga ni ejecuta codigo remoto arbitrario (solo el paquete indicado).
# - NO modifica perfiles de shell, PATH global ni politicas del sistema.
# - Idempotente: reutiliza el venv y reinstala/actualiza el paquete.
# - Imprime cada comando antes de ejecutarlo (auditable).
#
# Uso:
#   sh scripts/install.sh [--extras all] [--venv .venv] [--source backend] [--skip-setup]
set -eu

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SOURCE="${REPO_ROOT}/backend"
VENV="${REPO_ROOT}/.venv"
EXTRAS=""
SKIP_SETUP=0

while [ $# -gt 0 ]; do
  case "$1" in
    --source) SOURCE="$2"; shift 2 ;;
    --venv) VENV="$2"; shift 2 ;;
    --extras) EXTRAS="$2"; shift 2 ;;
    --skip-setup) SKIP_SETUP=1; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "Opcion desconocida: $1" >&2; exit 2 ;;
  esac
done

step() { printf '\033[36m==>\033[0m %s\n' "$1"; }
run() { echo "    $*"; "$@"; }

step "Verificando Python (>= 3.11)"
PYTHON=""
for candidate in python3.12 python3.11 python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
      PYTHON="$candidate"; break
    fi
  fi
done
if [ -z "$PYTHON" ]; then
  echo "No se encontro Python 3.11+. Instalalo y reintenta." >&2
  exit 1
fi
echo "    Python: $($PYTHON --version 2>&1)"

step "Creando/reutilizando entorno virtual en ${VENV}"
if [ ! -x "${VENV}/bin/python" ]; then
  run "$PYTHON" -m venv "$VENV"
else
  echo "    venv existente: se reutiliza"
fi

step "Instalando conciencia-platform"
TARGET="$SOURCE"
if [ -n "$EXTRAS" ]; then TARGET="${SOURCE}[${EXTRAS}]"; fi
run "${VENV}/bin/python" -m pip install --upgrade pip
run "${VENV}/bin/python" -m pip install "$TARGET"

step "Verificando entry point"
run "${VENV}/bin/conciencia" --version

if [ "$SKIP_SETUP" -eq 0 ]; then
  step "Inicializando workspace local (setup --local)"
  run "${VENV}/bin/conciencia" setup --local
  step "Diagnostico"
  run "${VENV}/bin/conciencia" doctor
fi

echo ""
echo "Listo. Para usar conciencia en esta terminal:"
echo "    . ${VENV}/bin/activate"
echo "    conciencia demo"
