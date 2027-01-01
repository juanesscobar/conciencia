# Clean Install Benchmark — v0.6.1 (T0 → T4)

## Environment

| Item | Value |
|---|---|
| Host | Windows 11 x64 (`LAPTOP-9IR9HR87`), PowerShell 5.1 |
| Python | 3.11.3 (venv created from `mission-control/.venv311`) |
| Artifact | `conciencia_platform-0.6.1-py3-none-any.whl` (417 061 bytes, built with `python -m build`) |
| Install mode | fresh venv per run, **wheel-only** install, cwd outside the repo |
| Working directory | `%TEMP%` (paths with spaces for `CONCIENCIA_HOME`) |
| Provider | `simulated` — no API keys, no `.env` |
| Docker / WSL / virtualization | not used |
| Date | 2027-01-01 |

## T0 → T4 definition

| Marker | Meaning |
|---|---|
| T0 | installation starts (fresh venv creation) |
| T1 | wheel + dependencies installed (`pip install <wheel>` finished) |
| T2 | `conciencia setup --local` finished (schema + agents + simulated runtime + local admin) |
| T3 | `conciencia doctor --json` reports `state == READY` |
| T4 | `conciencia demo --json` reports `ok == true` (first mission completed) |

## Results (measured, same host, sequential runs)

| Segment | Cold (`pip install --no-cache-dir`) | Cached (pip cache enabled) |
|---|---|---|
| T0 → T1 install wheel + deps (net) | **127.51 s** | **120.17 s** |
| T1 → T2 `setup --local` | 6.06 s | 8.15 s |
| T2 → T3 `doctor` (READY) | 3.44 s | 4.88 s |
| T3 → T4 `demo` (mission completed) | 4.97 s | 4.59 s |
| **Total T0 → T4** | **141.98 s (≈ 2 min 22 s)** | **137.79 s (≈ 2 min 18 s)** |

Notes:

- The install leg dominates (≈ 90 % of the total) and is network-bound: 28 third-party packages are downloaded
  (pydantic, SQLAlchemy, httpx, lxml, rich, typer, beautifulsoup4, passlib, bcrypt, ...).
- "Cached" only avoids wheel rebuilds; pip still checks the index, so the difference here is small (≈ 7 s).
- After T1, the product path itself is **≈ 14 s** (setup + doctor + demo).
- `12.24 s` reported earlier was **T1 → T4 only** (setup + doctor + demo), *not* the installation time.Total installation is measured above.

## Commands used

```powershell
# per mode (cold: add --no-cache-dir)
python -m venv "$env:TEMP\conciencia bench venv <mode>"
& "$env:TEMP\conciencia bench venv <mode>\Scripts\python.exe" -m pip install <wheel>
$env:CONCIENCIA_HOME = "$env:TEMP\conciencia bench home <mode>"
conciencia setup --local
conciencia doctor --json      # state == READY
conciencia demo --json        # ok == true
```

Raw JSON: `%TEMP%\bench_v061.json` (copy embedded below).

```json
{
  "cold":   {"install": 127.51, "setup": 6.06, "doctor": 3.44, "demo": 4.97, "total": 141.98},
  "cached": {"install": 120.17, "setup": 8.15, "doctor": 4.88, "demo": 4.59, "total": 137.79}
}
```

## Acceptance check

| Target | Result |
|---|---|
| TTFM < 5 min after Python is available | ✅ 137.79 s (cached) / 141.98 s (cold) including install |
| 0 API keys | ✅ |
| 0 external execution calls | ✅ (simulated provider) |
| $0 real cost | ✅ |
| No virtualization / Docker / WSL | ✅ |

## Pending measurements

- Original Windows test machine (`C:\Users\<user> juan\...`, Python 3.11.9): see `WINDOWS_RETEST.md`.
- Linux / macOS timing: CI job `cli-clean-install` validates correctness on 3 OSes, not timings.
- Docker quickstart: Docker Desktop not operational on this host (see `VALIDATION_REPORT.md`).
