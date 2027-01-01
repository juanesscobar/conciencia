# Workspace Sync — Security Model (design)

## Principles

1. **Zero files by default.** The sync manifest has an explicit allowlist (profile, labels, mission metadata,
   digests, settings flags). File contents/ excerpts are never part of the default schema.
2. **Client-side keys per workspace.** Envelope encryption: per-workspace symmetric key (WSK) generated locally
   (AES-256-GCM); keys wrapped per device (Curve25519/NaCl box to device pubkey). Server stores only ciphertext +
   digests. (Sync backend never sees plaintext payloads.)
3. **Device enrollment.** Short-lived device code (shown locally) → confirmed by the user in the Hub UI → device
   key pair generated locally, public key registered, private key never leaves the device.
4. **Revocation.** Revoke device → server rejects its tokens immediately; remaining devices rotate the WSK (re-wrap)
   so the revoked device cannot decrypt future snapshots. Revoked device tokens are audit-logged.
5. **Audit.** Append-only audit log for: enrollment, key rotation, snapshot push/pull, policy change, revocation.
6. **Metadata minimization.** Paths are optional (default: root labels + hashed paths); no emails/content in logs.
7. **Transport.** HTTPS only (TLS), OAuth 2.1/OIDC for user sessions; device tokens are separate, short-lived.
8. **Policies.** `local-only` → sync client disabled; `synchronized` → explicit per-workspace consent →
   selective topics (projects / missions / costs / context) checked before every push.

## Threat model (summary)

| Threat | Mitigation |
|---|---|
| Stolen device token | short TTL + refresh rotation + revocation + key re-wrap |
| Malicious server operator | client-side encryption; server sees ciphertext + opaque ids |
| Cross-workspace leak | workspace_id/owner_id filtering + per-workspace WSK (ciphertext isolation) |
| Replay/rollback of snapshots | digests + monotonic seq per workspace; client verifies seq on pull |
| Prompt-injection via synced data | MCP/shell still treat content as data; read-only allowlists unchanged |
| Secrets accidentally in manifests | manifest schema allowlist + local redaction + audit of pushed payload keys |

## What is NOT claimed

No server implementation, no sync endpoint and no cryptography code exists yet — this is a design to be validated
in a dedicated phase (the prompt forbids public endpoints now). Local-only remains the default and works without any
Hub component.
