# BUDGET_RESERVATION_CONTRACT.md

Conciencia Governance Core — G2 budget reservation contract (as implemented at `58c2495`)
2026-12-26 · PostgreSQL authoritative; SQLite/dev process lock = non-production convenience.

## 1. Model (table `budget_reservations`)

| Field | Type | Meaning |
|---|---|---|
| `id` | UUID | persistent reservation identity |
| `mission_id` | UUID nullable | mission scope (null for workflow/agent scopes) |
| `scope_key` | varchar(120) | primary scope: `mission:<uuid>` / `workflow:<id>` / `agent:<id>` / `global` |
| `operation` | varchar(40) | `mission_run`, `workflow_run`, `agent_run`, … |
| `actor_id` | varchar(100) nullable | requesting actor id where known (API JWT user) |
| `idempotency_key` | varchar(160) unique nullable | caller idempotency key |
| `request_hash` | varchar(64) | sha256(`operation|scope_key|mission_id|estimate_micros|actor_id`) — binding |
| `estimated_micros` / `actual_micros` | bigint | exact integer micro-USD (1 USD = 1_000_000) |
| `estimated_usd` / `actual_usd` | float | legacy/display columns kept in sync |
| `status` | varchar(20) | `reserved` · `settled` · `released` · `uncertain` (legacy `committed` = settled) |
| `meta` | json | attribution: agent/provider/model/run ids; `attribution`, `uncertain_reason` |
| `note`, `settled_at`, `created_at`, `updated_at` | | context/timestamps |

## 2. Lifecycle

```
                 settle(actual)                         (terminal)
   reserved ──────────────────────────────► settled
      │  │
      │  └── mark_uncertain(reason) ──► uncertain ──settle(actual)──► settled
      │                                  │  └─ release(allow_uncertain=True) ─► released (explicit)
      └── release() [confirmed pre-dispatch failure] ──► released (terminal)
```

Rules:
- `settled`: actual cost recorded (may exceed estimate → `over_estimate=true`).
- `released`: only for confirmed pre-dispatch failure or explicit operator decision; a settled
  reservation cannot be released; `uncertain` cannot be released without `allow_uncertain=True`.
- `uncertain`: ambiguous provider outcome (timeout/5xx/connection reset); it **continues to count**
  against available budget and is **never auto-released** on time/lease expiry (no automatic expiry
  implemented — recovery/reaper is G4).
- Duplicate `settle` on a settled reservation is a no-op returning the same record (no double count).
- Terminal states: `settled`, `released`.

## 3. Scopes and limits

- Primary scope: mission (`Mission.budget.cost_limit` / `max_cost_usd` / `usd_limit`) for mission
  dispatch; `workflow:<id>` / `agent:<id>` have no intrinsic limit unless `scope_limit_usd` or a
  global limit applies.
- Global scope (optional): `Setting` key `budget.global_limit_usd` (or env
  `GOVERNANCE_GLOBAL_BUDGET_USD`) caps the sum of all active reservations across scopes.
- `used(scope)` = Σ settled actuals + Σ reserved estimates + Σ uncertain estimates for that scope.
  Global `used` = same over all reservations.
- Admission: `used + requested <= limit` for **every** applicable scope.
- Locking: PostgreSQL `pg_advisory_xact_lock` keyed by sha256(scope_key)[:8], acquired for all
  applicable scopes in **ascending sorted key order** (deterministic; deadlock-free); held only for
  the short authorize/settlement transaction; **never** during provider execution.
- SQLite/dev: process RLock fallback only; not authoritative (tests only).

## 4. Idempotency and request binding

- Same `idempotency_key` + same `request_hash` → returns the existing reservation (no new hold).
- Same `idempotency_key` with a different payload (amount, mission/scope, actor, operation) →
  `BudgetConflict`. Legacy rows without `request_hash` are validated on mission + estimate.
- Concurrent same-key requests serialize on the scope lock; unique constraint catches the rest;
  loser returns the winner's reservation.
- Settlement idempotency is by reservation id (duplicate settle returns existing).
- Approval decisions: same approval Idempotency-Key requires same actor id and same decision
  (`approved_by.id`), otherwise rejected (G2 tightening).

## 5. Errors (fail-closed)

| Error | When |
|---|---|
| `BudgetDenied` | requested reservation would exceed an applicable limit (no row created; denial AuditEvent) |
| `BudgetConflict` | idempotency key reused with different request payload |
| `BudgetNotFound` | invalid/missing mission or reservation id |
| `BudgetError` | invalid amount, illegal transition (settle released, release settled, release uncertain) |
| DB error (e.g. missing table) | propagates → caller fails (no silent allowance) — verified G2-13 |

## 6. API surface (service)

- `authorize_dispatch(db, *, estimate_usd, operation, scope_key=None, mission_id=None,
  scope_limit_usd=None, actor_id=None, idempotency_key=None, note=None, meta=None) -> dict`
- `authorize(db, mission_id, estimate_usd, *, idempotency_key=None, note=None, actor_id=None,
  operation="mission_run", meta=None)` — mission wrapper
- `settle(db, reservation_id, actual_usd, *, note=None, attribution=None) -> dict`
  (`commit(...)` alias), result includes `over_estimate` + `budget` snapshot
- `release(db, reservation_id, *, note=None, allow_uncertain=False) -> dict`
- `mark_uncertain(db, reservation_id, *, reason=None, note=None) -> dict`
- `snapshot(db, mission_id) -> dict` — keys: `cost_limit`, `committed_usd` (legacy = settled),
  `settled_usd`, `reserved_usd`, `uncertain_usd`, `remaining_usd`, `available_usd`, `exhausted`,
  `enforced`, `*_micros`
- `platform_snapshot(db)`, `scope_snapshot(db, scope_key)`
- `estimate_workflow_usd(workflow)`, `is_ambiguous_error(exc)`
- HTTP: `POST /api/v1/workflows/{id}/run`, `POST /api/v1/agents/{id}/run` → 402 `budget_denied:
  ...`; `GET /api/v1/economics` and `/economics/missions/{id}` include `budget` snapshot.

## 7. Audit events (same transaction as the state change)

`budget_reservation_created`, `budget_reservation_settled`, `budget_reservation_released`,
`budget_reservation_uncertain` (commit=False + single commit); `budget_reservation_denied` after
rollback (separate transaction, no state change); `budget_increase_approved` is now in the same
transaction as the limit update. Payload includes reservation id, mission id, scope, operation,
previous/new status, micro amounts, actor, idempotency key, over_estimate/reason. `correlation_id`
≤ 50 chars.

## 8. Invariants

1. A protected dispatch path cannot start without a created reservation (budget_denied otherwise).
2. Under any concurrency (processes/workers), `settled + reserved + uncertain ≤ limit` for every
   applicable scope at every commit point (no oversubscription).
3. The same idempotency key + same request never creates a second financial commitment.
4. No reservation is released automatically after an ambiguous outcome.
5. Lock waits do not span provider calls.
6. Micro-unit arithmetic is exact (no float drift in limits/validation).

## 9. Known provider-side limitations (documented, not claimed as hard cap)

- A hard maximum spend cannot be guaranteed for providers whose worst-case cost is not bounded
  before dispatch (e.g. token-count-driven models with no strict output cap): the reservation is an
  **estimate-based hold**; actual can exceed (recorded, `over_estimate`, remaining can go negative).
- Provider-side failures after the provider already charged but before a usable response are
  represented as `uncertain` until reconciled (manual or G4 recovery).
- No automatic expiry/lease reaper for stale `reserved` holds yet (G4).
- Not implemented: outbox, worker fencing, multi-tenant isolation, revocation of in-flight holds.
