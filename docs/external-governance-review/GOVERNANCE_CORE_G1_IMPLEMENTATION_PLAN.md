# GOVERNANCE_CORE_G1_IMPLEMENTATION_PLAN.md

Conciencia Governance Core — G1 implementation plan · 2026-12-26
Status: **PROPOSAL — awaits explicit human approval. Nothing implemented in G0.**

Sequence rule: **REUSE → INTEGRATE → EXTEND → BUILD**. Preserve the existing Mission Control
architecture (missions, declarative workflows, approval gates, budget reservations, signals/evidence).
Do not build a parallel system. No deploy/publish/push in G0 or as part of proposal execution until approved.

## 1. G1 objective (minimal, high-value hardening slice)

Close the release-blocking governance gaps reproduced in G0 without changing the architecture:

- Give approvals an authenticated, authorized actor and an audit record.
- Make mission start and approval consumption atomic; stop duplicate resumes/starts.
- Make budget enforcement cross-worker safe and cover the other dispatch paths.
- Land the G0 dynamic harness as permanent PostgreSQL regression tests.

Explicitly **out of G1** (candidate G2/G3): full `ActionAuthorization` binding
(payload digest/target/TTL/revocation/single-use/revalidation), transactional outbox, worker
lease/fencing + reservation reaper, tamper-evident audit chain, claims publication.

## 2. Work items

### G1.1 — Approval actor + RBAC + audit event (REUSE)

| Field | Content |
|---|---|
| Reuse | `get_current_user` (JWT), `User.role` (ceo/admin/member/viewer), `AuditEvent` + `audit()` (`models/audit.py:50`), `approval_service.approve_gate` (`:95`). |
| Evidence/gap | `routers/workflows.py:158` and `routers/missions.py:172` never pass the user; `approve_gate` takes no actor; no `AuditEvent` on approval; S4 reproduced (member → HTTP 200, `has_actor_field=false`). |
| Change | Pass `current_user` (id, role, username) through `approve_gate` → `approve_mission_step` → `approve_step`; enforce an approver role policy (default: admin/ceo/owner); store actor id/role/username in the step decision (`approved_by`) and write `approval_granted`/`approval_rejected` `AuditEvent` in the same transaction; CLI requires `--actor`/`CONCIENCIA_ACTOR` or maps to a declared local actor; audit event carries `correlation_id = workflow_run id`. |
| Value | Attributable approvals; closes unauthorized-approver finding; audit trail for decisions. |
| Risk | Low. Signature change across 4 call sites + CLI; legacy callers (CLI without actor) need an explicit policy. |
| Effort | S–M (≈1 day with tests). |
| Acceptance criteria | (a) member-role approve → 403; (b) approver id/role present in step decision and in `audit_events` (same transaction); (c) register decision + audit atomically; (d) existing approval tests updated/passing. |
| Dependencies | none (independent). |
| Rollback | Feature flag `GOV_REQUIRE_APPROVER_ACTOR` (warn-only mode → then enforce); revert signature defaults. |

### G1.2 — Atomic mission start + approval consumption (INTEGRATE)

| Field | Content |
|---|---|
| Reuse | `mission_service.run_mission` guard (`:168`), `workflow_engine.approve_step` guard (`:541`), SQLAlchemy sessions, PostgreSQL row locks. |
| Evidence/gap | Check-then-act with separate commits: S2 (2 runs), S3 (2 resumes), S10 (second sequential run on completed mission accepted). No `with_for_update` in backend. |
| Change | 1) In `run_mission`: `SELECT ... FOR UPDATE` on the mission row (Postgres; SQLite path remains lock-free for tests) + state transition committed atomically with the MissionRun creation (or state → running before creating run in same transaction). 2) `approve_step`: `SELECT ... FOR UPDATE` on the workflow_run row (or conditional `UPDATE ... WHERE status='paused' RETURNING`), transition to running only if still paused; second consumer gets a clean 409/400. 3) Decide semantics for re-running a completed mission: default reject unless explicit `rerun` intent (product decision — proposed default reject, allow `rerun=true` after owner confirmation). 4) Optional `Idempotency-Key` header on `POST /missions/{id}/run` (additive nullable `idempotency_key` on `mission_runs` only if owner wants; otherwise the locked status guard suffices for G1). |
| Value | One execution per gate/start under concurrency; removes duplicate provider spend. |
| Risk | Medium: lock duration must cover only the short transition (not provider calls); Postgres advisory/row lock semantics; SQLite dev path stays compatible. |
| Effort | M (≈2–3 days). |
| Acceptance criteria | Postgres concurrent-run test: exactly one MissionRun and one dispatch; concurrent-approve test: one resume; duplicate sequential run rejected; re-approval already rejected (existing test); G0 S2/S3/S10 turn PASS in harness. |
| Dependencies | G1.1 for actor in audit + consistent errors. |
| Rollback | Remove explicit locks (additive SQLAlchemy `with_for_update`); flag restores old behavior. |

### G1.3 — Budget enforcement coverage + DB-level concurrency (INTEGRATE)

| Field | Content |
|---|---|
| Reuse | `budget_service.authorize/commit/release`, `BudgetReservation` (idempotency key unique), `budget_service.snapshot`. |
| Evidence/gap | `threading.RLock` only (`budget_service.py:28`); S7 oversubscription (4×0.4 vs 0.6); S8 bypass via `POST /workflows/{id}/run`, `POST /agents/{id}/run`, CLI workflow/agent; no expiry (S9). |
| Change | 1) Inside `authorize`, take a DB lock on the mission row (`SELECT ... FOR UPDATE` on `missions` row) before summing reservations — serialises across workers and processes. 2) Route other dispatch paths through `budget_service` (workflow run: require/derive a mission or a budget policy; agent run: same; default-deny for unbudgeted dispatch if owner approves policy). 3) Add `expires_at` on `BudgetReservation` (additive migration) and a small reaper/startup recovery for stale `reserved` (could be G2; for G1 docs note at minimum, blocking S9 acceptance optional). 4) Tests: cross-process concurrency test promoted from G0 S7. |
| Value | Real ceiling regardless of entry point and worker count. |
| Risk | Medium: policy decisions (unbudgeted dispatch default), potential contention on mission row (short), migration additive. |
| Effort | M (≈2–3 days; +1 day if reservation expiry included). |
| Acceptance criteria | Concurrent cross-process authorizations respect limit exactly (0/1 granted, never oversubscribe); `budget_reservations` created for workflow/agent dispatch paths (or denied per policy); production-shape 4-worker simulation passes; S7/S8 turn PASS. |
| Dependencies | G1.2 (state transition pattern). |
| Rollback | Flag per path (`BUDGET_ENFORCE_WORKFLOWS`); DB lock code removable. |

### G1.4 — Permanent PostgreSQL governance regression tests (EXTEND)

| Field | Content |
|---|---|
| Reuse | G0 harness (`scripts/governance_harness/`), pytest infra in `backend/tests/conftest.py`, disposable PG pattern. |
| Evidence/gap | G0 harness is a standalone runner; repo tests use in-memory SQLite (not valid for concurrency). |
| Change | Add `backend/tests/test_governance_postgres.py` marked `@pytest.mark.postgres` requiring `TEST_DATABASE_URL` (skip if absent) covering S1–S5, S7, S8, S10–S12 (S9 optional); CI job/service container for PostgreSQL in repo if CI exists; document command in `docs/DEVELOPMENT.md`. |
| Value | Prevents regressions; gives Daniel's review a reproducible gate. |
| Risk | Low; adds test-only dependencies. |
| Effort | S–M. |
| Acceptance criteria | `pytest -m postgres` runs green on a disposable PG; harness scenario results mapped 1:1 to tests. |
| Dependencies | G1.1–G1.3 for the targets of assertions. |
| Rollback | Tests marked skip-without-DB; delete file. |

### G1.5 — Documentation & claim readiness (REUSE, docs only)

- Update `docs/SECURITY.md` residual-risk section with G1 status; keep `GOVERNANCE_CLAIMS_PATCH_DRAFT.md`
  untouched (publishing is separate approval).
- **No public copy edits in G1.**

## 3. Mapping to G0 findings / evidence

| G0 evidence | Expected after G1 |
|---|---|
| S2 concurrent mission start | PASS (single run) |
| S3 concurrent approval consumption | PASS (single resume) |
| S4 unauthorized approver | PASS (403 / actor stored) |
| S5 changed action after approval | remains open → G2 (binding) |
| S7 budget oversubscription | PASS |
| S8 alternate dispatch bypass | PASS (enforced/denied per policy) |
| S9 crash recovery | partial: reaper in G2 (or G1 if approved scope extended) |
| S10 duplicate rerun | PASS (rejected unless explicit rerun) |
| S11 audit/evidence | partial: approval now in audit_events (G1.1); evidence→approval FK & tamper-evidence → G2 |
| S12 negative control | PASS (control present) |

## 4. Non-negotiable constraints

- Preserve existing endpoints and workflow semantics; additive changes only.
- Do not claim `ActionAuthorization`/binding, outbox, fencing, immutable audit as implemented until G2/G3.
- All tests use synthetic data; no paid LLM calls; no production mutation.
- Migrations (if any: `budget_reservations.expires_at`, optional `mission_runs.idempotency_key`) are
  additive, reversible, validated in isolated staging first, with a fresh backup + restore drill.
- Work stops at explicit human approval: this plan is a proposal only.

## 5. Proposed execution order and gate

1. Owner reviews G0 pack + this plan → approves scope/policy decisions (approver roles, unbudgeted
   dispatch default, completed-mission rerun default).
2. Implement G1.1 → run postgres tests → review.
3. Implement G1.2 → G1.3 → G1.4 → re-run harness (expect S2/S3/S4/S7/S8/S10 to flip PASS).
4. Deliver G1 report (static + dynamic evidence), keep G2/G3 proposals pending.

## 6. Open policy decisions for owner (needed before G1)

1. Approver roles allowed: `admin`/`ceo` only, or also `owner`? (suggest admin/ceo + explicit
   `approver_ids` list on mission/workflow).
2. Unbudgeted dispatch (workflow/agent run without a mission budget): deny by default, or allow
   with a configured global limit?
3. Re-running a completed mission: reject by default vs explicit `rerun` flag?
4. Should CLI approvals require an explicit actor identity (`--actor` / env) — yes/no?
5. Budget reservation expiry window (e.g. 15 min) and reaper cadence — include in G1 or defer to G2?
