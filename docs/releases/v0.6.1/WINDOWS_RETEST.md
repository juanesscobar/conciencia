# Windows Retest Guide — repeating Installation Test #001

Goal: confirm on the original Windows machine (`C:\Users\Pc juan\mission-control`, no virtualization, no Docker Desktop, PowerShell) that the v0.6.1 fixes hold.

Prerequisites: Windows x64, PowerShell 5.1 or PowerShell 7, Python 3.11+ installed and on `PATH` (`python --version` or `py -3.11 --version`). No Docker, no WSL, no API keys.

## 1. Get the release branch

```powershell
cd C:\Users\Pc juan
git clone https://github.com/juanesscobar/mission-control.git mission-control-v061
cd mission-control-v061
git checkout release/v0.6.1-developer-experience   # only after the branch is pushed (needs approval)
```

If the branch is delivered as a patch/bundle instead, apply it before continuing.

## 2. Install (Profile A: local CLI)

```powershell
cd C:\Users\Pc juan\mission-control-v061
pwsh -File scripts\install.ps1        # or: powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

Expected, in order: Python >= 3.11 detected, venv created at `.venv`, `conciencia-platform` installed, `conciencia --version` prints `conciencia 0.6.1`, `setup --local` prints `[OK]` lines, `doctor` ends with `Overall: READY  (state: READY)`.

Manual equivalent if you prefer not to run a script:

```powershell
cd backend
py -3.11 -m venv ..\.venv
..\.venv\Scripts\python.exe -m pip install .
..\.venv\Scripts\conciencia.exe setup --local
..\.venv\Scripts\conciencia.exe doctor
```

## 3. Verify the reported DX items

| Check | Command | Expected |
|---|---|---|
| DX-003 PATH | `.\.venv\Scripts\conciencia.exe --version` | `conciencia 0.6.1`; activating the venv makes plain `conciencia` work |
| DX-004 path | `$env:DATABASE_URL="sqlite:///./backend\prueba.db"; .\.venv\Scripts\conciencia.exe doctor --json` (run from the repo root) | DB file at `<repo>\backend\prueba.db`, **never** `backend\backend\...`; remove the variable afterwards |
| DX-005/DX-007 empty DB | `$env:CONCIENCIA_HOME="$env:TEMP\conciencia-empty"; Remove-Item -Recurse -Force $env:CONCIENCIA_HOME -ErrorAction SilentlyContinue; $env:DATABASE_URL=""; .\.venv\Scripts\conciencia.exe doctor` | prints `NOT_INITIALIZED` + `conciencia setup --local`; **no traceback**; exit code 1 |
| DX-006 bootstrap | `.\.venv\Scripts\conciencia.exe setup --local` twice | second run shows `0 creadas en esta ejecucion`, `0 creados, 11 actualizados` |
| DX-008 wheel | `cd backend; ..\.venv\Scripts\python.exe -m pip wheel . --no-deps -w dist; ..\.venv\Scripts\python.exe -m venv ..\.venv-wheel; ..\.venv-wheel\Scripts\python.exe -m pip install dist\conciencia_platform-0.6.1-py3-none-any.whl; ..\.venv-wheel\Scripts\conciencia.exe --version` | wheel contains `app/*`; command runs in a venv that never saw the repo |
| P0 first mission | `.\.venv\Scripts\conciencia.exe demo` | mission `completed`, 1 approval gate approved, steps marked `(simulated)`, cost `$0.00`, no API keys set |

## 4. Record measurements

Time each of: install (clone → `conciencia --version`), `setup --local`, `doctor`, `demo`. Paste them into `CLEAN_INSTALL_BENCHMARK.md` (fill the "original Windows machine" column) and note the OS build and Python version.

## 5. Docker quickstart (optional, needs Docker)

```powershell
pwsh -File scripts\quickstart.ps1
# then open http://localhost:8080  (API docs: http://localhost:8000/docs)
```

No TLS certificates and no static secrets are needed: `SECRET_KEY` is generated into `.env` if absent.

## 6. What to report back

- exit codes and full output of any failing command;
- `conciencia doctor --json` output;
- whether any step needed manual work;
- total wall time from `install` to a completed `conciencia demo`.
