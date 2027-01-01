# EXECUTION_RECOVERY_STATE_MACHINE.md

Conciencia Governance Core — G4 · branch `governance/g4-reliable-execution`

## States

| State | Meaning | Terminal |
|---|---|---|
| `queued` | Durable intent committed (same tx as authorization consumption); not claimed | no |
| `claimed` | A worker holds a lease + fencing token; dispatch not started | no |
| `dispatching` | Worker marked dispatch start (external call may happen; no DB lock held) | no |
| `executed` | External call returned success (local truth for `executed`) | execution truth; can be `verified` only via reconciliation/verification |
| `failed_confirmed` | Confirmed failure with no external side effect (pre-dispatch failure or provider-confirmed failure) | yes |
| `uncertain` | Outcome unknown (provider timeout/ambiguous error or ambiguous dispatch exception) | no — requires reconciliation |
| `reconciling` | Crash/lease expiry while `dispatching`; outcome unknown, awaiting provider reconciliation/human intervention | no |
| `verified` | Execution verified by authorized reconciliation with evidence (state `verified`, `verification_state=verified`) | yes |

Execution states are separate from authorization states (G3: `proposed`,
`waiting_approval`, `approved`, `consumed`, `rejected`, `revoked`, `expired`).

## Transitions

```
queued ──claim──► claimed ──mark_dispatching──► dispatching ──outcome──► executed
   ▲                 │                              │                  ├──► failed_confirmed
   │                 │ lease expiry                 │ lease expiry     └──► uncertain
   └─────requeue─────┘ (crash before dispatch)      ▼
                                                 reconciling ──reconcile──► verified
                                                      │                     └──► failed_confirmed
                                                      └── authorized recovery retry
                                                          (native idempotency / read-only only)
                                                          → queued (same provider key)
```

Valid transitions enforced by `execution_service`:

| Operation | From | To | Preconditions |
|---|---|---|---|
| `claim_intent` / `claim_next_intent` | `queued` | `claimed` | row lock / SKIP LOCKED; increments `fencing_token` and `attempt_count`; `attempts` row created |
| `mark_dispatching` | `claimed` | `dispatching` | lease_owner + fencing_token match; lease not expired |
| `record_execution_outcome(state=executed)` | `dispatching` | `executed` | owner+token match; sets result/outcome, closes attempt |
| `record_execution_outcome(state=failed_confirmed)` | `claimed` or `dispatching` | `failed_confirmed` | owner+token match; confirmed no side effect |
| `record_execution_outcome(state=uncertain)` | `dispatching` | `uncertain` | owner+token match; ambiguous outcome |
| `recover_expired_intents` | `claimed` (lease expired) | `queued` | no dispatch started; attempt marked `abandoned` |
| `recover_expired_intents` | `dispatching` (lease expired) | `reconciling` | outcome unknown; never auto-redispatched; budget `uncertain` |
| `authorize_recovery_retry` | `uncertain` / `reconciling` | `queued` | approver authority; capability native_idempotency / safe_read_only_retry; SAME provider key |
| `reconcile_execution(verified)` | `uncertain` / `reconciling` | `verified` | approver authority; evidence persisted; budget settled |
| `reconcile_execution(failed_confirmed)` | `uncertain` / `reconciling` | `failed_confirmed` | approver authority; explicit `allow_uncertain` release |

Invalid transitions and stale-worker writes fail closed (`ExecutionStateError`,
`StaleFencingToken`, `ExecutionConflict`). A duplicate outcome from the same
worker/token is idempotent; any other attempt to overwrite a final state raises.

## Fencing

`fencing_token` is monotonic per intent (incremented on every claim). Every
worker write is conditional on `(lease_owner, fencing_token, state, lease not
expired)`. A worker whose lease expired and whose intent was requeued/reclaimed
holds an older token and cannot mark dispatching, heartbeat, or record outcomes.

Local fencing does NOT prevent external side effects at the provider. It only
prevents stale local workers from overwriting newer authoritative state.

## Recovery matrix (8 crash/failure cases)

| # | Failure | Detection | Recovery | Budget |
|---|---|---|---|---|
| 1 | Crash before durable intent commit | exception / connection loss before commit | transaction rolls back; authorization stays `approved`, no intent; can be re-attempted normally | reservation unchanged (still `reserved`, no intent) |
| 2 | Crash after commit, before worker claim | intent `queued` | any worker claims via `claim_next_intent` (SKIP LOCKED) and dispatches | reservation held; settles on executed |
| 3 | Crash after claim, before dispatch | `claimed` + lease expired | `recover_expired_intents` → `queued` (safe; no external call started); next claim gets new fencing token | reservation held; settles on executed |
| 4 | Crash during provider dispatch | `dispatching` + lease expired | → `reconciling`; NOT auto-retried; authorized recovery retry only if capability permits (same key) | `uncertain` retained |
| 5 | Crash after provider execution, before local persistence | `dispatching` + lease expired | → `reconciling`; reconciliation `verified` (settle) or `failed_confirmed` (release) | `uncertain` → settled or released |
| 6 | Provider timeout, unknown outcome | dispatch result/exception classified ambiguous | `uncertain`; no automatic retry for non-idempotent/unknown | `uncertain` retained |
| 7 | Worker lease expiration | `recover_expired_intents` | as #3/#4 depending on state | as above |
| 8 | Stale worker returns after lease loss | fencing token mismatch / lease owner mismatch | rejected (`StaleFencingToken`); authoritative state untouched | unchanged |

## Budget linkage

- `executed` / `verified` → `budget_service.settle(actual)` exactly once.
- `failed_confirmed` → `budget_service.release` (never for uncertain).
- `uncertain` / `reconciling` → `budget_service.mark_uncertain`; retained.
- Reaper releases only idle `reserved` reservations past TTL that are not linked
  to any execution intent or pending authorization; never releases `uncertain`.
- `resync_budget_for_intent` re-applies the transition idempotently if a crash
  happened between state commit and budget settlement.
