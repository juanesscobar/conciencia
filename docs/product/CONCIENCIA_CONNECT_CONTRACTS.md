# Conciencia Connect — Contracts (update3.3)

Progressive experience: **Local Free → Optional Account → Device Connect → Export/Import → Selective Sync →
Scheduled Missions → AI Control Plane**. This round implements only the **Workspace Manifest (local, v1)**.
No accounts, no endpoints, no cloud sync.

## CLI surface

| Command | Status | Contract |
|---|---|---|
| `conciencia workspace export [--out FILE]` | ✅ **implemented** | emits `conciencia.workspace.manifest` v1 JSON (secrets excluded). Without `--out` prints JSON; with `--out` writes file + summary. |
| `conciencia workspace import FILE [--apply] [--json]` | ✅ **implemented** | without `--apply`: **preview only** (`requires_confirmation: true`, `applied: false`); with `--apply`: additive import. Rejects kind/version mismatch and **checksum mismatch**. |
| `conciencia devices list [--json]` | [D] design | returns local device registry `[{id, name, fingerprint, created_at, revoked_at, status}]`. No network. |
| `conciencia connect [--workspace REF]` | [D] design | explicit per-workspace consent; prints a short device code; enrolls device pubkey; **no file content by default** (manifest topics only). Requires optional account. |
| `conciencia disconnect [--device ID]` | [D] design | local revocation: device marked revoked, sync cursors purged, tokens invalidated; prints what remains (owned snapshots). |
| `conciencia sync status [--json]` | [D] design | `{policy, cursor, last_push, last_pull, pending, conflicts, device}`; read-only. |
| `conciencia sync --preview [--json]` | [D] design | dry-run of the selective sync allowlist (profile, labels, mission metadata, digests, context pointers); shows exactly what would be uploaded; nothing is sent without explicit confirm. |

## Manifest v1 (implemented) — `app/services/workspace_manifest.py`

```
{
  "manifest_version": 1,
  "kind": "conciencia.workspace.manifest",
  "generated_at": "…Z",
  "generator": "conciencia",
  "secrets_excluded": true,
  "payload": {
    "workspaces": [{label, kind, path, active, exclude_globs}],
    "projects":   [{name, description, status, priority, category, github_repo, tech_stack}],
    "settings":   {non-secret keys only},
    "context_packs": [{title, source, target, project_id, content(sanitized)}],
    "agents":     [{name, role, runtime, provider, model, autonomy_level, capabilities}],
    "workflows":  [{name, status, definition(sanitized)}]
  },
  "checksum": "sha256(canonical payload)"
}
```

- **Secrets excluded by construction**: any key containing `password|secret|token|api_key|apikey|private_key|credential|authorization|bearer` is dropped recursively (settings, context pack content, workflow definitions). Test asserts no fake `ghp_` token appears in the export.
- **Preview fields**: `workspaces {new, existing, missing_path}`, `projects {new, existing}`, `settings {new, existing}`, `context_packs {new, existing}`, `agents_skipped`, `workflows_skipped`, `requires_confirmation`, `applied`.
- **Apply semantics**: additive and idempotent — creates missing projects / settings (never overwrites existing) / context packs (by title+source) / roots whose path exists on this machine (missing paths reported, not created). Agents and workflows are exported but **not imported** in H0.1 (reported as skipped).
- **Hub compatibility**: same schema is the base for Hub manifests; Hub will add per-workspace encryption (see WORKSPACE_SYNC_SECURITY_MODEL.md). Version key allows future v2 migration.

## Tests

`tests/test_workspace_manifest.py` (4): secrets excluded + checksum; tampered manifest rejected; preview read-only + apply idempotent + missing-path reported; CLI export/import preview round-trip.
