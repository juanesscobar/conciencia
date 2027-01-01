# Connect — Security Model (update 3.4, local slice)

## Implemented today (local-only)

- **Device key**: generated locally with `secrets.token_bytes(32)`; only `secret_hash = sha256(key)` is stored in the
  local SQLite DB; fingerprint = `sha256("conciencia-device:" + key)[:32]`. The key is never exported in the manifest,
  never logged, never sent anywhere (no network code path exists in Connect/sync commands).
- **Workspace policy**: `local-only` by default; `connected`/`synchronized` are reserved values that only record user
  intent locally (no behaviour attached yet).
- **Manifest export**: excludes any key matching `password|secret|token|api_key|apikey|private_key|credential|authorization|bearer`
  recursively (settings, context pack content, workflow definitions); `secrets_excluded: true`; sha256 checksum over the
  canonical payload; import rejects tampered manifests.
- **Sync preview**: read-only computation; `uploaded: false`; lists `never_uploaded_by_default`
  (file contents, index excerpts, secrets, .env, git credentials).
- **Revocation**: `connect logout` revokes the local device (sets `revoked_at`); no remote state to revoke yet.

## Not implemented yet (requires Hub approval)

- Accounts/OIDC, HTTPS endpoint, device enrollment codes, per-workspace key wrapping (Curve25519/NaCl box),
  envelope encryption (AES-256-GCM), snapshot digests/monotonic sequence, audit log, rate limits, token revocation.
  These are specified in `docs/workspace/WORKSPACE_SYNC_SECURITY_MODEL.md` (design).

## Residual risks (honest)

1. No asymmetric crypto locally yet — a device "key" is a random secret, not a signing keypair (Ed25519 arrives with Hub).
2. Local SQLite store (devices, manifest metadata) is unencrypted — rely on OS disk encryption.
3. Pattern-based secret filtering can miss unusual formats (same limitation as workspace excerpts).
4. `connect`/`schedule` commands perform no network calls by construction; `connect login` exits 1 with an explicit message.
5. G1–G4 untouched; scheduler slice performs only deterministic local operations (no provider calls, no budget spend).
