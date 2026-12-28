# ACTION_BINDING_THREAT_MODEL.md

Conciencia Governance Core — G3 · branch `governance/g3-action-authorization`

Scope: threats against the approval → execution binding inside the Conciencia
enforcement boundary (mission/workflow engine dispatch). Not claimed: actions
performed independently inside external agents/runtimes, or by direct
non-gated API paths listed in `AUTHORIZATION_ENFORCEMENT_PATH_MATRIX.md`.

## Assets

- The approved action (canonical descriptor: target, tool identity, parameters).
- Approval decisions and approver authority.
- Budget reservations / spending ceilings.
- Audit and evidence references.

## Threats and mitigations

| # | Threat | Mitigation (G3) | Evidence |
|---|---|---|---|
| T1 | **Parameter mutation after approval** (S5): workflow definition edited between gate pause and execution | Action descriptor digest (RFC 8785 + SHA-256) captured at gate creation; recomputed at approve and again at dispatch from the actual step; mismatch fails closed + `authorization_digest_mismatch` audit | `test_02_s5...`, `test_04b_payload...`; harness G3-2 / S5 PASS |
| T2 | **Target substitution**: dispatch redirected to another workflow/step/resource | `target_resource` is bound in the descriptor and verified at consume | `test_03_target...`, harness G3-7 |
| T3 | **Tool identity swap**: different runtime/tool executes the approved action | `tool_identity` bound (runtime/agent id/WebMCP URL/parallel block) and verified at consume | `test_04_tool...`, harness G3-7 |
| T4 | **Unauthorized approval**: non-approver or anonymous actor approves | G1 `APPROVER_ROLES` (admin/owner/ceo) enforced in `approve_authorization`; optional `policy_snapshot.approvers` allow-list; `authorization_authority_failed` audit | `test_05_actor...`, harness G3-8 |
| T5 | **Unauthorized consumption**: actor other than requester/approver consumes | consume checks requesting actor id OR approver role | `test_05_actor...` |
| T6 | **Replay / double execution** | Single-use atomic consumption (`consumed` terminal, row lock, single winner); replay raises `AuthorizationConsumed`; dispatch attempt for a consumed authz rejected | `test_08`, `test_09`, harness G3-5/G3-6 |
| T7 | **Expired approval reuse** | `expires_at` enforced at approve/consume; materialized `expired` + audit | `test_06`, harness G3-3 |
| T8 | **Revocation bypass** after revocation | Revocation terminal before consumption; consume checks state | `test_07`, `test_07b`, harness G3-4 |
| T9 | **Race revoke vs consume** | Row lock; deterministic single winner; tests assert consistent final state | `test_10` |
| T10 | **Mutation between validation and dispatch** | Engine dispatches a deep-copied snapshot from `consume_authorization`, not the live workflow definition | `test_13_mutation_after_validation...` |
| T11 | **Budget bypass on resume** (P10): paused non-mission workflow resumed without reservation | Run-start reservation kept held while paused; on approval reuse active reservation or create `workflow_resume` reservation (remaining `max_cost` estimate); settle on completion / release on rejection; ambiguous → uncertain | `test_15`, `test_15b`, `test_15c`, harness G3-9 |
| T12 | **Missing/invalid budget binding** at consume | Consume verifies reservation exists and is `reserved`/`uncertain`, or a spending ceiling is set; otherwise fail closed | `test_14_missing_or_invalid_budget...` |
| T13 | **Approval idempotency misuse**: key reused with different actor/operation/payload | `approval_request_hash` binds key to actor+operation+payload digest; conflicts rejected | `authorization_service._approval_hash`; PG tests |
| T14 | **Authorization storage unavailable** | Any load/lock/DB error in the dispatch path returns `authorization_unavailable` and fails the run before dispatch | `test_17_authorization_storage_unavailable...` |
| T15 | **Audit inconsistency** (state changed, audit lost or vice versa) | AuditEvent written in the same transaction as authorization state change (`commit=False` then single commit); rollback removes both | `test_18_transaction_rollback...` |
| T16 | **Untraceable execution** | Step results + authorization row + audit events carry `authorization_id`, digest, `evidence_ref`, `provider_idempotency_key` | `test_19_...linkage` |
| T17 | **Approval policy ignored** | `Mission.approval_policy` validated fail-closed (invalid → reject); `require_approval`/`approvers` require a declared approval gate, else the mission run is rejected | `test` G3-10 harness; `test_missions`/G1 suite regression |
| T18 | **Tampering with stored canonical payload** | Canonical payload re-derived from `action_payload` at proposal; digest stored; consume recomputes digest from the actual dispatch payload and compares to the stored digest | `test_04b`, `test_20` |

## Accepted residual risks / explicit non-claims (G3)

| Risk | Status |
|---|---|
| CLI `--actor` is a username assertion, not cryptographic authentication | Trust boundary: trusted local operator interface; role is verified against the DB user. Documented, not claimed as end-user auth. API uses JWT subject. |
| Direct `POST /api/v1/webmcp/run` runs web actions without a gate authorization | Out of G3 binding scope; documented in path matrix (no approval gate exists on that path). G4 candidate. |
| Direct `POST /api/v1/agents/{id}/run` | Budget-constrained (G2); no approval-gate authorization record. Documented. |
| Assistant/ask LLM path | Excluded from budget/authorization claim (documented G2/G3). |
| Capability-matched agent resolution at dispatch time | The declared step parameters are bound; the agent chosen from the registry is not digest-bound. |
| Lease/fencing enforcement, crash recovery, outbox, tamper-evident audit chain | G4 scope; only columns/interfaces prepared (`lease_owner`, `fencing_token`, `provider_idempotency_key`, `execution_state`). |
| Actions inside external agent runtimes | Not claimed: Conciencia controls its own dispatch boundary only. |

## Positive / negative controls

Positive: valid approved action dispatches exactly once and completes
(`test_01`, harness G3-1). Negative: altered payload/target/tool rejected
(`test_02`–`04`, `test_20`), unknown authz rejected, storage failure fails
closed (`test_17`).
