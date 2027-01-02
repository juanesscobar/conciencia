# Workspace Hub — Implementable Backlog H0–H5 + first vertical slice

Design refs: WORKSPACE_HUB_ARCHITECTURE.md · WORKSPACE_SYNC_SECURITY_MODEL.md · CONCIENCIA_UNIFIED_PRODUCT_ARCHITECTURE_2027.md.
No cloud infrastructure or real sync is implemented until the owner approves.

## Epics

| ID | Epic | Scope | Exit criteria | Est. |
|---|---|---|---|---|
| **H0** | Local portable manifest (export/import) | `conciencia workspace export --out manifest.json` / `import <file> --preview` (dry-run + confirm); schema v1 (workspaces, roots labels, non-sensitive settings, agents, workflows/harnesses refs, context pointers); **secrets excluded by construction** | round-trip test; no secret keys in manifest; tests | 3–5 d |
| **H1** | Device identity & enrollment (local-first design) | device key pair (Ed25519) generated locally; local `devices` table; short-lived device code; enrollment confirm flow (design + CLI stub only) | unit tests for key gen/serialization; enrollment spec; no network | 4–6 d |
| **H2** | **First vertical slice** (see below) | device authorized → workspace registered → inventory selected → dashboard | local dashboard JSON/HTML from `workspace_summary` + `recent_artifacts`; tests | 5–8 d |
| **H3** | Encrypted snapshot store (local object store, no remote) | snapshot = manifest of index metadata + digests; per-workspace key (AES-256-GCM), device-wrapped keys | encrypt/decrypt round-trip tests; tamper detection | 4–6 d |
| **H4** | Selective sync protocol (test harness, 2 simulated devices) | sync cursor, topics allowlist (profile, missions, costs pointers, context pointers), conflict rules; run against local fake transport | two-device simulation tests; never syncs file contents | 6–8 d |
| **H5** | Managed/remote deployment | server, OIDC, rate limits, audit, managed policy | requires owner approval; out of scope for the beta | — |

## First vertical slice (H2) — definition

**Flow**: `Device authorized → Workspace registered → Inventory selected → Dashboard`.

| Step | Command (proposed) | Data source | Acceptance |
|---|---|---|---|
| Device authorized | `conciencia hub device authorize` (or `device add`) | local devices table (H1) | device id + fingerprint printed; stored locally |
| Workspace registered | `conciencia hub workspace register <root>` | `workspace_roots` (existing) | workspace linked to device, policy=`local-only` |
| Inventory selected | `conciencia hub inventory select <ref> --include ...` | `workspace_artifacts` (existing) + selection record | selection persisted; excluded counted |
| Dashboard | `conciencia hub dashboard [--json|--html out.html]` | `workspace_summary` + `recent_artifacts` + inventory | one command shows: workspaces/devices, index counts, recent files, pending missions, attention items; `observed/inferred/unavailable` preserved |

**Contracts (v1, local):** `Device {id, name, fingerprint, created_at, revoked_at}`; `HubWorkspace {id, root_id, device_id, policy, created_at}`; `InventorySelection {workspace_id, include, exclude, updated_at}`.
**Tests:** unit (models/contracts), CLI contract tests, dashboard snapshot, revocation hides workspace.
**Estimate:** 5–8 dev-days; **no cloud**, SQLite only; additive tables.
**Explicitly not in slice:** network sync, accounts, billing, remote dashboard.
