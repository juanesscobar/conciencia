# GOVERNANCE_CORE_G2_IMPLEMENTATION_REPORT.md

Conciencia Governance Core — G2 Transactional Budget Enforcement · 2026-12-26
Scope: local implementation + isolated testing only. No deployment, remote push, publication,
external sharing or production migration.

## 1. Baselines / G2 branch

| Item | Ref |
|---|---|
| G0 | `28242dc` |
| G1 implementation | `4516b91` |
| G1 documentation | `4c98d11` |
| **G2 branch** | `governance/g2-transactional-budget` (from `4c98d11`) |
| **G2 implementation commit** | `58c24952691e05cf2828252b7d669ce37031d5cb` (`58c2495`) |
| G2 docs commit | see §10 (same branch) |
| Production (unchanged) | `1f4ebf8` |

Preserved: G0/G1 harness scripts, G0/G1 evidence JSON/logs, G1 tests (all still passing).

## 2. P0 — G1 security preflight (performed before G2 work)

| Check | Result |
|---|---|
| CLI actor auth vs username assertion | `conciencia approve --actor <username>` resolves the username in the DB and enforces the approver role (`approval_service.actor_from_username`). The assertion is **not** cryptographic authentication: the CLI runs with direct DB credentials (DATABASE_URL / local SQLite). **Trust boundary:** anyone who can run the CLI already holds DB credentials (equivalent to DB admin); the actor value is an audit attestation, not a secret. Missing actor fails closed (CLI exits 1). No implicit privileged bypass was added in G1 (verified: without `--actor`, approve fails). |
| Unauthorized operator impersonating an approver | Over HTTP: impossible — actor is the JWT subject (member → 403 confirmed in G1 S4). Over CLI: a DB-credential holder can pass any existing approver username — inherent to direct-DB local operation, not a privilege gain beyond DB access. **Documented limitation; treated as trust boundary, not a remote authorization bypass.** Recommended: restrict DB/CLI access, log the asserted actor (G1 audit). |
| Idempotency key binding to actor / operation / payload | **G1 gap found:** `BudgetReservation` idempotency returned any existing reservation for the same key without validating the request; mission `MissionRun.idempotency_key` was global but not actor/payload bound; approval idempotency did not check the actor. **Fixed in G2** for budget (request_hash = sha256(operation|scope|mission|estimate_micros|actor_id); mismatch → `BudgetConflict`; G2-7, test_governance_g2_pg) and for approvals (same key requires same actor id → ValueError otherwise; `workflow_engine.approve_step`). MissionRun idempotency remains key+mission bound (documented; no payload beyond mission/rerun). |
| Reuse of the same key with different parameters | G2: BudgetConflict (G2-7 conflicts=2; PG test). Approval: actor/decision mismatch rejected. |
| Approval audit transaction consistency | G1 tests still pass: `test_transaction_rollback_leaves_no_audit`, `test_authorized_approval_and_audit_persistence`; G1 regression scenario G2-14 (11 G1 PG tests) passed. |
| Reachable authorization bypass? | **No** reachable bypass on the HTTP API boundary. CLI operation is a local DB-credential trust domain (documented above). No stop condition triggered. |

## 3. P1 — Atomic budget reservation

Core: `backend/app/services/budget_service.py` (rewritten), `backend/app/models/budget.py`,
migration `cp002g2a_budget_reservation_semantics.py`.

- **Scope model:** primary scope `mission:<mission uuid>` (mission budget limit) or
  `workflow:<wf id>` / `agent:<agent id>`; optional **global** scope via Setting
  `budget.global_limit_usd` (env `GOVERNANCE_GLOBAL_BUDGET_USD` fallback) that caps all active
  reservations. `BudgetReservation.mission_id` now nullable; `scope_key`, `operation`, `actor_id`,
  `request_hash`, `estimated_micros`, `actual_micros`, `meta`, `settled_at` added.
- **PostgreSQL locking:** `SELECT pg_advisory_xact_lock(hashtext-like key)` per scope, acquired in
  deterministic **sorted** order (sorted by scope key → no deadlock across global+mission).
  Transaction-scoped → released at commit; **locks are not held during provider calls**
  (authorize commits before dispatch). No process-local lock used on PostgreSQL; SQLite/dev only
  falls back to a process RLock (documented non-production).
- **Exact arithmetic:** integer **micro-USD** (`MICROS_PER_USD = 1_000_000`), `estimated_micros`/
  `actual_micros` BigInt; legacy float columns kept in sync (`usd_to_micros`/`micros_to_usd` using
  Decimal ROUND_HALF_UP). Snapshot exposes micros + USD.
- **Atomic validation:** inside the locked transaction sum settled + reserved + uncertain per
  applicable scope, compare `used + requested <= limit`; single winner when insufficient
  (G2-2/G2-3 passed). `used` counts settled actuals, reserved estimates and uncertain estimates.
- **Lifecycle:** `reserved | settled | released | uncertain` (legacy `committed` accepted as settled;
  migration maps committed→settled and backfills micros/scope_key).
- **Idempotency:** `idempotency_key` unique + `request_hash` binding; same key + same request returns
  existing reservation (no double count); different amount/mission/actor/operation → `BudgetConflict`.
- New/changed API: `authorize_dispatch(...)`, `authorize(...)` (mission wrapper),
  `settle(...)` + `commit(...)` alias, `release(...)` (refuses uncertain unless explicit
  `allow_uncertain`), `mark_uncertain(...)`, `snapshot(...)` (adds `settled_usd`, `uncertain_usd`,
  `available_usd`; keeps `committed_usd`/`remaining_usd`), `platform_snapshot(...)`,
  `scope_snapshot(...)`, `estimate_workflow_usd(...)`, `is_ambiguous_error(...)`.
- **Not claimed:** an absolute hard spending cap for providers whose max cost cannot be bounded
  before dispatch (documented limitation); no lease/expiry reaper (G4).

## 4. P2 — Unified governed dispatch

Shared boundary = `budget_service.authorize_dispatch` + `settle` / `release` / `mark_uncertain`.
Integrated entry points (all cost-bearing dispatch):

| Path | Integration |
|---|---|
| Mission execution | `mission_service.run_mission` (already `authorize`; now passes actor_id, scope metadata, attribution; **keeps reservation reserved while waiting_approval**, settles/releases on approval completion; rejects over-budget before dispatch) |
| Workflow execution | `routers/workflows.py:run_wf` and CLI `workflow run` — reserve before `execute_workflow` (scope `workflow:<id>`, estimate from step `max_cost`), settle actual step cost, release on pre-dispatch failure / uncertain on ambiguous timeout; HTTP 402 on budget_denied |
| Direct agent execution | `routers/agents.py:run_agent` — reserve before adapter dispatch (scope `agent:<id>`, estimate `agent.cost_per_execution`), settle with usage cost, release/uncertain on failure; HTTP 402 on budget_denied |
| CLI execution | `mission run` (mission_service path), `workflow run`, `agent run` — `authorize_dispatch` + settle/release; optional `--idempotency-key` |
| Runtime adapters | covered by enclosing mission/workflow/agent reservation (adapter dispatch only happens inside a reserved path) |
| Cost-bearing external tools | workflow `webmcp` steps and parallel children execute inside workflow/mission reservations |

Ungoverned / excluded (explicitly identified): `assistant`/`ask` LLM path (`routers/assistant.py`,
`services/ask_service.py`) and `POST /economics/external-cost` (cost record only) have no reservation
— documented as out of the G2 enforcement claim (candidate G3/G4). Legacy direct SQL/DB scripts are
outside the application boundary.

## 5. P3 — Settlement and reconciliation

- `settle()` (alias `commit`): idempotent duplicate settlement (returns existing, no double count);
  accepts actual > estimate and flags `over_estimate`; refuses released reservations; settles from
  uncertain (reconciliation); attribution persisted in `meta.attribution` (mission_id, run id,
  workflow_id, agent_id, provider, model, runtime where available).
- `release()`: for confirmed pre-dispatch failures / explicit release; **refuses uncertain
  reservations unless `allow_uncertain=True`** (explicit operator decision).
- `mark_uncertain(reason)`: for ambiguous provider outcomes (timeout/5xx/connection reset detected by
  `is_ambiguous_error`); reservation remains counted in `uncertain_usd`/available; **never
  auto-released** on time/lease expiry (no automatic expiry implemented — G4).
- Mission approval path: reservation created at mission start stays `reserved` during
  `waiting_approval`; settles when the approval path completes the run; releases on reject/failure
  after approval (`mission_service.approve_mission_step`).
- Known limitation: a non-mission workflow paused at an approval gate settles its current step cost;
  the resumed continuation (`approve_run`) executes follow-up steps without a new reservation —
  documented as G3/G4 gap (not claimed covered). Provider-side hard-cap limitations documented in
  `BUDGET_RESERVATION_CONTRACT.md`.

## 6. P4 — Audit and observability

- AuditEvent written in the same transaction as budget state changes (`commit=False` + single
  commit): `budget_reservation_created`, `budget_reservation_settled`,
  `budget_reservation_released`, `budget_reservation_uncertain` (payload: reservation_id,
  mission_id, scope_key, operation, status transition, micro units, actor, idempotency key,
  over_estimate). `budget_reservation_denied` emitted after rollback in its own transaction (no
  state change) with limit/used/requested scope and reason. Denials never leave a reservation.
  `budget_increase_approved` now uses same transaction (no swallow) via `_audit`.
  correlation_id ≤50 chars (VARCHAR(50)).
- Existing interfaces extended: `GET /api/v1/economics` (`platform_economics`) and
  `GET /api/v1/economics/missions/{id}` (`mission_economics`) now include `budget` snapshot
  (reserved / settled / uncertain / available) — no parallel dashboard/ledger.
- `budget_service.snapshot` is the existing mission view (adds the new fields).

## 7. Migration

- New revision **`cp002g2a`** (down_revision `cp002g1a`): `budget_reservations.mission_id` nullable;
  add `scope_key`, `operation`, `actor_id`, `request_hash`, `estimated_micros`, `actual_micros`,
  `meta`, `settled_at`; indexes `ix_budget_reservations_scope_key`,
  `ix_budget_reservations_status`; backfill legacy rows (status committed→settled, micros from
  floats, scope_key from mission_id).
- Validated on disposable PostgreSQL 17 (`mc_gov_g2mig`): simulate cp002g1a schema → stamp
  `cp002g1a` → `alembic upgrade head` (8 new columns, mission_id nullable YES, 2 indexes,
  version cp002g2a) → `alembic downgrade cp002g1a` (columns 0, mission_id NOT NULL) → `alembic
  upgrade head` again. `alembic heads` → `cp002g2a`.
- Not applied to production (production migration unauthorized). Downgrade caveat: reverting to
  NOT NULL mission_id fails if non-mission reservations exist (delete/migrate them first).

## 8. Acceptance criteria

| Criterion | Result | Evidence |
|---|---|---|
| S7 PASS (no concurrent oversubscription) | PASS | original harness after (S7 PASS: 4 workers → 1 granted, reserved 0.4), G2 harness G2-2 (with + without widened window), G2-3 stress, `test_governance_g2_pg` concurrency tests |
| S8 PASS (no bypass through supported protected dispatch paths) | PASS | harness after S8 PASS (workflow API 1 reservation, agent API 2); G2-4; CLI workflow/agent run integrated |
| All previously passing G1 scenarios remain PASS | PASS | harness after: S1/S2/S3/S4/S10/S11 PASS, S12 negative control; G2-14 runs the 11 G1 PG tests (passed) |
| Duplicate requests cannot create duplicate financial commitments | PASS | G2-5 duplicate reservation (same id, reserved once), G2-6 duplicate settlement (settled once), PG tests |
| Ambiguous outcomes retain reservation pending reconciliation | PASS | G2-10 uncertain_counted, release blocked; PG test |
| Audit records accurately reflect budget state transitions | PASS | same-transaction AuditEvents; G2-8 rollback leaves 0 reservation; PG tests; G1 audit tests |
| Migration upgrade/downgrade/upgrade validated | PASS | `_g2_migration_check.py` → MIGRATION_OK |

S5/S6 remain G3 scope; S9 (full crash recovery / fencing / outbox) remains G4 scope; not claimed
resolved. S5/S6/S9 show VIOLATION/OUT_OF_SCOPE in the harness after-run exactly as before.

## 9. Rollback considerations

- Code: revert `58c2495` on the branch (no production impact — not deployed/pushed).
- Schema: `alembic downgrade cp002g1a` removes the new columns/indexes and restores mission_id NOT
  NULL (caveat: requires no non-mission reservation rows). Leaving nullable/additive columns after
  a code rollback is harmless.
- Behaviour: legacy `commit()` still works (alias of settle; status value is now `settled`);
  `snapshot()` keeps old keys (`committed_usd`, `remaining_usd`) + adds new ones. API additions:
  HTTP 402 `budget_denied` on workflow/agent run when a scope limit is exceeded; new optional
  `Idempotency-Key` headers / CLI flags.

## 10. Deliverables and verdict

- This report, `GOVERNANCE_CORE_G2_TEST_REPORT.md`, `GOVERNANCE_G0_G1_G2_COMPARISON.md`,
  `BUDGET_RESERVATION_CONTRACT.md`, `BUDGET_ENFORCEMENT_PATH_MATRIX.md`,
  updated `GOVERNANCE_CONTROL_MATRIX.md` and `GOVERNANCE_EXECUTION_PATH_INVENTORY.md`,
  `GOVERNANCE_CORE_G3_IMPLEMENTATION_PLAN.md`, updated `DANIEL_ASSESSMENT_PACKET.md`.
- Evidence: `evidence/g2_harness_results.json`, `g2_harness_run.log`,
  `g2_full_harness_before.{json,log}`, `g2_full_harness_after.{json,log}`,
  `g2_pg_tests.log`, `g1_pg_tests_g2_regression.log`, `g2_full_suite.log`.

**Verdict: GO — G2 local readiness.** S7/S8 PASS; all G1-passing scenarios remain PASS; G2 14/14
harness scenarios PASS; G2 PG tests 13 passed; G1 PG tests 11 passed; full app suite 460 passed,
2 skipped (the two PG-only modules when `GOV_TEST_DATABASE_URL` is unset). Not deployed, pushed,
published or shared. G3 awaits explicit approval.
