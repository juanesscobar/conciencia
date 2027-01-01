# Context Vault — Spec (Update 3.6, Phase C)

The Vault is the local store of *irreplaceable* continuity data plus a portability layer (manifest v2) and verified
local backups. A remote Vault (Hub) is design-only and requires approval.

## What is irreplaceable vs rebuildable

| Irreplaceable (vaulted) | Rebuildable cache (excluded from manifest) |
|---|---|
| workspace roots (paths, uid, policy), projects, context packs, missions, deliverables, schedules, non-secret settings, agents/workflows definitions | `workspace_artifacts` (index rows), `workspace_fts` (FTS5 index) — rebuilt by `workspace scan` |

## Vault composition (local, implemented pieces)

1. **Manifest v2** — portable JSON (`workspace export`), secrets excluded (key names + textual redaction).
2. **Backups** — `backup create` (SQLite online backup + sha256 sidecar), `backup verify`, `restore preview/apply`
   with automatic safety backup (`docs/product/BACKUP_AND_RECOVERY_MODEL.md`).
3. **Context Packs** — exported inside the manifest with sanitized content; onboarding packs carry `root_id`, and
   revoking a root deletes its derived packs.

## Security rules

- Credentials, API keys, device private material and `.env` files are never part of manifest or backups-of-export.
- Text inside exported fields is redacted (`redact_secrets`: sk-/gh*/AKIA/PEM/keyword assignments).
- Imports are explicit (`--apply`), additive, previewable, and never overwrite existing settings.
- Vault files live under `$CONCIENCIA_HOME` (default `~/.conciencia`): `backups/`, `reports/`, `data/conciencia.db`.

## Remote vault (design only, not implemented)

- Per-workspace key (AES-256-GCM), wrapped per device (Curve25519 box); server stores ciphertext + digests.
- Snapshot = encrypted manifest + metadata digest; sequence number for replay protection.
- Recovery of keys: device enrollment code → re-wrap WSK; lost-all-devices path requires owner-approved recovery code.
- Requires Hub approval; no remote storage is performed today.
