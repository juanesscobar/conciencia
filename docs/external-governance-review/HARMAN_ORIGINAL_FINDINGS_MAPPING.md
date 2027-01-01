# HARMAN_ORIGINAL_FINDINGS_MAPPING.md

Conciencia Governance Core — G0 Evidence Baseline · 2026-12-26
Phase: G0 only (evidence refinement + isolated dynamic verification + assessment package). No production
changes, deploy, publish, push or external sharing.

## 1. Source of the original findings

The prompt for this phase summarizes the original external review (Harman Rathi, AegisCBT) into five
areas. They are reproduced below as a **summary of the original findings, not a verbatim quotation**
(no verbatim message is stored in the repository/workspace; see `HARMAN_FINDINGS_VALIDATION.md`
"Source note").

| ID | Summary of the original finding (per phase prompt) |
|---|---|
| **F1** | `mission_service.py`: non-atomic mission starts and approval consumption; missing actor identity/RBAC binding and atomic consume guards. |
| **F2** | Approval-to-execution TOCTOU: mutable approval tokens without payload hash, target binding, TTL or revocation; missing uncertain/reconciling execution state. |
| **F3** | `economics_service.py`: post-execution accounting without transactional pre-dispatch budget reservations. |
| **F4** | Mutable `WorkflowRun.events`, `run.logs`, in-memory system logs, and insufficient referential integrity between authorization, execution and evidence. |
| **F5** | Misalignment between public platform claims and currently enforced capabilities. |

## 2. Baselines compared

| Key | Baseline | Ref |
|---|---|---|
| B-public | Public branch | `383ac44` (`v2-refactor`) |
| B-stab | Stabilization commit | `23bfbe7` (`stabilization/ai-lounge-v1.1`) |
| B-prod | Production deployment (read-only inspection) | `1f4ebf8` (v81 image `sha256:29913824…`; DB schema `cp002econ01` after 2026-12-25 P0-A) |
| B-docs | Review documentation baseline | `08d99bf` (external governance review evidence pack) |

## 3. Mapping: original finding → prior validation → baseline comparison → G0 evidence

### F1 — mission start/approval consumption atomicity, actor identity, RBAC

| Baseline | Finding status |
|---|---|
| B-public `383ac44` | Non-atomic start/approve present; no `approval_service.py`; role checks only in agents/settings/leadhunter search. |
| B-stab `23bfbe7` | Same service logic; `approval_service.py` added as API+CLI source of truth; no actor/RBAC on approvals. |
| B-prod `1f4ebf8` | Same mission/workflow logic; `approval_service.py` absent (old inline pending-approvals path); budget wiring present. |
| B-docs `08d99bf` | Static assessment: H2, H3, H12; control matrix C2, C3, C6, C7. |

Prior validation report mapping: `HARMAN_FINDINGS_VALIDATION.md` → H2 (non-atomic consume),
H3 (non-atomic start), H12 (actor/RBAC); `GOVERNANCE_CONTROL_MATRIX.md` → C2, C3, C6, C7.

G0 evidence: static refs `mission_service.py:168,192,199` (start), `workflow_engine.py:541,566`
(consume guard), `routers/workflows.py:158` & `routers/missions.py:172` (auth only, no role/actor
passed). **Dynamic** (PostgreSQL, synthetic): S2 (2 concurrent starts → 2 MissionRuns, 2 dispatches),
S3 (2 concurrent approvals → 2 dispatches), S4 (member role approves → HTTP 200, no actor field).

**G0 classification: STATICALLY_CONFIRMED + DYNAMICALLY_REPRODUCED.**

### F2 — approval-to-execution TOCTOU (hash/target/TTL/revocation; uncertain state)

| Baseline | Finding status |
|---|---|
| B-public `383ac44` | Approval gate pauses/resumes; `approval_token` random and unused; no digest/target/TTL/revocation; no uncertain state. |
| B-stab `23bfbe7` | Same; extra `approval_service` routing only. |
| B-prod `1f4ebf8` | Same gate code; no authorization record. |
| B-docs `08d99bf` | Static: H1, H9, H10; matrix C8, C9, C10; RFC section D. |

Prior validation mapping: H1 (no binding), H9/H10 (no lease/recovery → no uncertain/reconciling state),
`GOVERNANCE_CONTROL_MATRIX.md` → C8/C9/C10.

G0 evidence: static — `workflow_engine.py:95` token generated, no reader (grep: only that line);
`approve_step` takes only step index/boolean (`workflow_engine.py:530`); `ActionAuthorization`
absent (grep 0). Dynamic — S5: after pausing at the gate, the next step's task was changed from
`APPROVED-ACTION` to `MUTATED-AFTER-APPROVAL` and, after approval, the mutated task was dispatched
(1 call) with no rejection; S6: no revocation/expiry capability exists → OUT_OF_SCOPE.

**G0 classification: STATICALLY_CONFIRMED + DYNAMICALLY_REPRODUCED (S5); expiry/revocation
OUT_OF_SCOPE (capability absent).**

### F3 — post-execution accounting without transactional pre-dispatch budget reservations

| Baseline | Finding status |
|---|---|
| B-public `383ac44` | **Confirmed**: no `budget_service.py` on this branch (git ls-tree) — budgets are persisted JSON only; costs are recorded post-execution by `CostTracker._persist`. |
| B-stab `23bfbe7` | **Partially addressed**: `budget_service.authorize` is called before workflow execution in `mission_service.run_mission` (`mission_service.py:199`), commits actual cost after (`:249-264`), releases on handled failure/interrupt (`:258-283`). But the reservation is not concurrency-safe across workers (process-local `threading.RLock`, `budget_service.py:28`; prod runs 4 workers) and other dispatch paths bypass it. |
| B-prod `1f4ebf8` | Same partial state: budget_service present and wired (9 refs in `mission_service.py`), no DB-level lock. |
| B-docs `08d99bf` | Static: H5, H6; matrix C13–C18. |

G0 evidence: dynamic — S1 positive control: reservation `committed` (estimated 0.1 → actual 0.01)
on the mission path; S7: 4 separate OS processes, 0.6 limit, each authorized 0.4 → **4 granted,
reserved 1.6** (oversubscription); S8: workflow API and agent API dispatch with **0 reservations**;
S9: after a simulated crash the reservation stays `reserved` (no recovery); S10: a completed
mission can be re-run (HTTP 200) — sequential duplicate allowed (related to idempotency).

**G0 classification: STATICALLY_CONFIRMED for the original blanket claim (public branch);
on stabilization/prod the pre-dispatch reservation is RESOLVED_AND_TESTED (S1) but the
transactional/concurrency-safe part is DYNAMICALLY_REPRODUCED (S7) and coverage/bypass
DYNAMICALLY_REPRODUCED (S8).** Residual finding is CONFIRMED in its transactional sense.

### F4 — mutable events/logs, volatile system logs, weak referential integrity

| Baseline | Finding status |
|---|---|
| B-public / B-stab / B-prod | `WorkflowRun.events` and `step_results` are mutable JSON columns (`models/workflow.py:53-54`); `MissionRun.logs` copies events (`mission_service.py:374`); `system_logger.py:14` is in-process `deque(maxlen=200)`; `Evidence` has only `signal_id` FK. |

Prior validation mapping: H11; matrix C21–C27.

G0 evidence: dynamic — S11 (synthetic signal mission + gate mission): signal=1 / evidence=2 and
mission `evidence_ids` populated (link works), but **`audit_events` count after approval = 0**
(approval appears only in `workflow_runs.events`: `approval_required`, `approval_approved`);
`Evidence` columns = id, signal_id, kind, content, source, created_at — no approval/authorization link.
Static: no DB-level immutability/hash chain on `AuditEvent` (`models/audit.py:18,50`).

**G0 classification: STATICALLY_CONFIRMED + DYNAMICALLY_REPRODUCED (S11).**

### F5 — public claims vs currently enforced capabilities

| Baseline | Finding status |
|---|---|
| All branches | Public copy (`conciencia.software/plataforma`, README) states human approvals for every sensitive action, "full audit trail", per-project cost tracking, roles/permissions — implemented reality is opt-in gates, mutable traces, LLM-call-level costs, partial RBAC. |
| B-docs `08d99bf` | `GOVERNANCE_CLAIMS_ALIGNMENT.md` (K1–K10). |
| G0 | `GOVERNANCE_CLAIMS_PATCH_DRAFT.md` proposes qualified wording (not published). |

**G0 classification: STATICALLY_CONFIRMED (document analysis); dynamic evidence not applicable
(OUT_OF_SCOPE for code-level reproduction).**

## 4. Summary matrix (G0 vocabulary)

| Finding | Static evidence | Dynamic evidence (23bfbe7) | Overall G0 classification |
|---|---|---|---|
| F1 | `mission_service.py:168-215`, `workflow_engine.py:541`, routers (no role/actor) | S2 2 runs; S3 2 resumes; S4 member approved HTTP 200 | **DYNAMICALLY_REPRODUCED** |
| F2 | gate JSON only; no binding; token unused | S5 mutated action executed; S6 OUT_OF_SCOPE | **DYNAMICALLY_REPRODUCED**; TTL/revocation OUT_OF_SCOPE |
| F3 | budget_service partial; docstring admits process-local | S1 positive; S7 1.6 > 0.6; S8 bypass; S9 stuck; S10 duplicate rerun | **PARTIALLY RESOLVED + DYNAMICALLY_REPRODUCED** (residual) |
| F4 | mutable JSON, in-memory deque, no approval→audit link | S11 audit 0, no evidence link column | **DYNAMICALLY_REPRODUCED** |
| F5 | claims vs code table | n/a (doc analysis) | **STATICALLY_CONFIRMED** |

## 5. Notes / limits

- Additional finding surfaced by the G0 harness (not in the 5-area summary): **sequential duplicate
  run of a completed mission is accepted** (`mission.status` guard only covers `running` /
  `waiting_approval`), giving a second run and a second dispatch (S10). Recorded as a new finding
  for the backlog (G1 consideration).
- All dynamic results use the **stabilization commit `23bfbe7`** (isolated worktree) on a disposable
  PostgreSQL 17.4 database. Production (`1f4ebf8`) was inspected read-only and was not exercised
  dynamically.
- Static inspection is not treated as dynamic proof; each dynamic claim cites its scenario (S#) in
  `GOVERNANCE_DYNAMIC_TEST_REPORT.md`.
