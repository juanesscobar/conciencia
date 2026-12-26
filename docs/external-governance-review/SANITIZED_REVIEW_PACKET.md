# SANITIZED_REVIEW_PACKET.md

Conciencia AI Control Plane — Governance Review Packet (sanitized, for external reviewer)
Date: 2026-12-26 · Status: DRAFT for owner approval before sharing (not shared)

> Sanitized: no credentials, no customer data, no private infrastructure identifiers, no unrelated
> proprietary source. Repository-relative evidence only. Companion documents: `HARMAN_ORIGINAL_FINDINGS_MAPPING.md`,
> `GOVERNANCE_EVIDENCE_BASELINE.md`, `GOVERNANCE_DYNAMIC_TEST_REPORT.md`, `GOVERNANCE_CONTROL_MATRIX.md`,
> `APPROVAL_BUDGET_AUDIT_DATAFLOW.md`, `GOVERNANCE_EXECUTION_PATH_INVENTORY.md`, `GOVERNANCE_CLAIMS_ALIGNMENT.md`,
> `GOVERNANCE_CLAIMS_PATCH_DRAFT.md`, `DANIEL_ASSESSMENT_PACKET.md`.

## 1. What you are reviewing

An agent-operations "Control Plane": execution (missions, workflows, agents), economics (cost
records, budget reservations) and governance (human approval gates, audit events, evidence/signals).
Review question: are the governance controls real, sufficient and accurately described?

## 2. Version-specific architecture (baselines)

| Baseline | Commit | Governance state |
|---|---|---|
| Public branch `v2-refactor` | `383ac44` | Workflow approval gates + paused-run guard; **no** budget service, **no** shared approvals service (budget JSON only). |
| Stabilization `stabilization/ai-lounge-v1.1` | `23bfbe7` | Adds `approval_service.py` (single pending-gate source, API+CLI), CLI local mode, runtime adapter reporting, SQLite-safe fan-out; includes earlier budget wiring. Primary review target. |
| Production deployment (read-only) | `1f4ebf8` (image `sha256:29913824…`) | `budget_service.py` present/wired; `approval_service.py` absent; 4 workers; DB schema has additive nullable cost columns not used by the running app. |

Core flow (all versions): API (JWT) → missions → workflow engine (declarative steps; optional
`approval: true` pauses the run) → adapters (generic LLM harness / openclaw CLI) → cost tracker →
`cost_records`; budget reservations per mission; `workflow_runs.events` / `step_results` JSON and
`audit_events`; signals/evidence. CLI (`conciencia`) talks to the DB directly.

## 3. L4 runtime enforcement scope (Daniel's taxonomy — provisional)

> Daniel's taxonomy definitions (L4; S1/S2/S3; 20-test checklist) were not available when preparing
> this packet. The table is provisional and must be confirmed. We do not claim alignment with the
> 20-test checklist until it is shared.

| Runtime enforcement question | Answer at `23bfbe7` | Evidence |
|---|---|---|
| Approval gate stops execution at runtime | Yes | `workflow_engine.py:87-105,530-575`; dynamic S1/S2/S3; `tests/test_workflows.py:77` |
| Approval consumed atomically once | No (S3) | dynamic S3 |
| Approver authenticated + role-authorized | No (S4) | routers + `approval_service.py:95` (no actor) |
| Approval bound to action (payload/target/TTL/revocation) | No (S5); none exists (S6) | static + dynamic S5/S6 |
| Budget enforced pre-dispatch | Partial — mission-run path only | `mission_service.py:199`; S1 positive; S8 bypass |
| Budget safe across workers | No (S7) | `budget_service.py:28`; dynamic S7 |
| Interrupted runs/reservations recovered | No (S9) | dynamic S9 |
| Approval decisions in audit store | No (S11) | dynamic S11 |
| RBAC on mission/workflow/approval routes | No (S4) | role checks only in 3 other places |

## 4. Approval, budget and audit dataflows

Full diagrams: `APPROVAL_BUDGET_AUDIT_DATAFLOW.md`.

- **Approval**: `approval: true` step → `step_results` `waiting_approval` + unused random
  `approval_token` → run paused → `approval_service.pending_gates` → approve API/CLI →
  `approve_gate` → `approve_step` (guard: run paused) → step approved → resume after gate. Decision
  only in mutable JSON.
- **Budget**: `run_mission`: status guard → `MissionRun` commit → `budget_service.authorize`
  (hold) → workflow → commit actual or release on failure/interrupt. Unique `idempotency_key`; no
  expiry.
- **Audit**: `workflow_runs.events` timeline (mutable JSON, commit per event); `AuditEvent` for
  selected actions (tasks/agents/budget increase/assistant); approvals absent; signals/evidence
  linked to mission/signal only; system logs in-memory (200 entries).

## 5. Known limitations (as of `23bfbe7`; prod lags on approvals source of truth)

1. Approval is a flow gate, not a bound authorization (no digest/target/actor/TTL/revocation/
   single-use; no execution-time revalidation).
2. Not atomic: concurrent starts/approvals duplicate execution (S2/S3); sequential re-run of a
   completed mission allowed (S10).
3. RBAC absent on mission/workflow/approval routes.
4. Budget: process-local lock only (S7); other dispatch paths bypass (S8); no crash recovery (S9);
   best-effort cost persistence.
5. Audit/evidence mutable; approvals not in `audit_events` (S11); no tamper evidence.
6. `Mission.approval_policy` persisted but not enforced.
7. Single-tenant by design; no tenant isolation.
8. Public claims require qualification (see `GOVERNANCE_CLAIMS_PATCH_DRAFT.md`).

## 6. Static vs dynamic evidence (separated)

**Static** (code inspection at `23bfbe7`; prior pack `08d99bf`): `GOVERNANCE_CONTROL_MATRIX.md`,
`HARMAN_FINDINGS_VALIDATION.md`, `EXTERNAL_GOVERNANCE_ARCHITECTURE.md`.

**Dynamic** (G0, stabilization `23bfbe7`, disposable PostgreSQL 17.4, synthetic data, mocked
adapters): `GOVERNANCE_DYNAMIC_TEST_REPORT.md` + `evidence/dynamic_harness_results.json`.

| Dynamic scenario | Verdict |
|---|---|
| S1 positive control | PASS |
| S2 concurrent mission start | VIOLATION |
| S3 concurrent approval consumption | VIOLATION |
| S4 unauthorized approver | VIOLATION |
| S5 changed action after approval | VIOLATION |
| S6 revocation/expiry | OUT_OF_SCOPE |
| S7 concurrent budget oversubscription | VIOLATION |
| S8 alternative dispatch paths | VIOLATION |
| S9 worker interruption | VIOLATION |
| S10 duplicate request/retry | VIOLATION |
| S11 audit/evidence linkage | VIOLATION |
| S12 control disabled (negative control) | PASS_NEGATIVE_CONTROL_DETECTED |

Static inspection is not treated as dynamic proof. Production was not exercised dynamically.

## 7. Reproduction instructions

Initdb trust PostgreSQL 17 → database `mc_gov_harness`; `git worktree add --detach <tmp> 23bfbe7`;
set `GOV_SRC` (worktree root) and `DATABASE_URL` (db name must start `mc_gov_`);
`python scripts/governance_harness/run_dynamic_harness.py --out results.json`.
Expect positive control PASS and the summary above. Child processes reuse the same DB/code pin;
adapters are mocked (no LLM/network). Details/limitations: `GOVERNANCE_DYNAMIC_TEST_REPORT.md`.

## 8. Proposed assessment scope

In scope: runtime enforcement of approval, budget, audit/evidence at `23bfbe7`; comparison with
public `383ac44` and production `1f4ebf8` (read-only); claims alignment; review of G0 dynamic
design/results; proposed G1 sequence.
Out of scope: credentials, customer data, private infrastructure, unrelated code, model quality,
commercial terms.

## 9. Disclosure and confidentiality terms (for discussion)

- Confidential; no public disclosure or reuse without written permission.
- Mutual NDA if required. No customer/owner/infrastructure identifiers beyond this packet.
- Any deeper access (repo read, dynamic tests) requires separate written owner approval, limited to
  agreed scope. Findings shared with the owner first; no public attribution without consent.

## 10. S1/S2/S3 classification (proposed by Daniel) — provisional

Definitions not received; placeholder to confirm:

| Severity | Provisional view (replace with Daniel's definitions) |
|---|---|
| S1 | Unauthorized approval/execution or budget oversubscription in default deployment: missing approver RBAC/actor (S4), non-atomic approval consume (S3), duplicate mission start (S2), budget race (S7), budget bypass paths (S8). |
| S2 | Missing control needing an edge condition: approval payload binding (S5), no crash recovery (S9), audit gap (S11). |
| S3 | Documentation/claims mismatch, hardening backlog (claims alignment, mutable logs, optional RFC). |

## 11. Request: original 20-test checklist

We have not received Daniel's 20-test checklist and make no alignment claim. Please share the
checklist (and L4 / S1–S3 definitions) so we can map controls/tests item by item.

## 12. Suggested questions for the reviewer

1. Are the implemented controls sufficient as execution-flow controls; where must "authorization"
   claims stop?
2. Which gaps are release-blocking for an "AI governance" claim?
3. Is the G1 order (identity+audit → atomic states → budget coverage → permanent PG tests) the
   minimal sensible path?
4. What evidence would you require before calling approval gates "governed actions"?

## 13. Handling

Confidential. No public disclosure or reuse without written permission. No credentials or customer
data provided; deeper dynamic testing requires separate written authorization and a synthetic
environment.
