# GOVERNANCE_CORE_G2_IMPLEMENTATION_PLAN.md

Conciencia Governance Core — G2 implementation plan (PROPOSAL — awaits explicit human approval)
2026-12-26 · Predecessor: G1 commit `4516b91` · No G2 work implemented.

Follows **REUSE → INTEGRATE → EXTEND → BUILD**; preserves the existing Mission Control architecture.

## 1. Objective

Address the governance findings that remain open after G1, in a minimal sequence:

- Approval→execution binding (payload digest, target, expiry, revocation, single-use, revalidation).
- Budget enforcement on every dispatch path + cross-worker concurrency safety + reservation recovery.
- Crash recovery / worker fencing / transactional outbox.
- Evidence↔authorization linkage; tamper-evident audit.
- `Mission.approval_policy` enforcement.

## 2. Open findings carried from G0/G1

| Finding | G0→G1 state | Target |
|---|---|---|
| S5 changed action after approval (payload mutation accepted) | VIOLATION (unchanged) | G2 |
| S6 expiry/revocation absent | OUT_OF_SCOPE | G2 |
| S7 concurrent budget oversubscription (4 processes; RLock process-local) | VIOLATION | G2 |
| S8 budget bypass: `run_wf`, `run_agent`, CLI workflow/agent, assistant LLM path | VIOLATION | G2 |
| S9 worker crash: reservation `reserved` / run `running` stuck; no reaper | VIOLATION | G2 |
| S11 residual: `Evidence` has no approval/authorization link column | PASS with limitation | G2 |
| Audit immutability / tamper evidence | NOT IMPLEMENTED | G2 |
| `Mission.approval_policy` persisted but not enforced | NOT IMPLEMENTED | G2 |
| Transactional outbox / worker fencing (H8/H9) | NOT IMPLEMENTED | G2/G3 |

## 3. Work items (proposed)

### G2.1 — Approval binding + expiry/revocation/single-use (BUILD on existing gate) — biggest

- **Reuse**: existing `approval: true` gate, `step_results`, `approval_service`, `Signal/Evidence`.
- **Change**: at gate time store a canonical action snapshot (task + target identifiers + plan version),
  SHA-256 digest, expiry timestamp; approving records actor + digest; at resume re-check digest/target/
  expiry; rejecting/expiring/revoking fails closed; single-use consume flag; a revoked/permission
  change invalidates pending approvals. Optional `revoke` endpoint (`POST /workflows/runs/{id}/revoke`)
  and expiry sweep. Consider RFC 8785 canonicalization.
- **Acceptance**: S5 flips PASS (mutation after pause → rejected); S6 becomes testable/PASS;
  regression tests for digest mismatch, expired, revoked, replay.
- **Risk**: medium-high; must keep legacy workflows working (no snapshot for legacy → legacy path
  unchanged or opt-in flag). **Effort**: M–L.
- **Rollback**: feature flag per workflow; legacy path retained.

### G2.2 — Budget enforcement on all dispatch paths (INTEGRATE)

- **Reuse**: `budget_service.authorize/commit/release`, `BudgetReservation`.
- **Change**: enforce reservation in `routers/workflows.py:run_wf`, `routers/agents.py:run_agent`,
  CLI workflow/agent run (require a budget policy or default-deny per owner decision), and
  `ask_service`/assistant LLM path. Define policy: mission-less dispatch needs a global/project
  budget or explicit deny.
- **Acceptance**: S8 flips PASS; new tests show dispatch without budget denied.
- **Risk**: medium (policy choice + backwards compatibility). **Effort**: M.
- **Rollback**: flags per path; default allow preserved until approved.

### G2.3 — Cross-worker budget concurrency (INTEGRATE/EXTEND)

- **Reuse**: `budget_service._sum` + `BudgetReservation` unique idempotency key.
- **Change**: DB row lock on mission row (`SELECT ... FOR UPDATE` on `missions`) inside `authorize`
  before summing reservations; add optional `expires_at` on reservations (additive migration);
  reaper/startup task to release stale holds.
- **Acceptance**: S7 flips PASS (concurrent authorizations never exceed limit; reserved ≤ cost_limit);
  cross-process Postgres test passes (promoted from G0 S7).
- **Risk**: medium (contention; short lock only around sum+insert commit). **Effort**: M.
- **Rollback**: remove lock; expiry column nullable.

### G2.4 — Crash recovery, lease/fencing (EXTEND)

- **Reuse**: `MissionRun`, `BudgetReservation`.
- **Change**: add `worker_id` + `lease_expires_at` to `mission_runs` (additive migration);
  claim/lease on start; writes require valid lease; startup reaper marks stale `running` runs as
  `uncertain` (new status) and emits a resolution task/audit; release reservations for expired runs.
- **Acceptance**: S9 flips PASS (after simulated crash, reaper marks uncertain and releases/retries);
  restart test.
- **Risk**: medium-high (new state + background job). **Effort**: M–L.
- **Rollback**: flag to disable reaper; new columns nullable.

### G2.5 — Transactional outbox (EXTEND/BUILD)

- **Reuse**: workflow step dispatch loop; DB.
- **Change**: `outbox_events` table; write dispatch intent in same tx as state; dispatcher with
  idempotency key; crash between commit and dispatch recovered.
- **Acceptance**: crash-between-commit-and-dispatch test recovers without duplicate side effect.
- **Risk**: medium-high. **Effort**: M–L.

### G2.6 — Evidence↔authorization linkage + tamper-evident audit (EXTEND)

- **Reuse**: `Signal`, `Evidence`, `AuditEvent`, `audit()`.
- **Change**: additive column/FK `evidence.approval_event_id` (or correlation via correlation_id);
  make `audit_events` append-only at DB level (trigger/revoke UPDATE/DELETE) and add hash chain
  `prev_hash`/`hash`; verify chain function; retention policy.
- **Acceptance**: S11 remaining limitation closed (`has_approval_link_column=true`);
  audit tamper test detects modification; chain verification test passes.
- **Risk**: medium (DB migration; audit volume). **Effort**: M.
- **Rollback**: hash column nullable; trigger droppable.

### G2.7 — `Mission.approval_policy` enforcement (INTEGRATE)

- **Reuse**: `Mission.approval_policy` JSON; existing gate.
- **Change**: if policy requires approval, mission cannot execute side-effect steps without a gate;
  fail closed; update docs.
- **Acceptance**: policy-required mission without gate is rejected (new negative test).
- **Risk**: low (may block existing missions). **Effort**: S–M.
- **Rollback**: per-mission legacy default; flag.

## 4. Order and gates

1. Owner approves G2 scope + policy decisions (budget default for unbudgeted dispatch; lease window;
   revocation semantics; whether legacy workflows keep old behaviour).
2. G2.1 → G2.2 → G2.3 → G2.4 → G2.5 → G2.6 → G2.7, each with PostgreSQL tests + harness re-run.
3. Re-run complete G0/G1 harness after all: expected S5, S6, S7, S8, S9 → PASS; S11 limitation closed.
4. Deploy/publish/prod rollout remains unauthorized until separate explicit approval.

## 5. Non-negotiable constraints

- Synthetic data + disposable PostgreSQL; no paid LLM calls / production traffic / production writes.
- Additive migrations only, reversible, validated in staging first; no silent backfill.
- Do not claim G2 capabilities in public copy until implemented and verified.
- Preserve G0/G1 evidence; do not alter previous result files.
- G2 is **not** implemented by this plan — approval required.
