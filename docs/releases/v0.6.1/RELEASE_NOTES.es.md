# Conciencia Platform v0.6.1 — Notas de versión

**Tema: Developer Experience, Distribución y Confiabilidad Multiplataforma**

Objetivo: que un desarrollador con Python 3.11+ pase de cero a una primera misión completada (simulada) en pocos minutos — sin Docker, sin WSL, sin virtualización y sin API keys.

## Lo destacado

### Probarlo en local en minutos

```powershell
# Windows PowerShell
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
.\scripts\install.ps1
.venv\Scripts\Activate.ps1
conciencia demo
```

```bash
# Linux / macOS
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
sh scripts/install.sh
. .venv/bin/activate
conciencia demo
```

Medición en Windows 11 / Python 3.11.3 (venv limpio, solo wheel): `setup --local` + `doctor` + `demo` ≈ **12 s hasta la primera misión**. El tiempo total de instalación (T0→T4) está en `CLEAN_INSTALL_BENCHMARK.md`.

### Comandos nuevos

- `conciencia setup --local` — bootstrap idempotente del workspace: esquema, 11 agentes built-in, runtime simulado, aprobador local. Sin servidor, sin scheduler, sin API keys, nunca borra datos.
- `conciencia demo` — primera misión simulada determinista: crear → plan → ejecutar → gate de aprobación humana → completar, con trazabilidad (eventos de auditoría) y costos simulados ($0, sin llamadas externas).
- `conciencia --version` — muestra `conciencia 0.6.1`.

### Diagnóstico accionable

`doctor`, `health` y `status` usan un solo vocabulario: **READY / DEGRADED / NOT_INITIALIZED / BLOCKED**. Nunca consultan tablas inexistentes ni imprimen tracebacks por problemas de configuración; cada estado no listo termina con un comando `Next step:`.

### Rutas y configuración

- Nuevo `app/paths.py`: Windows/Linux/macOS, rutas con espacios y Unicode.
- Precedencia: flag explícito → `DATABASE_URL` → `CONCIENCIA_LOCAL_MODE` → `$CONCIENCIA_HOME/config.json` → default.
- Las URLs SQLite relativas se resuelven contra el CWD (corrige `backend/backend/missioncontrol.db`).
- Los datos del perfil local viven fuera del repo: `~/.conciencia/data/conciencia.db` (`CONCIENCIA_HOME` lo cambia).

### Runtime simulado explícito y honesto

`LLM_PROVIDER=simulated` selecciona un provider offline determinista: sin API key, sin red, `cost_usd = 0`, resultados marcados `simulated: true`. La gobernanza no se saltea: gates de aprobación, reservas de presupuesto y eventos de auditoría se ejecutan igual. SQLite no se presenta como equivalente a PostgreSQL para garantías de concurrencia.

### Distribución

- `pyproject.toml` 0.6.1 ahora incluye el paquete `app` (antes el wheel solo tenía `cli.py`), con dependencias core reducidas y extras: `web`, `agents`, `worker`, `dev`, `all`.
- Instaladores nuevos: `scripts/install.ps1`, `scripts/install.sh` (auditables — imprimen cada comando; idempotentes; no tocan PATH global ni políticas).
- Docker: reparada la interpolación de `${POSTGRES_PASSWORD}`/`${REDIS_PASSWORD}` en `docker-compose.yml`; agregado `docker-compose.quickstart.yml` (solo HTTP, volumen SQLite, sin TLS, `SECRET_KEY` aleatorio obligatorio) y `scripts/quickstart.{ps1,sh}`.
- CI: nuevo job `cli-clean-install` — matriz real Windows / Ubuntu / macOS, Python 3.11, venv limpio solo-wheel, casos negativos y demo simulada.

### Tests

- `backend/tests/test_dx_v061.py`: 24 tests nuevos (rutas, idempotencia del bootstrap, diagnóstico, provider simulado, demo, higiene de packaging/packaging).
- Suite completa: **508 passed, 4 skipped (solo PostgreSQL), 0 failed**.
- Suites PostgreSQL de gobernanza G1–G4 sobre PostgreSQL 16.2 embebido (base descartable `mc_gov_test`): **66 passed**.

## Correcciones por identificador

| ID | Resumen |
|---|---|
| DX-001 | Quickstart Docker completado (compose reparado, perfil HTTP, secreto generado) |
| DX-002 | Instrucciones PowerShell + Bash separadas; sin `export` en PowerShell |
| DX-003 | Guía de activación/PATH en README + instaladores |
| DX-004 | Rutas SQLite relativas ya no producen `backend/backend/...` |
| DX-005 | Errores accionables con next steps en lugar de tracebacks |
| DX-006 | Bootstrap de base de datos por CLI (`conciencia setup --local`) |
| DX-007 | `doctor` funciona con bases vacías o no inicializadas |
| DX-008 | Wheel/paquete incluye `app` y funciona en venv limpio (publicación pendiente de aprobación) |
| DX-009 | Core ya no arrastra el stack LangChain/OpenAI (extra `agents`); `email-validator` 2.1.0 retirado (yanked) → 2.4.0; lock reproducible `requirements-core.lock` |
| DX-010 | Bootstrap desacoplado del servidor FastAPI (módulo compartido) |
| DX-011 | Admin local con password aleatoria de un solo uso; seeds idempotentes; `entrypoint.sh` fail-fast (sin `|| true`) |
| DX-012 | Problema de encoding diagnosticado (decodificación ANSI de PowerShell); documentado cómo forzar UTF-8; sin conversión masiva |

## Limitaciones conocidas

- `conciencia` está disponible con el venv activado (no se modifica el PATH global por diseño).
- El quickstart Docker está validado estáticamente; la ejecución end-to-end requiere un host con Docker operativo.
- Las migraciones Alembic y `scripts/` no vienen dentro del wheel.
- No publicado en PyPI / GitHub Releases / registry Docker — requiere aprobación del owner.

## Paquete de evidencia

`docs/releases/v0.6.1/`: `BASELINE.md`, `DX_AUDIT.md`, `IMPLEMENTATION_REPORT.md`, `TEST_EVIDENCE.md`, `CLEAN_INSTALL_BENCHMARK.md`, `RELEASE_READINESS.md`, `RELEASE_NOTES.md`, `RELEASE_NOTES.es.md`, `VALIDATION_REPORT.md`, `WINDOWS_RETEST.md`.
