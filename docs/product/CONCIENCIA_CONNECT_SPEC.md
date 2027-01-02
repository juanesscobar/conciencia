# Conciencia Connect — Spec (update 3.4, H0–H1)

Local-first bridge between Intelligent Workspace and the future AI Control Plane. **No accounts, no endpoints, no
cloud sync in this build.**

## Workspace states (policy)

| State | Meaning | Status |
|---|---|---|
| `local-only` (default) | everything stays in `$CONCIENCIA_HOME`; no network | ✅ implemented (`WorkspaceRoot.policy`, `workspace policy <ref> <state>`) |
| `connected` | user explicitly connects a workspace to a Hub account later | [D] reserved value accepted locally; no remote behaviour yet |
| `synchronized` | selective metadata sync via Hub (manifests/digests only) | [D] reserved value; not implemented |

## Identifiers

- **Device identity (local)** — `LocalDevice`: id, name, fingerprint (sha256 of device key, 32 hex), secret covered by
  `secret_hash`, created/revoked timestamps. Key never leaves the machine and is never exported.
- **Portable workspace identifier** — `WorkspaceRoot.uid` (32-hex), exported in the manifest, preserved on import.
- **Manifest** — `conciencia.workspace.manifest` v1 with `checksum` (sha256 canonical payload), `secrets_excluded: true`.

## CLI surface — implemented vs proposals

| Command | Status | Behaviour |
|---|---|---|
| `conciencia workspace export [--out FILE]` | ✅ implemented | manifest v1 (secrets excluded by construction) |
| `conciencia workspace import FILE [--apply]` | ✅ implemented | preview by default; checksum/schema validation; `--apply` additive/idempotent; never overwrites settings |
| `conciencia connect status [--json]` | ✅ implemented | local device, workspaces + policies, `remote.status = not_available` |
| `conciencia connect devices [--name X] [--json]` | ✅ implemented | ensures/lists the local device identity |
| `conciencia connect logout [--json]` | ✅ implemented | revokes the local device (local disconnect; no remote touched) |
| `conciencia sync preview [--json]` | ✅ implemented | shows what a future sync would upload (manifest sections) + `never_uploaded_by_default`; `uploaded: false` |
| `conciencia connect login` | 🚫 not available | prints explicit "not available in this build" (design only) |
| `conciencia sync` (real) / `connect` remote | 🚫 not implemented | requires Hub approval + contracts |

## Manifest v1 (delta in 3.4)

Workspace entries now include `uid` and `policy`. Export remains: workspaces, projects, non-secret settings,
context packs (sanitized), agents, workflows. Import: additive for projects/settings/context packs/roots with existing
path; preserves `uid`; policy always set `local-only` locally; agents/workflows skipped.
