# DANIEL_ASSESSMENT_PACKET.md

Conciencia AI Control Plane — External Governance Assessment Packet
Prepared for: Daniel Fairbanks (independent reviewer)
Status: DRAFT — for owner approval before sharing. Not shared.

Sanitized: no credentials, no customer data, no private infrastructure identifiers, no unrelated
proprietary source. All references are repo-relative paths/commits or summarized findings.

## 1. What is being assessed

Whether the Conciencia AI Control Plane's governance controls are real, sufficient and honestly
described: human approval gates, budget/cost controls, audit/evidence integrity, execution
authorization. Scope is **runtime enforcement** of approval, budget and audit controls in the
application code, plus public claims alignment.

## 2. Version-specific architecture (baselines)

| Baseline | Commit | Governance state |
|---|---|---|
| Public branch | `v2-refactor` @ `383ac44` | Workflow approval gates + paused-run guard exist. **No** `budget_service.py`, **no** `approval_service.py` (budget JSON persisted only; no pre-dispatch guard). |
| Stabilization | `stabilization/ai-lounge-v1.1` @ `23bfbe7` | Adds `approval_service.py` (single pending-gate source for API+CLI), mission UUID coercion, CLI local mode, runtime adapter reporting, SQLite-safe fan-out. Builds on earlier CP-001 commits (budget wiring in `run_mission`, release on interrupt). |
| Production (read-only) | repo `1f4ebf8` (image `sha256:29913824…`) | `budget_service.py` present and wired (9 refs); `approval_service.py` **absent** (old inline pending approvals); 4 gunicorn workers; DB schema `cp002econ01` (additive nullable columns, app not using them). |

Architecture summary (same core in all): FastAPI control plane (JWT auth) → missions → workflow
engine (declarative steps, optional `approval: true` gate → paused) → adapters (generic LLM
harness / openclaw CLI) → cost tracker → `cost_records`; budget reservations per mission;
`workflow_runs.events`/`step_results` JSON + `audit_events` table; signals/evidence. CLI
(`conciencia`) talks to the DB directly.

## 3. L4 runtime enforcement scope (Daniel's taxonomy — provisional mapping)

> **Note:** Daniel's taxonomy document (including L4 definitions and S1/S2/S3 criteria) is **not
> present in the workspace**. The table below is a provisional scope statement written from our
> side. Alignment with his taxonomy must be confirmed; the original 20-test checklist is requested
> before making any "aligned with all 20 tests" claim.

Provisional L4 = "runtime enforcement": controls actually checked at execution time (not policy
documents, not design, not static review).

| L4 enforcement question | Current answer at `23bfbe7` | Evidence |
|---|---|---|
| Does a declared human approval gate stop execution at runtime? | Yes — engine pauses at `approval: true` step and resumes only after decision | static `workflow_engine.py:87-105,530-575`; dynamic S1/S2/S3 (gates pause in harness); tests `test_workflows.py:77` |
| Is approval consumed atomically once? | No — concurrent approvals resume twice | dynamic S3 |
| Is the approver authenticated and authorized by role? | No — JWT only; role `member` can approve; no approver stored | static routers; dynamic S4 |
| Is the approval bound to the action it authorized (payload/target/expiry)? | No — mutation after pause executes; no TTL/revocation | static; dynamic S5; S6 out-of-scope |
| Is budget enforced before dispatch? | Partially — mission-run path only | static `mission_service.py:199`; dynamic S1 (positive), S8 (bypass) |
| Is budget safe across concurrent workers? | No — process-local lock; oversubscription reproduced across processes | static `budget_service.py:28`; dynamic S7 |
| Are interrupted runs/reservations recovered? | No — stays `reserved`/`running` | dynamic S9 |
| Is policy for role enforcement checked at runtime on approval/run routes? | No — only runtime-config/settings/lead search | static; dynamic S4 |
| Are approval decisions recorded in the audit store? | No — only in mutable workflow events | dynamic S11 |

Requested from Daniel: his L4 definition/criteria + S1/S2/S3 mapping + the 20-test checklist, so we
can self-assess before his review.

## 4. Approval, budget and audit dataflows (summary)

Full sequence diagrams: `APPROVAL_BUDGET_AUDIT_DATAFLOW.md` (commit `08d99bf`).

- **Approval**: workflow step `approval: true` → `step_results` entry `waiting_approval` + random
  `approval_token` (never validated) → run paused → pending queue via `approval_service.pending_gates`
  → approve endpoint/CLI → `approve_gate` → `approve_step` (guard: run paused) → step approved,
  `current_step` advanced → `execute_workflow` resumes. Decision stored only in mutable JSON.
- **Budget**: `mission_service.run_mission`: status guard → create `MissionRun` (commit) →
  `budget_service.authorize(estimate)` (hold) → workflow executes → commit actual cost or release on
  failure/interrupt. `budget_reservations` has unique `idempotency_key`, no expiry.
- **Audit**: `workflow_runs.events` timeline (JSON, appended per event, commits per event);
  `AuditEvent` table for selected actions (tasks/agents/budget-increase/assistant); approvals
  absent; `Signal`/`Evidence` linked to mission/signal only; `system_logger` in-memory 200-entry
  deque.

## 5. Known limitations (as of `23bfbe7`; prod lags on approval source-of-truth)

1. Approval = execution-flow gate, not a bound authorization (no digest/target/actor/TTL/revocation/
   single-use; no execution-time revalidation).
2. No atomic consume / no DB row locks: concurrent mission starts (S2) and concurrent approvals (S3)
   duplicate execution; sequential duplicate run of completed mission allowed (S10).
3. RBAC absent on mission/workflow/approval routes; role checks only in 3 places.
4. Budget: process-local lock only (S7 oversubscription across processes); dispatch paths bypass
   budget (S8); no reservation expiry/crash recovery (S9); cost persistence best-effort; costs not
   linked to mission in app build.
5. Audit/evidence: mutable JSON events; approvals not in audit_events (S11); no tamper evidence;
   volatile system logs; no approval→evidence FK.
6. `Mission.approval_policy` persisted but not enforced.
7. Single-tenant by design; no tenant isolation.
8. Public claims need qualification (see `GOVERNANCE_CLAIMS_PATCH_DRAFT.md`).

## 6. Static vs dynamic evidence (clearly separated)

**Static** (inspection at `23bfbe7`; prior pack commit `08d99bf`): code paths, models, tests,
control matrix (`GOVERNANCE_CONTROL_MATRIX.md`), prior findings validation
(`HARMAN_FINDINGS_VALIDATION.md`), architecture and dataflow docs.

**Dynamic** (G0 isolated harness, stabilization `23bfbe7`, disposable PostgreSQL 17.4, synthetic
data, mocked adapters; commit for this pack): `GOVERNANCE_DYNAMIC_TEST_REPORT.md` +
`evidence/dynamic_harness_results.json`.

| Dynamic run | Result |
|---|---|
| S1 positive control (valid mission) | PASS |
| S2 concurrent mission start | VIOLATION (2 runs) |
| S3 concurrent approval consumption | VIOLATION (2 resumes) |
| S4 unauthorized approver | VIOLATION (member approved, no actor) |
| S5 changed action after approval | VIOLATION (mutated task executed) |
| S6 revocation/expiry | OUT_OF_SCOPE (absent) |
| S7 concurrent budget oversubscription | VIOLATION (4×0.4 vs 0.6 limit) |
| S8 alternative dispatch paths | VIOLATION (0 reservations; CLI no actor) |
| S9 worker interruption before/after | VIOLATION (stuck reserved/running) |
| S10 duplicate/retry | VIOLATION (sequential rerun 200; idempotent reservation OK; re-approve blocked) |
| S11 audit/evidence linkage | VIOLATION (approval not in audit_events; no approval link column) |
| S12 control disabled (negative control) | PASS_NEGATIVE_CONTROL_DETECTED |

No dynamic claim is made for production `1f4ebf8` (read-only inspection only).

## 7. Reproduction instructions

See `GOVERNANCE_DYNAMIC_TEST_REPORT.md` §6. Summary: initdb trust PostgreSQL 17 → db `mc_gov_harness`
→ `git worktree add --detach <tmp> 23bfbe7` → set `GOV_SRC` and `DATABASE_URL` (db name must start
`mc_gov_`) → `python scripts/governance_harness/run_dynamic_harness.py --out results.json`.
Expect positive control PASS and the same summary table. Child workers and CLI subprocess use the
same DB and code pin; adapters are mocked (no LLM/network calls).

## 8. Proposed assessment scope

In scope: governance runtime controls (approval, budget, audit/evidence) at stabilization commit
`23bfbe7`; comparison with public `383ac44` and production `1f4ebf8` (read-only); public claims
alignment; review of G0 dynamic test design/results; review of the proposed G1 sequence.
Out of scope: customer data, credentials, unrelated proprietary code, infrastructure details,
provider/model quality, commercial terms.

## 9. Disclosure and confidentiality terms (for discussion)

- Material is confidential; no public disclosure or reuse without written permission.
- No owner/customer/infrastructure identifiers beyond what is in this sanitized packet.
- A mutual NDA can be executed if required; scope/schedule to be agreed.
- Any deeper access (repository read, dynamic tests) requires separate written approval from the
  owner and will be limited to the agreed scope.
- Findings shared with the owner first; public attribution only if the owner agrees.

## 10. S1/S2/S3 classification (proposed by Daniel) — provisional

Daniel's definitions for S1/S2/S3 were not available at preparation time. Placeholder for
discussion (do not treat as final):

| Item | Our provisional view (to be replaced by Daniel's definitions) |
|---|---|
| S1 (proposed: highest severity) | Anything that allows unauthorized approval/execution or budget oversubscription in a default deployment: missing approver RBAC/identity (S4), non-atomic approval consumption (S3), duplicate mission start (S2), budget race (S7), dispatch paths bypassing budget (S8). |
| S2 | Controls that are missing but require an edge condition or non-default configuration: approval not bound to payload (S5), no crash recovery (S9), audit gap (S11). |
| S3 | Documentation/claim mismatches, residual hygiene, hardening backlogs (claims alignment, mutable logs, optional RFC items). |

We will reclassify strictly using Daniel's definitions once provided.

## 11. Request: original 20-test checklist

We have **not** received Daniel's 20-test checklist and make **no** claim of alignment with all
twenty tests. Please share the checklist (and the L4/S1-S3 taxonomy definitions) so we can map our
current controls and tests to each item before the assessment.

## 12. Target of the review (ask)

Independent findings with severity; control-by-control verdict; residual-risk statement; optional
prioritized hardening list consistent with **REUSE → INTEGRATE → EXTEND → BUILD**.
