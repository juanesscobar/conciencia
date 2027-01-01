# Backup and Recovery Model (Update 3.6, Phase D — implemented local)

`app/services/backup_service.py` · CLI `conciencia backup create|list|verify` · `conciencia restore preview|apply`.

## Model

- **Create**: SQLite online backup API from the live DB to `$CONCIENCIA_HOME/backups/backup-<UTCstamp>.db` plus a
  `backup-<stamp>.json` sidecar: `{id, file, created_at, sha256, size_bytes, source_db, counts{tables, workspace_roots,
  workspace_artifacts, missions, projects, context_packs, local_devices}}`. Same-second collisions get a `-2` suffix
  (found by tests: the safety backup must never overwrite the backup being restored).
- **List**: reads sidecar metadata (newest first).
- **Verify**: `file_exists`, `sha256_matches`, `sqlite_integrity` (`pragma integrity_check == ok`), `core_tables_present`
  (`workspace_roots`, `settings`, `missions`). Corrupted/tampered file → `ok: false`.
- **Restore preview**: compares current vs backup counts; `requires_confirmation: true`; changes nothing.
- **Restore apply**: runs verify first (refuses if not ok), takes an automatic **safety backup** of the current DB, then
  copies the backup into the live DB; reports `safety_backup` id for rollback.

## Tested failure modes (`tests/test_update36.py`)

- create/list/verify OK → mutate DB → preview shows drift → apply restores original counts + safety backup exists.
- tampered backup file → verify `ok: false` → restore refuses (`ValueError`).

## Not implemented (documented, requires approval/deps)

- **Encryption at rest** of backups (AES-256-GCM via per-workspace key / `cryptography` dependency) — design in
  CONTEXT_VAULT_SPEC; local backups rely on OS disk encryption today.
- Remote/offline copies (Hub snapshots). Sync never replaces backups.
- Version-compatibility matrix beyond schema sync (old backups restore on newer local schemas via additive sync;
  new backups on older binaries not supported).
