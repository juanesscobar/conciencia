# GOVERNANCE_CORE_G3_IMPLEMENTATION_PLAN.md

Conciencia Governance Core — G3 implementation plan (PROPOSAL — awaits explicit approval)
2026-12-26 · Predecessor: G2 commit `58c2495` · No G3 work implemented.

Follows **REUSE → INTEGRATE → EXTEND → BUILD**; preserves existing Mission Control architecture.

## 1. Objective

Close the approval-to-execution binding and approval lifecycle gaps that remain after G1/G2:

- S5 — approval bound to the canonical action (payload digest + target).
- S6 — expiry, revocation, single-use consumption.
- Execution-time revalidation.
- `Mission.approval_policy` enforcement.
- Evidence ↔ approval/authorization referential linkage.

## 2. Open findings carried from G0/G1/G2 (S5/S6 = G3 scope)

| Finding | Status after G2 | Target |
|---|---|---|
| S5 changed action parameters after approval accepted (mutation after pause executes) | VIOLATION (unchanged) | G3 |
| S6 expiry / revocation / single-use absent | OUT_OF_SCOPE (capability absent) | G3 |
| C10 execution-time revalidation | NOT IMPLEMENTED | G3 |
| C11 `Mission.approval_policy` persisted but not enforced | NOT IMPLEMENTED | G3 |
| C25 evidence→approval FK / linkage | PARTIAL (S11 `has_approval_link_column=false`) | G3 |
| P10 non-mission workflow paused at gate: continuation not re-reserved | documented gap | G3 (budget continuation on approval) |
| A9 assistant/ask LLM path unbudgeted | excluded from G2 claim | G3 decision/coverage |

G4 remains: crash recovery, worker lease/fencing, transactional outbox, reservation expiry reaper,
multi-tenant isolation, tamper-evident audit chain. Not claimed by G3.

## 3. Work items (proposed, REUSE → INTEGRATE → EXTEND → BUILD)

### G3.1 — Approval action snapshot + digest binding (REUSE/INTEGRATE) — closes S5

- **Reuse**: existing `approval: true` gate, `step_results` JSON (per-step), `workflow_engine`
  `_run_step` input (`step` definition), `approval_service.approve_gate`.
- **Change**: at gate pause, compute a canonical action snapshot for the approved step(s) that follow
  the gate (target step definition: task, agent_id, runtime, harness_id, context, webhook/webmcp
  actions, plus plan/workflow_definition version hash), canonical JSON (e.g. RFC 8785 JCS) → SHA-256
  digest; store `approval_binding = {schema_version, digest, snapshot_hash, expires_at, ...}` in the
  gate step entry. At approve: compute current digest and compare; on mismatch → reject with clear
  error (requires re-approval). At resume (`execute_workflow` after gate): re-verify digest against
  the workflow definition currently executing before running the next step (execution-time
  revalidation).
- **Backward compatibility**: legacy gates without binding keep previous behaviour behind an
  opt-in/flag; legacy flows not retroactively bound.
- **Acceptance**: S5 flips PASS (mutating task/target after pause → approval rejected); PG tests for
  matched/mismatched digest; existing approval tests still pass.
- **Risk**: medium (workflow definition is mutable JSON; need canonicalization + versioning; keep
  legacy path). **Effort**: M–L. **Rollback**: feature flag per workflow/mission; old step_results
  format remains valid.

### G3.2 — Expiration, revocation, single-use consume (EXTEND)

- **Reuse**: gate step entry; `approval_service`; `AuditEvent`.
- **Change**: gate entry gets `expires_at` (default TTL configurable; e.g. mission approval_policy or
  setting `approval.default_ttl_minutes`); approve path rejects expired gates; add
  `revoke` operation (`POST /workflows/runs/{id}/revoke` + CLI `approval revoke`) requiring approver
  actor + reason; revoking a paused gate cancels/blocks the run; `consumed_at`/`consumed_by` recorded
  on first consumption; attempting to reuse the same gate after consumption rejected (protects even
  if workflow state is edited).
- **Acceptance**: S6 becomes testable and PASS (expired/revoked/replay rejected); PG tests; audit
  events for expire/revoke.
- **Risk**: medium (new fields + API additions; legacy gates unaffected until expiry populated).
  **Effort**: M. **Rollback**: columns nullable; endpoints additive.

### G3.3 — `Mission.approval_policy` enforcement (INTEGRATE)

- **Reuse**: `Mission.approval_policy` JSON; workflow gate.
- **Change**: when policy requires approval (`require_approval` true / non-empty `approvers`), the
  mission cannot execute side-effect steps without an explicit gate in its workflow; fail-closed with
  a clear error; note on policy semantics (does not auto-insert gates in G3 v1 — require declared
  gate; document).
- **Acceptance**: policy-required mission without gate rejected; negative test added; docs.
- **Risk**: low (may block existing missions — migration/notice). **Effort**: S–M.
- **Rollback**: per-mission legacy default flag.

### G3.4 — Evidence ↔ approval linkage (EXTEND)

- **Reuse**: `Signal`, `Evidence`, `AuditEvent`.
- **Change**: add nullable `approval_event_id`/`authorization_ref` to Evidence (or a correlation
  table) so evidence produced after an approved gate references the approval decision; add
  `mission_id`/`workflow_run_id` attribution links where missing; S11 limitation
  (`has_approval_link_column=false`) closed.
- **Acceptance**: S11 remaining limitation resolved (new column populated for approval-related
  evidence); tests.
- **Risk**: low–medium (additive migration). **Effort**: S–M.
- **Rollback**: nullable column drop.

### G3.5 — Budget continuation for non-mission workflow approval resume (INTEGRATE with G2 budget)

- **Reuse**: G2 `authorize_dispatch`/`settle`; workflow approval execution.
- **Change**: on resuming a paused workflow (approve), if the paused run has no active reservation,
  create a new reservation for the continuation (scope `workflow:<id>`), estimate from remaining
  steps' `max_cost`, settle after continuation; keep mission-linked path unchanged (mission hold
  already spans gate).
- **Acceptance**: P10 gap closed; test paused workflow → approve → continuation reserved/settled.
- **Effort**: S–M. **Risk**: low.

### G3.6 — Decide/cover assistant/ask path (INTEGRATE or explicit exclusion)

- **Option A (preferred if approved)**: route `ask_service` LLM calls through
  `authorize_dispatch(scope_key="assistant"|... operation="ask")` + settle usage.
- **Option B**: keep excluded and clearly documented in claims/assessment.
- **Effort**: S.

## 4. Order and gates

1. Owner approves G3 scope + policy decisions: TTL default, revocation semantics, legacy gate
   behaviour (opt-in binding), approval policy semantics (reject without gate), assistant path option.
2. G3.1 → G3.2 → G3.3 → G3.4 → G3.5 → G3.6, each with PostgreSQL tests + harness re-run.
3. Re-run original G0/G1 harness + G2 14-scenario harness after: expected S5/S6 → PASS, all
   previously passing scenarios remain PASS, G2 14/14 remain PASS.
4. G4 (outbox/fencing/reaper/tamper-evident audit) remains a separate future phase.
5. Deployment/publish/share remain unauthorized until explicit approval.

## 5. Non-negotiable constraints

- Synthetic data + disposable PostgreSQL; no paid LLM calls, production traffic or external actions.
- Additive migrations only, reversible, validated upgrade/downgrade/upgrade on disposable PG.
- Preserve G0/G1/G2 evidence (no edits to prior result files).
- Do not claim G3 capabilities in public copy until implemented and verified.
- G3 is **not** implemented by this plan — approval required.
