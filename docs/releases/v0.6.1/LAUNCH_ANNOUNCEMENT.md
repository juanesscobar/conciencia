# Announcement copy — Conciencia v0.6.1 (early adopters / AI Lounge)

Only verified metrics are used (see `CLEAN_INSTALL_BENCHMARK.md` and `VALIDATION_REPORT.md`).
Do not add claims about PyPI availability, cloud hosting or Docker images — none are published.

## Short post (AI Lounge / Telegram / Discord)

> **Conciencia Platform v0.6.1** — del clon a la primera misión simulada en ~2 min 20 s, sin Docker,
> sin API keys y sin VM.
>
> 4 comandos:
> ```powershell
> git clone https://github.com/juanesscobar/mission-control.git
> cd mission-control
> .\scripts\install.ps1
> .venv\Scripts\Activate.ps1
> conciencia demo
> ```
> Qué es: un *control plane* para trabajo autónomo — misiones, gates de aprobación humana,
> presupuesto, autorización de acciones y trazabilidad de auditoría.
>
> Medido en Windows 11 + Python 3.11.3, venv limpio: T0→T4 = 141,98 s (frío) / 137,79 s (con caché),
> incluida la instalación de 28 paquetes. Demo con provider simulado: costo $0, cero llamadas externas.
>
> Verificado además en CI real: Ubuntu + Windows + macOS (venv limpio solo-wheel), 508 tests locales
> (4 skipped PG-only), 66 tests de gobernanza G1–G4 sobre PostgreSQL 16.2.
>
> Probado localmente: `conciencia setup --local`, `conciencia doctor`, `conciencia demo`.
> `doctor` responde READY / DEGRADED / NOT_INITIALIZED / BLOCKED con el próximo paso exacto.
>
> PyPI y Docker quickstart: el quickstart Docker está validado por CI; la publicación en PyPI está
> pendiente de aprobación del owner (no anunciar `pip install` todavía).
>
> Repo: https://github.com/juanesscobar/conciencia (PR #4, draft)

## English version (short)

> **Conciencia Platform v0.6.1** — from clone to a completed simulated mission in ~2m20s, no Docker,
> no API keys, no VM.
>
> ```bash
> git clone https://github.com/juanesscobar/mission-control.git
> cd mission-control
> sh scripts/install.sh
> . .venv/bin/activate
> conciencia demo
> ```
> What it is: a control plane for autonomous work — missions, human approval gates, budget
> reservations, action authorization and audit trail.
>
> Measured on Windows 11 + Python 3.11.3 (clean venv, wheel-only): T0→T4 = 141.98 s cold /
> 137.79 s cached, including installation of 28 packages. Simulated provider: $0 cost, zero external
> calls.
>
> Verified in real CI on Ubuntu, Windows and macOS (clean venv, wheel-only), 508 local tests
> (4 PostgreSQL-only skipped), 66 G1–G4 governance tests on PostgreSQL 16.2.
>
> PyPI publication is pending owner approval — do not announce `pip install` yet. Docker quickstart
> is validated by CI.

## Longer note (for early-adopter mailing list)

Subject: **Conciencia v0.6.1 — local-first quickstart (2 min, no Docker, no API keys)**

Hi — Conciencia v0.6.1 is a Developer Experience release. What changed:

- **One idempotent bootstrap**: `conciencia setup --local` creates the schema, 11 built-in agents, a
  deterministic simulated runtime and a local approver — no server, no scheduler, no keys. Re-running
  it never duplicates or deletes anything.
- **First simulated mission**: `conciencia demo` creates a mission, plans it, runs it, stops at the
  human approval gate, and completes — showing cost ($0 simulated) and audit trail.
- **Actionable diagnostics**: `doctor`, `health`, `status` share one vocabulary
  (READY / DEGRADED / NOT_INITIALIZED / BLOCKED) and always print the next command.
- **Cross-platform paths**: Windows/macOS/Linux, paths with spaces and Unicode; local state lives in
  `~/.conciencia`, outside the repository.
- **Distribution**: the wheel now ships the full `app` package (it used to ship only `cli.py`); extras
  `web`, `agents`, `worker`; MIT-licensed metadata; wheel + sdist audited for secrets/stray
  files/undeclared deps; CycloneDX SBOM + SHA-256 checksums produced per build.

Known limits (honest): SQLite is used for the local profile and is **not** claimed equivalent to
PostgreSQL for concurrency guarantees — the G1–G4 governance suites run against PostgreSQL.
`conciencia` is on PATH inside the activated venv only. PyPI and a managed cloud are not available
yet.

## What NOT to say yet

- ❌ `pip install conciencia-platform` (not on PyPI yet — pending owner approval).
- ❌ "Docker image available" (images are built with versioned tags in the prepared workflow, not pushed).
- ❌ "Cloud / managed hosting".
- ❌ Any unmeasured timing (use only T0→T4 141.98 s cold / 137.79 s cached).
