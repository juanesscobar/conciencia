# DANIEL_ASSESSMENT_PACKET.md

Conciencia AI Control Plane — External Governance Assessment Packet — **updated with G0 + G1 evidence**
Prepared for: Daniel Fairbanks (independent reviewer)
Status: DRAFT — for owner approval before sharing. Not shared. Sanitized (no credentials, customer
data, private infrastructure identifiers or unrelated proprietary source).

## 1. Version-specific evidence (what changed since G0)

| Version | Ref | Governance evidence |
|---|---|---|
| Public branch | `v2-refactor` @ `383ac44` | Older state: no budget service, no shared approvals service |
| Stabilization | `stabilization/ai-lounge-v1.1` @ `23bfbe7` | Baseline for G0 static + dynamic evidence |
| External review docs | `08d99bf` | Initial read-only governance evidence pack |
| G0 evidence baseline | `28242dc` | G0 static baseline, isolated PostgreSQL harness (12 scenarios), assessment packets |
| **G1 (local branch, not deployed)** | `governance/g1-atomic-authorization` @ `4516b91` | Atomic authorization hardening: 11 PostgreSQL regression tests + harness after-run |
| Production (read-only) | `1f4ebf8` (image `sha256:29913824…`) | Unchanged; G1 not deployed |

G1 changes (code, local only): atomic mission start via CAS + explicit transitions + request-level
idempotency (`mission_runs.idempotency_key`, migration `cp002g1a`); centralized approval
authorization (`approval_service`: approver actor required, roles admin/owner/ceo, fail-closed;
API + CLI); atomic approval consumption (row lock); idempotent duplicate approval; transactional
approval + mission-transition AuditEvents; CLI `--actor` (no implicit privileged CLI bypass);
explicit authorized `rerun` semantics.

## 2. Version-specific architecture

Same core flow: API (JWT) → missions → workflow engine (declarative steps; `approval: true` gate
pauses) → adapters (generic LLM harness / openclaw CLI) → cost tracker → `cost_records`; budget
reservations per mission; `workflow_runs.events`/`step_results` JSON + `audit_events`; signals/evidence.
CLI (`conciencia`) talks to the DB directly.

G1-specific: approvals enter through `approval_service.approve_gate(..., actor=...)`; API handlers
pass `current_user`; CLI resolves the actor from the DB by username (`--actor`/`CONCIENCIA_ACTOR`);
`approval_service.require_approver` enforces existing roles; `workflow_engine.approve_step` locks
the `workflow_runs` row (`SELECT … FOR UPDATE`); approval + mission-transition `AuditEvent`s are
committed in the same transaction as the state change. Mission start uses compare-and-set and
`MissionRun.idempotency_key`; completed missions require explicit authorized `rerun`.

## 3. L4 runtime enforcement scope (Daniel's taxonomy — provisional)

> Daniel's taxonomy definitions (L4; S1/S2/S3; 20-test checklist) are **not present** in the
> workspace. This table is provisional; alignment must be confirmed. The original 20-test checklist
> is requested before claiming alignment with all twenty tests.

| Runtime enforcement question | G0 (`23bfbe7`) | G1 (`4516b91`) | Evidence |
|---|---|---|---|
| Approval gate stops execution at runtime | Yes | Yes | `workflow_engine.py` gate; S1/S2/S3; `test_workflows.py` |
| Approval consumed atomically once | No (S3) | **Yes** | G1 S3 PASS; `test_concurrent_approval_single_resume` |
| Approver authenticated + role-authorized | No (S4) | **Yes** | G1 S4 PASS (member→403); `test_unauthorized_approver_rejected` |
| Missing actor fails closed | No | **Yes** | `test_missing_actor_identity_rejected`; CLI requires `--actor` |
| Approval bound to action (payload/target/TTL/revocation) | No (S5/S6) | No — G2 | S5 still VIOLATION; S6 OUT_OF_SCOPE |
| Mission start single-winner | No (S2) | **Yes** | G1 S2 PASS; `test_concurrent_mission_start_single_winner` |
| Completed mission re-run blocked | No (S10) | **Yes** (explicit authorized rerun) | G1 S10 PASS; `test_invalid_state_transitions_and_explicit_rerun` |
| Budget enforced before dispatch | Partial (mission path) | Partial (unchanged) | S1 PASS; S8 VIOLATION |
| Budget safe across workers | No (S7) | No (unchanged, G2) | S7 VIOLATION |
| Interrupted runs/reservations recovered | No (S9) | No (unchanged, G2) | S9 VIOLATION |
| Approval decisions in the audit store | No (S11) | **Yes** | G1 S11 PASS; `test_authorized_approval_and_audit_persistence` |
| State change + audit transactionally consistent | Partial | **Yes** for approvals/transitions | `test_transaction_rollback_leaves_no_audit` |
| Approver identified in the decision record | No | **Yes** (`approved_by`, AuditEvent actor) | same tests |

## 4. Approval, budget and audit dataflows (updated)

Full diagrams: `APPROVAL_BUDGET_AUDIT_DATAFLOW.md` (G0 static view). G1 changes:

- **Approval**: gate pauses (`step_results` waiting) → approver (API JWT actor / CLI `--actor`)
  → `approval_service.require_approver` → `approve_step` locks row, checks paused, stores
  `approved_by` + idempotency key, writes `approval_granted|rejected` AuditEvent (`commit=False`)
  → single commit → resume; `mission_state_changed` AuditEvent (waiting_approval → running/completed)
  committed with mission status.
- **Mission start**: `UPDATE missions ... WHERE status IN (allowed)` CAS + `MissionRun` +
  `mission_state_changed` audit in one transaction; `Idempotency-Key` unique; lock released before
  provider execution.
- **Budget / audit**: budget path unchanged in G1 (reservation still pre-dispatch on mission path;
  DB-level concurrency, expiry, bypass paths untouched). Audit events for approvals/transitions are
  now persistent; audit table remains mutable by convention only (no DB immutability — G2).

## 5. Known limitations after G1 (explicitly not resolved)

1. Approval→action binding absent (S5); no TTL/revocation/single-use/revalidation (S6).
2. Budget concurrency unsafe across workers (S7); dispatch paths bypass budget (S8);
   no crash recovery/reaper (S9).
3. Evidence has no approval/authorization link column (`has_approval_link_column=false`).
4. Audit events not tamper-evident (no DB constraint/hash chain); workflow events mutable JSON.
5. `Mission.approval_policy` persisted but not enforced.
6. No outbox, no worker lease/fencing; single-tenant by design.
7. G1 not deployed; production `1f4ebf8` lacks G1 and the approval source-of-truth service.

## 6. Static vs dynamic evidence (separated)

**Static** (inspection): `EXTERNAL_GOVERNANCE_ARCHITECTURE.md`, `GOVERNANCE_CONTROL_MATRIX.md`
(updated for G1), `GOVERNANCE_EXECUTION_PATH_INVENTORY.md` (updated), `HARMAN_FINDINGS_VALIDATION.md`.

**Dynamic** (disposable PostgreSQL 17; synthetic data; mocked adapters):
- G0 before: `evidence/dynamic_harness_results.json` (commit `28242dc`) + `evidence/g1_harness_before.json`.
- G1 after: `evidence/g1_harness_after.json`; before/after table: `GOVERNANCE_G0_G1_COMPARISON.md`.
  Summary: S2, S3, S4, S10, S11 flipped VIOLATION→PASS; S5/S7/S8/S9 remain VIOLATION (G2/G3);
  S1 PASS; S12 negative control detected.
- G1 PG regression tests (11 passed): `evidence/g1_pg_tests.log`; full suite 460 passed / 1 skipped.
Static inspection is not treated as dynamic proof. Production was not exercised dynamically.

## 7. Reproduction instructions

- Harness: initdb trust PostgreSQL 17 → db `mc_gov_harness` → `$env:GOV_SRC=<worktree>` +
  `$env:DATABASE_URL=postgresql://.../mc_gov_harness` →
  `python scripts/governance_harness/run_dynamic_harness.py --out results.json`.
  Before: `GOV_SRC` at `23bfbe7` worktree; after: repository branch `4516b91`.
- G1 PG tests: `GOV_TEST_DATABASE_URL=postgresql://.../mc_gov_g1test python -m pytest tests/test_governance_g1_pg.py -q`.
- Full suite: `python -m pytest tests -q`.
- Migration: `alembic heads` → `cp002g1a`; validated on disposable DB (upgrade/downgrade/upgrade).
All commands and raw outputs: `GOVERNANCE_CORE_G1_TEST_REPORT.md` + `evidence/`.

## 8. Proposed assessment scope

In scope: G0 and G1 code at `23bfbe7` / `4516b91`; runtime enforcement of approval, budget, audit
controls; public claims alignment; review of the dynamic harness/design; proposed G2 sequence.
Out of scope: credentials, customer data, private infrastructure, unrelated code, model quality,
commercial terms. Production comparison stays read-only (`1f4ebf8`).

## 9. Disclosure and confidentiality terms (for discussion)

Confidential; no public disclosure/reuse without written permission; mutual NDA if required; no
owner/customer/infrastructure identifiers beyond this packet; deeper access (repo read, dynamic
tests) needs separate written owner approval limited to agreed scope; findings shared with the
owner first; no public attribution without consent.

## 10. S1/S2/S3 classification (proposed by Daniel) — provisional

Definitions not received; placeholder to confirm:

| Severity | Provisional view |
|---|---|
| S1 | Unauthorized approval/execution or budget oversubscription: G0 had these (S3/S4/S7/S8); **G1 closes S3/S4**; S7/S8 remain open (G2). |
| S2 | Missing control needing an edge condition: approval payload binding (S5), crash recovery (S9), audit gap (S11 — **G1 closes approval audit**; evidence link remains). |
| S3 | Documentation/claims mismatch, hardening backlog. |

## 11. Request: original 20-test checklist

We have not received Daniel's 20-test checklist and make no alignment claim. Please share the
checklist (and L4 / S1–S3 definitions) so we can map controls/tests item by item.

## 12. Suggested questions for the reviewer

1. Are the G1 guarantees (atomic starts/approvals, actor-bound approvals, transactional audit)
   sufficient as execution-flow controls; where must "authorization" claims stop?
2. Which remaining gaps are release-blocking for an "AI governance" claim — binding (S5),
   budget concurrency (S7), budget bypass (S8), crash recovery (S9)?
3. Is the G2 order (binding → budget coverage/concurrency → lease/reaper → outbox → audit/evidence)
   the minimal sensible path?
4. What evidence would you require before calling approval gates "governed actions"?

## 13. Handling

Confidential. No credentials or customer data provided; deeper dynamic testing requires separate
written authorization and a synthetic environment. Not shared as of 2026-12-26.
