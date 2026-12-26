# SANITIZED_REVIEW_PACKET.md

Conciencia AI Control Plane — Governance Review Packet (sanitized, for external reviewer)
Date: 2026-12-26 · Status: DRAFT for owner approval before sharing

> This packet contains no credentials, no customer data, no private infrastructure identifiers and
> no unrelated proprietary source. It summarizes repository-relative evidence only.

## 1. What you are reviewing

An agent-operations "Control Plane" with three pillars: execution (missions, workflows, agents),
economics (cost records and budget reservations) and governance (human approval gates, audit
events, evidence/signals). This review focuses on whether the governance controls are real,
sufficient and accurately described.

Three baselines:

1. **Public branch** `v2-refactor` — older open-source state (no budget guard, no shared approvals service).
2. **Stabilization commit** `23bfbe7` — primary review target.
3. **Production deployment** — read-only inspected; runs an earlier application build (`1f4ebf8`)
   than the stabilization commit.

## 2. Architecture in one page

- Missions reference workflow definitions and create `MissionRun` records.
- Workflow steps can declare `approval: true`; the engine pauses (`waiting_approval`) until a human
  approves/rejects; approving resumes after the gate.
- A shared service defines the canonical pending-approval queue for API and CLI (stabilization).
- A budget reservation service authorizes an estimate before a mission's workflow runs and
  commits actual cost or releases the hold.
- Costs of LLM calls are recorded per provider/model call; workflow runs accumulate tokens/cost per
  step; signals/evidence capture structured outputs.
- Audit events exist for selected actions; workflow events form an execution timeline.

## 3. What is implemented vs proposed (summary)

| Area | Implemented | Gaps |
|---|---|---|
| Approval gate pause/resume | Yes; guard prevents re-approving finished runs | No approver identity/role; no payload/target digest binding; no expiry/revocation/single-use; no execution-time revalidation |
| Concurrent execution | Single-active-run status guard | Check-then-act is not atomic (no row lock); concurrent approvals can both resume |
| Budget guard | Pre-dispatch reservation, actual reconciliation, release on failure; idempotency key | Process-local lock only (deployment runs multiple workers); only mission-run path enforces it (other dispatch paths bypass); no expiry/crash recovery |
| Cost accounting | Per-call records, per-step/mission aggregates | Best-effort persistence; ambiguous provider failures may lose cost; no mission/project attribution in current app build |
| Audit/evidence | Execution timeline, audit event table, signals/evidence | Mutable JSON timeline; no tamper evidence; approvals not written to audit events; volatile in-memory system logs |
| Action authorization RFC | Specification only | No authorization record/lifecycle/consume API implemented |

## 4. Key verification points (repository-relative)

- Approval gate: `backend/app/services/workflow_engine.py` — gate at ~87, `approve_step` at ~530,
  paused-run guard at ~541.
- Pending gates: `backend/app/services/approval_service.py` — `pending_gates` (~19), `approve_gate` (~95).
- Mission run/budget: `backend/app/services/mission_service.py` — `run_mission` (~162), status guard
  (~168), `budget_service.authorize` (~199), approval handler (~292).
- Budget: `backend/app/services/budget_service.py` — process-local lock (~28), `authorize` (~94),
  `commit` (~139), `release` (~177), `request_increase` (~197).
- Cost tracking: `backend/app/services/llm_harness/cost_tracker.py` — record (~59), best-effort
  persist (~93–116); `harness.py` retry loop (~96), cost recorded on success only (~107).
- Audit models: `backend/app/models/audit.py` (~18, ~50), `models/workflow.py` (~46–54),
  `models/signal.py` (~33, ~73); system logs `services/system_logger.py` (~14).
- Routes: `backend/app/routers/missions.py` (~161, ~172), `workflows.py` (~111, ~127, ~158),
  `agents.py` (~208); CLI approval `backend/cli.py` (~2457).
- Existing evidence: control matrix, findings validation, dataflow, architecture and backlog
  documents in this packet's companion files.

## 5. Findings summary (independent reviewer asked to validate)

Confirmed by code inspection at stabilization commit: approval gate is workflow continuation, not
a bound authorization; approval/mission transitions are not atomic; no idempotency for run/approve;
budget concurrency is process-local and bypassable through other dispatch paths; cost capture is
best-effort and unattributed; no outbox; no worker fencing/lease; no crash recovery; audit events
mutable and approvals absent from the audit table; approver identity/RBAC not enforced;
`approval_policy` persisted but not enforced.

Already resolved in stabilization: shared approval source of truth; guard against re-approving
finished runs. Public branch is weaker (no budget guard). Production still lacks the shared approval
service and uses the older application build.

Not verified: exact verbatim wording of the original external findings; dynamic multi-worker
reproduction (read-only phase; forced-violation test proposals included).

## 6. Suggested questions for the reviewer

1. Are the implemented controls sufficient as *execution-flow* controls, and where must they stop
   being described as authorization?
2. Which gaps are release-blocking for an "AI governance" claim: RBAC/actor on approvals, atomic
   transitions, budget multi-worker enforcement, approval binding, or tamper-evident audit?
3. Is the proposed hardening order (identity+audit → atomic states → budget coverage →
   lease/recovery → binding/digests → full ActionAuthorization) the minimal sensible path?
4. What evidence would you require before calling approval gates "governed actions"?

## 7. Requested output

Independent findings with severity and baseline applicability; per-control verdict; statement of
residual risk; optional prioritized hardening list.

## 8. Handling

Confidential. No public disclosure or reuse without written permission. No production credentials
or customer data are provided; any deeper dynamic test requires separate written authorization and
a synthetic environment.
