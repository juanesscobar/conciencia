# PROVIDER_IDEMPOTENCY_CAPABILITY_MATRIX.md

Conciencia Governance Core — G4 · branch `governance/g4-reliable-execution`
Implementation: `backend/app/services/provider_capabilities.py`

## Capability classes

| Capability | Meaning | Recovery behavior |
|---|---|---|
| `native_idempotency` | Provider accepts `provider_idempotency_key` and dedupes repeated calls for the same key | Authorized recovery retry allowed (`authorize_recovery_retry`) preserving the SAME key; provider dedupes |
| `remote_status_lookup` | Provider exposes execution status by id/key | Reserved class; no status-lookup client implemented in G4 |
| `safe_read_only_retry` | Repeating the call has no external side effects | Automatic/authorized retry allowed (`authorize_recovery_retry`) |
| `non_idempotent` | Repeating may duplicate external side effects | Unknown outcome stays `uncertain`/`reconciling`; no automatic retry; `authorize_recovery_retry` refuses; requires reconciliation |
| `unknown` | Recovery semantics not known / not supported | Treated conservatively: no automatic retry; reconciliation required |

`allows_automatic_retry(capability)` is true only for `safe_read_only_retry`.
`permits_idempotent_redispatch(capability)` is true for `native_idempotency` and
`safe_read_only_retry` (only through explicit `authorize_recovery_retry`).

The deterministic `provider_idempotency_key` comes from G3
(`authz-<sha256(authorization_id:payload_digest)[:40]>`) and is stored on the
`ExecutionIntent`; recovery attempts preserve it unchanged. A new key is never
generated for a retry.

## Adapter / tool capability table (G4)

| Tool identity / runtime | Capability | Basis |
|---|---|---|
| `runtime:generic` (generic LLM harness) | `non_idempotent` | provider-side spend; adapter accepts no idempotency key |
| `runtime:openclaw` (CLI subprocess) | `unknown` | external CLI; no status lookup/idempotency contract |
| `runtime:codex` / `runtime:claude_code` / `runtime:opencode` | `unknown` | external CLI runtimes; no contract |
| `webmcp:<url>` (web actions click/input/submit) | `non_idempotent` | mutates external app/UI state |
| `parallel_block` | `non_idempotent` | fan-out children may have side effects |
| `mock:mock_idempotent` (isolated verification only) | `native_idempotency` | test provider dedupes by key via provider-side ledger |
| `mock:mock_non_idempotent` (isolated verification only) | `non_idempotent` | test provider without dedupe |
| `mock:mock_unknown` | `unknown` | test provider |
| `mock:mock_read_only` | `safe_read_only_retry` | test provider |
| anything else | `unknown` (fail-safe default) | no capability entry |

`agent:<id>:runtime:<runtime>` and `runtime:<runtime>` resolve to the runtime
entry; `webmcp:` and `parallel_block` have explicit entries.

## Rules (P3)

1. For providers with native idempotency, the same `provider_idempotency_key` is
   preserved across authorized recovery attempts (test G4-8 / `test_08`: 2
   provider calls, 1 side effect in the external ledger).
2. For non-idempotent or ambiguous providers, an operation with unknown outcome
   is never repeated automatically; uncertain state and budget commitment are
   retained (test G4-9 / `test_09`).
3. A new idempotency key never silently converts a retry into a new external
   operation (key fixed at intent creation).
4. Local fencing/leases do not guarantee provider-side dedupe; only the provider
   contract does. Real adapters other than the mock providers are NOT verified
   to support idempotency: they are conservatively classified
   `non_idempotent`/`unknown`.
