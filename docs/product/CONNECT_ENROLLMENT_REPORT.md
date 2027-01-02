# Connect Enrollment Report (Update 3.6, Phase E — local pieces implemented, remote design)

## Implemented locally (no network)

- `local_devices` (LocalDevice): random 32-byte device key (only sha256 stored), fingerprint (32 hex), created /
  revoked timestamps; `conciencia connect devices|status|logout`.
- Workspace policy per root: `local-only` (default) | `connected` | `synchronized` (local state only);
  `conciencia workspace policy <ref> <state>`.
- Workspace uid (portable) exported and preserved on import.
- `conciencia sync preview` — shows exactly what would be uploaded (manifest sections) and lists
  `never_uploaded_by_default`; `uploaded: false`, `remote: not_configured`.
- `conciencia connect login` → explicitly **not available** in this build.

## Remote enrollment design (NOT implemented — needs Hub approval)

1. User signs in to the Control Plane (`ai.conciencia.software`, reusing its existing auth components).
2. User starts enrollment: dashboard shows a short-lived code; CLI `conciencia connect login` (future) prints/enters it.
3. Device generates keypair locally; public key + code registered; private key never leaves the device.
4. User selects workspace + sync topics (explicit preview = `sync preview` output).
5. Metadata/context packs uploaded — only allowlisted sections, encrypted client-side (WSK wrapped per device).
6. Second device enrolls via new code → receives wrapped WSK → recovers selected workspace.
7. Revoke first device → server invalidates tokens; remaining devices rotate WSK (re-wrap) → revoked device cannot
   decrypt future snapshots. Audit log records enroll/revoke/rotate.

Security controls: per-user/-device/-workspace scopes, per-call permission revalidation, replay protection (sequence
numbers + nonce), rate limiting, audit trail, explicit consent per workspace. None of the remote parts are built or
deployed here.
