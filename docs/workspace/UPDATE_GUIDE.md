# Update Guide (owner) — updating Conciencia without losing your workspace

What is preserved by design across upgrades:

| Data | Location | Preserved? |
|---|---|---|
| Workspace registry, index, policies, devices, schedules, runs | `%USERPROFILE%\.conciencia\data\conciencia.db` (SQLite) | ✅ file untouched; new tables/columns added additively by schema sync |
| Device identity | `local_devices` table (same DB) | ✅ |
| Project metadata | `<project>\.conciencia\project.yaml` + `context.md` | ✅ never touched by upgrade |
| Settings (non-secret), context packs | same DB | ✅ |
| Secrets | env vars / `.env` / system store | ✅ never in the DB export/upgrade path |

## Procedure (wheel / pip install)

```powershell
# optional backup (copy while Conciencia is not running)
Copy-Item "$env:USERPROFILE\.conciencia\data\conciencia.db" "$env:USERPROFILE\.conciencia\data\conciencia.db.bak-$(Get-Date -Format yyyyMMddHHmmss)"

# install the new version into the same venv (upgrade in place)
& .\.venv\Scripts\python.exe -m pip install --upgrade .\conciencia_platform-0.7.0b1-py3-none-any.whl

# apply additive schema sync (creates new tables/columns; never drops data)
& .\.venv\Scripts\conciencia.exe setup --local

# verify
& .\.venv\Scripts\conciencia.exe --version
& .\.venv\Scripts\conciencia.exe doctor
& .\.venv\Scripts\conciencia.exe home
```

From a git checkout: `git pull` then re-run `scripts\install.ps1 -VenvPath .venv` (same venv) — data is outside the repo.

## Rollback

Reinstall the previous wheel in the same venv (`pip install --force-reinstall <previous>.whl`). Data created by the new
version (e.g. `local_devices`, `schedules`) is ignored by older versions; no destructive migration was applied.

## Migration to another machine

`conciencia workspace export --out manifest.json` → on the other machine `setup --local` → `workspace import manifest.json`
(preview) → `workspace import manifest.json --apply` → `workspace scan` (index is a local cache and is rebuilt).
