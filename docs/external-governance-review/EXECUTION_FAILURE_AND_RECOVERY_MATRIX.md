# EXECUTION_FAILURE_AND_RECOVERY_MATRIX.md

Conciencia Governance Core — G4 · branch `governance/g4-reliable-execution`
Reference tests: `backend/tests/test_governance_g4_pg.py` (19 tests),
`scripts/governance_harness/run_g4_harness.py` (20 scenarios),
original harness S9 (before/after).

## Failure → recovery matrix

| # | Failure / crash point | State after crash | Detection | Recovery action | Final state | Budget |
|---|---|---|---|---|---|---|
| 1 | Before durable intent commit | authorization still `approved`, no intent | rollback / missing intent | retry proposal/consume normally; atomic tx guarantees no consumed-without-intent | `queued` → normal flow | reservation untouched (still `reserved`, no intent) |
| 2 | After intent commit, before worker claim | intent `queued` | queued scan / `claim_next_intent` | any worker claims (SKIP LOCKED single winner) and dispatches | `executed` | settle actual once |
| 3 | After claim, before dispatch | `claimed`, lease expires | `recover_expired_intents` | requeue → `queued` (no external call started); next claim new fencing token | `executed` (attempt 2) | settle actual once |
| 4 | During provider dispatch (worker crash) | `dispatching`, lease expires | `recover_expired_intents` | → `reconciling` (NEVER auto-redispatched); authorized retry only for idempotent/read-only capability with same key | `verified` via reconciliation, or retry → `executed` | `uncertain` retained |
| 5 | After provider side effect, before local persistence | `dispatching`, lease expires | recover + external ledger check | → `reconciling`; reconcile `verified` (evidence) or `failed_confirmed` | `verified` / `failed_confirmed` | settle actual / explicit release |
| 6 | Provider timeout / unknown outcome | `uncertain` | ambiguous error classification | non-idempotent: no retry; reconciliation | `uncertain` → `verified`/`failed_confirmed` | `uncertain` retained |
| 7 | Worker lease expiration (claimed) | `claimed`, lease expired | `recover_expired_intents` | requeue | `queued` → claimed | held |
| 8 | Stale worker returns after lease loss | token mismatch | conditional updates | rejected `StaleFencingToken` (mark_dispatching/heartbeat/outcome); authoritative state unchanged | unchanged | unchanged |
| 9 | Authorization storage unavailable | error before dispatch | exception | fail closed (`authorization_unavailable` / `execution_intent_unavailable`), no dispatch | run failed / unchanged | untouched |
| 10 | Audit write failure | transaction aborts | exception | rollback; state not changed; no audit row | unchanged (`dispatching`) | unchanged |
| 11 | Duplicate settlement attempts | `settled` | idempotent settle | no double accounting; single settled audit | `settled` | one settlement |
| 12 | Uncertain reservation past any age | `uncertain` | reaper | NOT released (only idle `reserved` with no intent/gate link, past TTL) | `uncertain` | retained |
| 13 | Duplicate worker claims | one `claimed`, others conflict | row lock / SKIP LOCKED | `ExecutionConflict` | single owner | — |
| 14 | Concurrent recovery attempts | one transition | row lock / SKIP LOCKED | exactly one transitions; single audit event | `queued` or `reconciling` | unchanged |
| 15 | Reconciliation by unauthorized actor | `uncertain`/`reconciling` | RBAC check | `AuthorizationAuthorityError` + audit `execution_authority_failed` | unchanged | unchanged |

## Test coverage mapping

| Matrix row | Test / harness scenario |
|---|---|
| 1 | `test_03`, G4-3 |
| 2 | `test_04`, G4-4 |
| 3, 7 | `test_02`, `test_07`, G4-2, G4-7 |
| 4, 5 | `test_02`, `test_05`, `test_12`, G4-5, G4-12 |
| 6, 9 | `test_09`, G4-9 |
| 8 | `test_07`, G4-7 |
| 10 | `test_14`, `test_17` route; G4-14 |
| 11 | `test_10`, G4-10 |
| 12 | `test_11`, G4-11 |
| 13 | `test_06`, G4-6 |
| 14 | `test_13`, G4-13 |
| 15 | `test_12` (unauthorized reconcile), G4-12 |
| Audit rollback | `test_15`, G4-15 |
| Linkage | `test_16`, G4-16 |

## What is NOT recovered automatically

- Unknown outcome for non-idempotent/unknown providers: stays `uncertain` until
  provider reconciliation or authorized human intervention.
- Externally executed actions inside runtimes beyond the Conciencia dispatch
  boundary.
- Open synchronous non-gated `run_mission` crashed before any intent (no durable
  intent exists): mission remains `running`; idle reservation may be released by
  the TTL reaper; mission auto-resume is not implemented.
