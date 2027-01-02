# Workspace Hub Integration Report (Update 3.6, Phase E — design + local slice status)

## Audit (observed, unchanged)

- `ai.conciencia.software` lives in repo `conciencia-software` (branch `controlplane-web`, Next.js app, `db/`, `lib/`);
  authentication components exist there → reuse them for Hub login instead of a second auth stack.
- No device enrollment/sync implementation observed yet → provided by design (`CONNECT_ENROLLMENT_REPORT.md`).

## Vertical slice (target flow) — status

| Step | Status | Local counterpart available today |
|---|---|---|
| 1. Login in Control Plane | [D] needs Hub work | — (owner approval) |
| 2. Authorize device by temporary code | [D] | `connect devices` (local identity), enrollment design |
| 3. Select workspace + sync topics | [D] | `sync preview` (sections/allowlist) |
| 4. Explicit preview | ✅ local | `sync preview --json`, `workspace export --out` |
| 5. Sync metadata / authorized Context Packs | [D] remote; ✅ portable via manifest v2 | `workspace export` → `import` (remap/preview) |
| 6. View in dashboard | [D] | `conciencia home` (daily brief), `workspace summary` |
| 7. Second device | [D] | manifest import in fresh `CONCIENCIA_HOME` (validated) |
| 8. Recover selected workspace | ✅ local | `import --apply` + `workspace scan` (+ `restore apply` for DB) |
| 9. Revoke first device | ✅ local | `connect logout` (local); remote revocation [D] |

## Principles

Reuse existing auth; multiuser isolation by `owner_id` + `workspace_id`; minimal scopes; audit; replay protection;
client-side encryption per workspace before storing private info remotely. No production deploy in this update.
