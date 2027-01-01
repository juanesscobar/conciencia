# conciencia.software — quickstart patch (prepared, NOT deployed)

The public site lives in a separate repository/worktree (`C:\Users\<user>\.openclaw\workspace\conciencia-software`,
branch `gtm/cap-gtm-001-control-plane-landing`). Per the authorization limits of this mission **no change was made
there and nothing was deployed**. This document is the ready-to-paste patch for the site's quickstart section.

## Rules for the site copy

- Only advertise what exists today: local CLI (Profile A) and Docker quickstart (Profile B, HTTP, no TLS).
- Do **not** advertise `pip install conciencia-platform` until the package is actually published to PyPI
  (`conciencia-platform` returned 404 at 2027-01-01; publication requires owner approval).
- Do **not** advertise cloud/managed hosting (not available).
- Docker production compose (`docker-compose.yml`) is self-hosted production (Postgres + Redis + TLS) — separate path.
- Keep PowerShell and Bash blocks separate; no `export` in PowerShell.

## Suggested section (EN)

### Try Conciencia locally — no Docker, no API keys

```powershell
# Windows (PowerShell, Python 3.11+)
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
.\scripts\install.ps1
.venv\Scripts\Activate.ps1
conciencia demo
```

```bash
# Linux / macOS (Python 3.11+)
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
sh scripts/install.sh
. .venv/bin/activate
conciencia demo
```

What happens: `conciencia setup --local` builds a local SQLite workspace in `~/.conciencia` (schema, 11 built-in
agents, simulated LLM runtime, local approver) and `conciencia demo` runs a deterministic first mission —
create → plan → run → human approval gate → completed — with `$0` cost and zero external calls.

Run `conciencia doctor` at any time: `READY / DEGRADED / NOT_INITIALIZED / BLOCKED` with an actionable next step.

### Run with Docker (local quickstart, HTTP)

```bash
pwsh -File scripts/quickstart.ps1     # Windows (or: sh scripts/quickstart.sh)
```

Optional requirement: Docker Desktop/Engine. It generates a random `SECRET_KEY` into `.env` if missing, uses a
SQLite volume, no TLS certificates, and publishes only `http://localhost:8080` (UI) and `http://localhost:8000/docs`.

### Self-host production

`docker-compose.yml` with PostgreSQL, Redis, nginx TLS and secrets in `.env` (see `.env.example`).

## Suggested section (ES)

### Probá Conciencia en local — sin Docker y sin API keys

```powershell
# Windows (PowerShell, Python 3.11+)
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
.\scripts\install.ps1
.venv\Scripts\Activate.ps1
conciencia demo
```

```bash
# Linux / macOS (Python 3.11+)
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
sh scripts/install.sh
. .venv/bin/activate
conciencia demo
```

`conciencia setup --local` crea el workspace SQLite en `~/.conciencia` (esquema, 11 agentes, runtime simulado,
aprobador local) y `conciencia demo` ejecuta una primera misión determinista: crear → planear → ejecutar →
aprobación humana → completada, con costo `$0` y sin llamadas externas.

### Con Docker (quickstart local, HTTP)

```bash
pwsh -File scripts/quickstart.ps1     # o: sh scripts/quickstart.sh
```

Requiere Docker. Genera un `SECRET_KEY` aleatorio en `.env` si falta, usa un volumen SQLite, sin TLS, y publica
solo `http://localhost:8080` (UI) y `http://localhost:8000/docs`.

## Where to apply it (when the owner approves)

1. Open the site repo at `conciencia-software`, branch `gtm/cap-gtm-001-control-plane-landing`.
2. Find the landing quickstart/CTA component (`docs/` in that repo lists the current sections) and replace the
   previous "3 commands with docker compose up" copy with the blocks above.
3. Remove any claim of pyPI install or managed cloud if present.
4. Local preview with the site's own tooling; no deploy without explicit approval.
