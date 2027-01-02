# LAUNCH CONTENT — Update 4.2 (borradores, sin publicar)

## GitHub — release / README highlights

**Title idea:** Conciencia 0.7.x — Local-first workspace continuity + Workspace Hub (read-only)

- **Local-first, no account:** `pip install -e ".[recovery]"` → `conciencia setup --local` → `workspace add/scan/doctor/search/audit`.
- **Deterministic audits, $0 LLM:** `conciencia workspace audit` creates a Mission → Workflow → MissionRun → Deliverable with cost 0.0 (`simulated: false`).
- **Encrypted portable backups:** DB + reports in one Fernet bundle (PBKDF2), HMAC-authenticated manifest, atomic restores with a lock, active state disabled on restore.
- **Workspace Hub (read-only):** single-file local dashboard (`conciencia hub`, 127.0.0.1:8791) — Home · Workspace · Context · Intelligence · Mission Control · Connect; Ctrl+K, es/en/pt, light/dark, Essential/Operator; separate hub/MCP token scopes.
- **MCP:** STDIO + local HTTP gateway (bearer, per-tool scopes, audit, Host/Origin guard, limits).
- **Security fixes in this round:** hub/MCP token separation, session-only token storage, no demo auth mechanism in production flow, real-browser E2E tests.

**Not yet:** device enrollment / sync push-pull / OAuth (in progress), PyPI publication, hosted dashboard.

## AI Lounge — short post

> Recuperé mi workspace entre dos máquinas sin servidor: un manifest de ~8 KB + un bundle cifrado de ~27 KB.
> Conciencia es local-first: grafo de proyectos, índice offline, auditoría determinista (sin LLM, costo 0) y
> backup cifrado verificable. Ahora suma un Hub read-only con búsqueda Ctrl+K. Sin cuenta, sin API keys.

## Show HN — draft

**Title:** Show HN: Local-first workspace continuity with deterministic audits (no LLM required)

**Body:**
Conciencia started as a control plane for agent missions; this release turns it into something useful on a
single laptop:

1. `conciencia workspace add/scan/search/doctor` — offline index of folders you explicitly authorize.
2. `conciencia workspace audit` — deterministic mission (no LLM, cost 0) producing a report + deliverable + evidence.
3. `conciencia backup create --portable --include-reports --encrypt` — one encrypted bundle for DB + reports;
   restore is atomic, locked, and never reactivates historical schedules/authorizations.
4. `conciencia hub` — a read-only local dashboard (6 views, Ctrl+K, es/en/pt, Essential/Operator).
5. MCP over STDIO and local HTTP (per-tool scopes, audit log, loopback only).

No account, no API keys, no telemetry. Connected mode (device enrollment, selective sync, OAuth) is in progress
and is shown honestly as `remote: not_available` until it exists.

Questions welcome: threat model of the portable backup, MCP transport experience, or what to prioritize next.

## Demo script (90 s)

| t | Scene | Command |
|---|-------|---------|
| 0-10 | Add + scan a project | `conciencia workspace add . && conciencia workspace scan` |
| 10-25 | Deterministic audit | `conciencia workspace audit` (mission + deliverable + report, cost 0) |
| 25-45 | Portable encrypted backup | `conciencia backup create --portable --include-reports --encrypt` |
| 45-65 | New machine restores | `setup --local` → `restore apply <id>` (hidden passphrase prompt) |
| 65-80 | Home shows continuity | `conciencia home` |
| 80-90 | Hub local | `conciencia hub` → 127.0.0.1:8791 (Home + Ctrl+K) |

## Screenshots to attach

`docs/product/screenshots/01-home-essential-dark.png`, `06-mission-control-dark.png`,
`08-command-palette.png`, `09-home-light.png`, `11-home-mobile.png`.
