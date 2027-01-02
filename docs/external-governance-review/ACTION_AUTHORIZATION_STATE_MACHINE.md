# ACTION_AUTHORIZATION_STATE_MACHINE.md

Conciencia Governance Core — G3 · branch `governance/g3-action-authorization`

## States

| State | Meaning | Terminal |
|---|---|---|
| `proposed` | Record created, not yet waiting for a decision (API/unit use) | no |
| `waiting_approval` | Created by an approval gate; waiting for an authorized decision | no |
| `approved` | Decision granted by an authorized approver; not yet executed | no |
| `consumed` | Atomically bound to a dispatch attempt (single use) | yes |
| `rejected` | Approver rejected the gate | yes |
| `revoked` | Explicitly revoked before consumption | yes |
| `expired` | `expires_at` reached before consumption | yes |

Execution state (independent of authorization state):
`not_attempted` → `dispatched` → `outcome_known` | `outcome_unknown`.

> `APPROVED` does not mean `EXECUTED`.
> `CONSUMED` does not mean `VERIFIED` (success is only `outcome_known` + step status).

## Transitions (enforced by `authorization_service._TRANSITIONS`)

```
proposed ──────────► waiting_approval
   │                     │
   ├──────────────┬──────┴───────┬───────────┐
   ▼              ▼              ▼           ▼
approved      rejected        revoked     expired
   │
   ├──────────► consumed
   ├──────────► revoked
   └──────────► expired
```

Allowed edges:

| From | To | Operation |
|---|---|---|
| proposed | waiting_approval, approved, rejected, revoked, expired | propose / approve / reject / revoke / expire |
| waiting_approval | approved, rejected, revoked, expired | approve / reject / revoke / expire |
| approved | consumed, revoked, expired | consume / revoke / expire |
| consumed, rejected, revoked, expired | — (terminal) | any transition is rejected |

Any other transition raises `AuthorizationStateError` (fail closed).

## Atomicity and concurrency

- PostgreSQL: row lock `SELECT … FOR UPDATE` held only for the short state
  transaction; released (commit) before any external provider call.
- SQLite/dev: process `RLock` fallback (documented as non-production).
- **Single winner**: concurrent `consume_authorization` calls → exactly one
  consumes; others get `AuthorizationConsumed`; one `authorization_consumed`
  audit row.
- **Consume vs revoke race**: exactly one wins deterministically. If consumption
  commits first, revocation raises `AuthorizationStateError` (already
  consumed); if revocation commits first, consumption raises
  `AuthorizationRevoked`.
- **Replay**: consuming a consumed authorization is always rejected
  (`AuthorizationConsumed`). Retrying a dispatch for a consumed authorization
  that already recorded an attempt raises `AuthorizationConsumed`
  (`record_dispatch_attempt`).

## Expiration

- `expires_at` set at proposal (`approval.authorization_ttl_seconds`, default 3600 s).
- Checked and materialized on approve, reject, consume, revoke.
- An overdue non-terminal authorization transitions to `expired` with
  `authorization_expired` audit and the operation fails closed.

## Revocation boundary (exact point)

Revocation prevents execution **only before consumption commits**. The point of
no return is the commit of `consume_authorization` (followed by
`record_dispatch_attempt` and the external dispatch). After that commit:

- `revoke_authorization` raises `AuthorizationStateError`;
- the action may already be in flight; G3 does not claim to cancel an
  already-dispatched external effect;
- an unknown outcome stays `outcome_unknown` and its budget reservation stays
  `uncertain` (no automatic retry/release).

## Idempotency

- Approval: `approval_idempotency_key` + `approval_request_hash =
  sha256("approval"| auth_id | actor_id | role | decision | payload_digest)`.
  Same key + actor + decision + payload on an already-approved record returns
  the record without new audit rows; any other reuse fails closed.
- Rejection: same key binding with decision `reject`.
- Proposal: a repeated proposal for the same `(workflow_run_id, step_index)`
  with the same digest reuses the pending record; with a different digest it
  raises `AuthorizationMismatch`.

## Execution-state records

| Event | Effect |
|---|---|
| `authorization_execution_attempted` | consume → `dispatched`; `dispatch_attempted_at`, `lease_owner`, `fencing_token` (prepared) |
| `authorization_execution_outcome` (`known`) | `outcome_known`; `dispatch_outcome` stored |
| `authorization_execution_outcome` (`unknown`) | `outcome_unknown`; budget reservation marked `uncertain` |
