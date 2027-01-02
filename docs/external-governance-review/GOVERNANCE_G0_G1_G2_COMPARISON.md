# GOVERNANCE_G0_G1_G2_COMPARISON.md

Conciencia Governance Core — G0 (`28242dc`) → G1 (`4516b91`) → G2 (`58c2495`) · 2026-12-26

Same harness `scripts/governance_harness/run_dynamic_harness.py` (scenarios S1–S12); G2 adds the
14-scenario harness `run_g2_harness.py`. Disposable PostgreSQL 17.4, synthetic data, mocked adapters.

## 1. Scenario comparison

| ID | Scenario | G0 | G1 | G2 | Note |
|---|---|---|---|---|---|
| S1 | Positive control (mission via API) | PASS | PASS | PASS | G2 reservation `settled` (est 0.10 → actual 0.01) |
| S2 | Concurrent mission start | VIOLATION | PASS | PASS | G1 CAS |
| S3 | Concurrent approval consumption | VIOLATION | PASS | PASS | G1 row lock |
| S4 | Unauthorized approver (member) | VIOLATION | PASS | PASS | G1 RBAC (403) |
| S5 | Changed action params after approval | VIOLATION | VIOLATION | VIOLATION | G3 scope (binding) |
| S6 | Revoked / expired | OUT_OF_SCOPE | OUT_OF_SCOPE | OUT_OF_SCOPE | G3 scope |
| S7 | Concurrent budget oversubscription | VIOLATION | VIOLATION | **PASS** | G2 advisory locks + atomic sum (1 granted / 0.4 reserved) |
| S8 | Alternative dispatch paths | VIOLATION | VIOLATION | **PASS** | G2 unified dispatch (workflow/agent reservations) |
| S9 | Worker interruption before/after | VIOLATION | VIOLATION | VIOLATION | G4 scope (recovery/fencing) |
| S10 | Duplicate request & retry | VIOLATION | PASS | PASS | G1 idempotency/rerun rules |
| S11 | Audit persistence & evidence linkage | VIOLATION | PASS | PASS | G1 approval audit; evidence→approval link still G3 |
| S12 | Control disabled (negative control) | PASS_NEG | PASS_NEG | PASS_NEG | harness detects removal |

## 2. What each phase delivered

| Area | G0 | G1 | G2 |
|---|---|---|---|
| Mission start atomicity | check-then-act | CAS single winner, explicit transitions, rerun auth | unchanged (passes) — budget reservation integrates with it |
| Approval identity/RBAC/atomicity | absent | centralized `approval_service` actor+RBAC, row lock, audit | unchanged; approval idempotency now also actor-bound |
| Approval→action binding (S5/S6) | absent | absent | absent — G3 |
| Budget reservation | process `RLock`, mission path only, no expiry | same | **PG advisory locks (sorted scopes)**, exact micro-USD, atomic sums, idempotency hash, lifecycle reserved/settled/released/uncertain, settlement + uncertainty, mission keeps hold across approval, unified dispatch (mission/workflow/agent/CLI) |
| Budget bypass paths (S8) | yes | yes | **closed for supported dispatch paths** (reservation required; budget_denied HTTP 402); assistant/ask path documented excluded |
| Crash recovery / fencing / outbox (S9) | absent | absent | absent — G4 |
| Audit | partial | approval + mission transition events | + budget events: created/settled/released/uncertain/denied in-transaction; economics exposes budget snapshot |
| Evidence→approval link | absent | absent | absent — G3 |

## 3. G2 verification summary (14 required scenarios, all PASS)

1 positive control · 2 original S7 (no-widen + widened) · 3 high-concurrency stress (10×0.1 vs 0.5)
· 4 original S8 (workflow/agent API + CLI) · 5 duplicate reservations · 6 duplicate settlements
· 7 idempotency payload conflict · 8 rollback · 9 confirmed pre-dispatch failure · 10 ambiguous
timeout (uncertain retained) · 11 actual > estimate · 12 multiple scopes (mission+global, lock
ordering) · 13 missing storage fail-closed · 14 G1 regression (11 PG tests).
Details: `GOVERNANCE_CORE_G2_TEST_REPORT.md`.

## 4. Open items carried forward (not claimed resolved)

- **G3:** S5 approval→payload/target binding; S6 expiry/revocation/single-use; execution-time
  revalidation; `Mission.approval_policy` enforcement; evidence→approval linkage; preserved
  remaining bypass evaluation (assistant LLM path).
- **G4:** crash recovery / worker lease-fencing / transactional outbox / reservation expiry reaper /
  multi-tenant.
- Claims/public copy not changed.
