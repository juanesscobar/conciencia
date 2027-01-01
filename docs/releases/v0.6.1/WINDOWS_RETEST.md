# Windows Retest Guide — repeating Installation Test #001 on the original machine

Goal: confirm on the original Windows machine (user profile **with spaces**, Python **3.11.9**, PowerShell,
**no Docker**, **no WSL**, **no hardware virtualization**) that the v0.6.1 fixes hold.

Hard rules for this retest:

- Use a **new directory** and a **new virtual environment**. Do **not** delete or modify the previous
  installation (`C:\Users\<user> juan\mission-control` and its `.venv`). The old install stays as-is for comparison.
- No Docker, no WSL, no virtualization, no API keys, no `.env` file.
- Record every exit code and the wall time of each marker (T0..T4, see `CLEAN_INSTALL_BENCHMARK.md`).

## 0. Preconditions

```powershell
python --version       # expect 3.11.9 (or: py -3.11 --version)
```

## 1. Fresh clone of the release branch

```powershell
cd C:\Users\<user> juan
git clone https://github.com/juanesscobar/mission-control.git mission-control-v061
cd mission-control-v061
git checkout release/v0.6.1-developer-experience
git log --oneline -1     # expect the latest commit of the release branch
```

(This does not touch `C:\Users\<user> juan\mission-control`.)

## 2. Timed install (T0 → T1)

```powershell
$t0 = Get-Date
py -3.11 -m venv .venv-v061
.\.venv-v061\Scripts\python.exe -m pip install --no-cache-dir .\backend
$t1 = Get-Date
"T0->T1 = {0:N1}s" -f ($t1 - $t0).TotalSeconds
.\.venv-v061\Scripts\conciencia.exe --version     # expect: conciencia 0.6.1
```

Or run the installer (it does the same and also runs setup + doctor):

```powershell
pwsh -File scripts\install.ps1 -VenvPath .\.venv-v061
```

## 3. Timed setup, doctor, demo (T1 → T4)

```powershell
$env:CONCIENCIA_HOME = "C:\Users\<user> juan\.conciencia-v061"   # isolated, path with spaces
Remove-Item -Recurse -Force $env:CONCIENCIA_HOME -ErrorAction SilentlyContinue
$env:DATABASE_URL = $null

$t1 = Get-Date
.\.venv-v061\Scripts\conciencia.exe setup --local
$t2 = Get-Date
.\.venv-v061\Scripts\conciencia.exe doctor
$t3 = Get-Date
.\.venv-v061\Scripts\conciencia.exe demo
$t4 = Get-Date
"T1->T2 setup {0:N1}s | T2->T3 doctor {1:N1}s | T3->T4 demo {2:N1}s | TOTAL T0->T4 {3:N1}s" -f `
  ($t2-$t1).TotalSeconds, ($t3-$t2).TotalSeconds, ($t4-$t3).TotalSeconds, ($t4-$t0).TotalSeconds
```

Expected: `setup` prints `[OK]` lines; `doctor` ends with `Overall: READY  (state: READY)`; `demo` ends with
`Mission status: completed · run completed`, `1 gate(s) approved`, steps marked `(simulated)`, cost `$0.00`.

## 4. Verify the specific DX items

| Check | Command | Expected |
|---|---|---|
| DX-003 PATH | `.\.venv-v061\Scripts\conciencia.exe --version` then activate the venv and run `conciencia --version` | both print `conciencia 0.6.1` |
| DX-004 path | from the repo root: `$env:DATABASE_URL="sqlite:///./backend\prueba.db"` then `.\.venv-v061\Scripts\conciencia.exe doctor --json` | DB at `<repo>\backend\prueba.db`, never `backend\backend\...`; clear `$env:DATABASE_URL` after |
| DX-005/007 empty DB | fresh `$env:CONCIENCIA_HOME`, empty `DATABASE_URL`: `.\.venv-v061\Scripts\conciencia.exe doctor` | `NOT_INITIALIZED` + `conciencia setup --local`, **no traceback**, exit code 1 |
| DX-006 idempotency | run `setup --local` twice | second run: `0 creadas en esta ejecucion`, `0 creados, 11 actualizados` |
| DX-008 wheel | `cd backend; ..\.venv-v061\Scripts\python.exe -m pip wheel . --no-deps -w dist; cd ..; py -3.11 -m venv .venv-wheel-v061; .\.venv-wheel-v061\Scripts\python.exe -m pip install backend\dist\conciencia_platform-0.6.1-py3-none-any.whl; .\.venv-wheel-v061\Scripts\conciencia.exe --version` | wheel installs and runs in a venv that never saw the repo |
| DX-009 | `.\.venv-v061\Scripts\python.exe -m pip check` | `No broken requirements found.` |
| DX-012 | `Get-Content -Encoding UTF8 docs\DEVELOPMENT.md` | readable; without `-Encoding UTF8` on PS 5.1 mojibake is expected (documentation artifact, not file corruption) |

## 5. Docker quickstart (optional, only if Docker is installed)

```powershell
pwsh -File scripts\quickstart.ps1
# http://localhost:8080 (UI) and http://localhost:8000/docs
```

## 6. What to send back

- the `T0->T4` line and each marker timing;
- the full output of any command that failed, with its exit code;
- `conciencia doctor --json`;
- whether any manual step was needed;
- the OS build and `python --version` used.
