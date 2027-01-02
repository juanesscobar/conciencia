# Workspace Hub — Architecture (design)

Incremental integration target: Conciencia Intelligent Workspace (CIW) ↔ `ai.conciencia.software` control plane.

## Audit of existing `ai.conciencia.software` (observed)

- Site/app lives in the `conciencia-software` repo (branches `main` = landing site `conciencia.software`,
  `controlplane-web` = control plane site `ai.conciencia.software`; Next.js app dir, `components/`, `data/`, `db/`, `lib/`).
- Observed capabilities (from repo structure): marketing pages + control-plane web surface; `db/` + `lib/` suggest
  server-side routes; no evidence of a device identity/enrollment system or encrypted sync store → those are **[D]**.
- Anything not verified in code is marked [P]/[D] here rather than assumed.

## Entities (proposed, additive)

| Entity | Fields (canonical) | Notes |
|---|---|---|
| User | id, email, role, mfa | identity for Hub only; local CLI user is anonymous by default |
| Workspace | id, name, policy(local-only/connected/synchronized/managed), owner_id | maps 1:1 to local `workspace_roots` (linked by `hub_workspace_id`, optional) |
| Device | id, user_id, pubkey, name, os, last_seen, revoked_at | enrollment by device code → key pair |
| Manifest | id, workspace_id, version, digest(sha256), scope | portable, versioned; secrets excluded by construction |
| Snapshot | id, workspace_id, device_id, seq, digest, size | content-addressed manifest of index metadata (not raw files by default) |
| SyncCursor | workspace_id, device_id, last_seq | selective sync delta |
| ContextPackRef | id, pack_id, digest, workspace_id | packs already exist locally (`context_packs`) — Hub stores a pointer + digest |
| Subscription | workspace_id, device_id, topics[] | selective sync: projects, missions, costs, context — never raw files |

## Sync model (selective)

1. Local CIW indexes authorized roots (existing `workspace scan`).
2. `hub push` uploads only what the manifest allows: workspace profile, root labels (paths hashed/optional),
   mission metadata, outcomes/digests, context pack pointers, settings (non-sensitive).
3. **Never uploaded by default**: file contents, excerpts, secrets, `.env`, git credentials, absolute home paths.
4. Snapshots are immutable, content-addressed, per-workspace; devices reconcile by summary exchange.
5. Conflict rule: last-writer-wins per record, but snapshots are append-only (no destructive merge).

## Missions linked to workspaces

`Mission.workspace_id` (nullable, additive) — mission context packs may reference workspace refs. Mission execution
stays on the device or on governed runtime; Hub only observes status/evidence pointers.

## Multi-user isolation

Every Hub record carries `workspace_id` + `owner_id`; queries always filter by both. Revocation: device revoked →
tokens invalidated, sync cursors invalidated, snapshots remain (owned by workspace) but new devices must re-enroll.
