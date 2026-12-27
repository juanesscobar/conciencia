# DANIEL_ASSESSMENT_PACKET.md

Conciencia AI Control Plane — External Governance Assessment Packet — **updated with G0 + G1 + G2 + G3 evidence**
Prepared for: Daniel Fairbanks (independent reviewer)
Status: DRAFT — for owner approval before sharing. Not shared. Sanitized (no credentials, customer
data, private infrastructure identifiers or unrelated proprietary source).

## 1. Version-specific evidence

| Version | Ref | Governance evidence |
|---|---|---|
| Public branch | `v2-refactor` @ `383ac44` | Older state: no budget service, no shared approvals service |
| Stabilization | `stabilization/ai-lounge-v1.1` @ `23bfbe7` | G0 static + dynamic baseline |
| External review docs | `08d99bf` | Initial read-only governance evidence pack |
| G0 evidence baseline | `28242dc` | G0 static baseline + isolated PostgreSQL harness (12 scenarios) |
| G1 (local, not deployed) | `governance/g1-atomic-authorization` @ `4516b91` (+ docs `4c98d11`) | Atomic authorization hardening: 11 PG tests; S2/S3/S4/S10/S11 PASS |
| G2 (local, not deployed) | `governance/g2-transactional-budget` @ `58c2495` (+ docs `d17d8c6`) | Transactional budget enforcement: PG advisory locks + micro-USD reservations, unified dispatch (mission/workflow/agent/CLI), settlement lifecycle, budget audit; 13 PG tests; original harness S7/S8 PASS; 14/14 G2 scenarios |
| **G3 (local, not deployed)** | `governance/g3-action-authorization` (local branch; commits in final G3 report) | Action authorization binding: `ActionAuthorization` (RFC 8785 canonical digest, target, tool identity, budget/ceiling, policy snapshot), lifecycle expiry/revocation/single-use, atomic consumption at dispatch boundary, snapshot dispatch, approval_policy enforcement, evidence/audit linkage, non-mission workflow continuation budget; 23 PG tests; 24 canonical tests; original harness **S5/S6 now PASS**; 10/10 G3 harness; migration `cp002g3a` validated |
| Production (read-only) | `1f4ebf8` (image `sha256:29913824…`) | Unchanged; G1/G2/G3 not deployed |

## 2. Version-specific architecture

Core flow unchanged: API (JWT) → missions → workflow engine (declarative steps; `approval: true`
gate pauses) → adapters (generic LLM harness / openclaw CLI) → cost tracker → `cost_records`;
budget reservations; `workflow_runs.events`/`step_results` JSON + `audit_events`; signals/evidence.

- **G1**: approvals via centralized `approval_service.approve_gate(..., actor=...)`; API passes
  `current_user`; CLI resolves actor by username (role checked); `workflow_engine.approve_step` row
  lock; approval + mission-transition AuditEvents in same transaction; mission CAS start; explicit
  authorized rerun; `MissionRun.idempotency_key`.
- **G2**: `budget_service.authorize_dispatch` (PG `pg_advisory_xact_lock` per scope in sorted order,
  atomic sum of settled+reserved+uncertain+requested, integer micro-USD, `request_hash` idempotency
  binding); reservation lifecycle `reserved|settled|released|uncertain`; settle/release/mark_uncertain
  row-locked + AuditEvents same tx; mission hold spans approval; workflow/agent run API+CLI reserve
  and settle; HTTP 402 budget_denied; `GET /economics` returns budget snapshot.
- **G3**: `ActionAuthorization` table (`action_authorizations`) created at each approval gate,
  bound to the canonical descriptor of the following step (RFC 8785 JCS canonical JSON + SHA-256
  digest over action_type, tool identity, target resource, workflow/step, parameters).
  `authorization_service`: propose / approve (approver role, idempotency bound to actor+operation+
  payload digest) / reject / revoke / expire / atomic single-use consume (row lock; verifies
  actor/authority, state, expiry, digest of actual dispatch payload, target/tool/action type,
  budget reservation or ceiling) / dispatch attempt + outcome. `workflow_engine` revalidates the
  digest at approve, consumes atomically before dispatch and dispatches the deep-copied validated
  snapshot; non-mission paused runs keep/resume with a valid budget reservation; unknown outcomes
  mark the reservation `uncertain`. `Mission.approval_policy` validated fail closed and requires
  a declared approval gate. Audit events: authorization_proposed/approved/rejected/revoked/expired/
  consumed/digest_mismatch/authority_failed/budget_invalid/execution_attempted/execution_outcome,
  same transaction as state changes. New endpoints: run revoke + authorizations list/get/revoke.

## 3. L4 runtime enforcement scope (Daniel's taxonomy — provisional)

> Daniel's taxonomy definitions (L4; S1/S2/S3; 20-test checklist) are **not present** in the
> workspace. Provisional table; alignment to confirm. The original 20-test checklist is requested
> before claiming alignment with all twenty tests.

| Runtime enforcement question | G0 (`23bfbe7`) | G1 (`4516b91`) | G2 (`58c2495`) | G3 (local branch) | Evidence |
|---|---|---|---|---|---|
| Approval gate stops execution at runtime | Yes | Yes | Yes | Yes | gate; G1 S2/S3; `test_workflows` |
| Approval consumed atomically once | No (S3) | **Yes** | Yes | Yes | S3 PASS; G1 PG test; G3 `test_08`/`test_09` |
| Approver authenticated + role-authorized | No (S4) | **Yes** | Yes | Yes | S4 PASS (403); G1 PG tests; G3 `test_05` |
| Mission start single-winner | No (S2) | **Yes** | Yes | Yes | S2 PASS; G1 PG test |
| Completed mission re-run blocked | No (S10) | **Yes** | Yes | Yes | S10 PASS |
| Approval bound to action (payload/target/TTL/revocation) | No | No | No | **Yes** | S5 PASS, S6 PASS; G3 `test_02`–`07`, harness G3-2..7 |
| **Budget enforced before dispatch (all supported paths)** | Partial (mission) | Partial (mission) | **Yes** | Yes | S7/S8 PASS; G2-1..4; 402 |
| **Budget safe across concurrent workers/processes** | No (S7) | No (S7) | **Yes** | Yes | S7 PASS; G2-2 (no-widen + widen), G2-3 stress |
| **Duplicate reservation/settlement cannot double-commit** | No | No | **Yes** | Yes | G2-5/6; idempotency hash G2-7 |
| **Ambiguous outcome retains reservation (uncertain)** | — | — | **Yes** | Yes | G2-10; release blocked unless explicit; G3 unknown outcome preserves uncertainty |
| Interrupted runs/reservations recovered | No (S9) | No | No | No — G4 | S9 VIOLATION |
| Approval decisions in audit store | No | **Yes** | Yes | Yes | G1 S11 PASS; G3 authorization_* events same tx |
| Budget state transitions audited transactionally | No | No | **Yes** | Yes | G2-8; PG tests |
| Evidence↔approval linkage | No | No | No | **Yes** (authorization/execution/evidence refs) | G3 `test_19`; step results + row + audit |

## 4. Approval, budget and audit dataflows (updated)

- **Approval (G3)**: gate pause creates `ActionAuthorization` (canonical descriptor of the next step)
  → approver (API JWT actor / CLI `--actor` role-checked against DB) → digest revalidation
  (`approve_step`) → `approve_authorization` (row lock, expiry, approver role/policy approvers,
  idempotency actor+operation+payload) → AuditEvent + mission transition same tx → resume.
  Resume consumes atomically at the dispatch boundary and dispatches the validated snapshot;
  revocation/expiry/single-use/replay fail closed.
- **Budget**: `authorize_dispatch`: resolve scopes (mission/workflow/agent + optional global from
  Setting `budget.global_limit_usd`) → acquire sorted PG advisory xact locks → idempotency lookup
  (key+request_hash) → sum settled+reserved+uncertain per scope → check ≤ limit → insert reservation
  + `budget_reservation_created` AuditEvent (same commit) → return. Locks released before provider
  call. After execution: `settle(actual)` (or `release` on confirmed pre-dispatch failure /
  `mark_uncertain` on ambiguous outcome) with row lock + AuditEvent same tx. Mission approval keeps
  hold (`reserved`) and settles on completion.
- **Audit**: AuditEvent events now include budget lifecycle; approval & mission transitions (G1) same
  transaction; denials recorded after rollback. Immutability/hash chain still absent (G4).

## 5. Known limitations after G3 (explicitly NOT resolved)

1. Crash recovery / lease-fencing enforcement / transactional outbox / reservation expiry reaper — **G4**.
2. Audit not tamper-evident (mutable events, no DB constraint/hash chain) — G4.
3. Direct `POST /api/v1/webmcp/run` has no budget or approval-gate authorization (documented unsupported path).
4. Direct `POST /api/v1/agents/{id}/run` has budget enforcement only (no approval gate).
5. `assistant`/`ask` LLM path has no budget reservation (explicitly excluded from G2/G3 claim).
6. No hard cap where provider worst-case cost is unbounded before dispatch (estimate-based hold;
   actual may exceed — recorded with `over_estimate`).
7. Single-tenant; not multi-tenant isolated; G3 not deployed (production `1f4ebf8`).
8. CLI identity is an asserted username over DB credentials, role verified against DB (documented trust boundary; not cryptographic authentication).
9. Capability-matched agent resolution at dispatch time is not part of the authorization digest (declared step parameters are).
10. Actions executed independently inside external runtimes beyond the Conciencia dispatch boundary are not controlled.

## 6. Static vs dynamic evidence (separated)

**Static**: `EXTERNAL_GOVERNANCE_ARCHITECTURE.md`, `HARMAN_FINDINGS_VALIDATION.md`,
`GOVERNANCE_CONTROL_MATRIX.md` (updated G2), `GOVERNANCE_EXECUTION_PATH_INVENTORY.md` (updated G2),
`BUDGET_RESERVATION_CONTRACT.md`, `BUDGET_ENFORCEMENT_PATH_MATRIX.md`.

**Dynamic** (disposable PostgreSQL 17; synthetic; mocked adapters; no production traffic):
- Original G0/G1 harness before (G1 `4516b91`): S7/S8 VIOLATION, S1–S4/S10/S11 PASS.
- Original harness before G3 (G2 `d17d8c6` worktree): S5 VIOLATION, S6 OUT_OF_SCOPE, S9 VIOLATION, rest PASS.
- Original harness after G3: **S5 PASS, S6 PASS**, S7/S8 remain PASS, S9 VIOLATION (G4), S12 negative control.
- G3 harness: **10/10 PASS** (`evidence/g3_harness_results.json`); G2 14/14 PASS; G1 controls regression PASS.
- PG tests: G3 23 passed; G2 13 passed; G1 11 passed (47 total); canonical JSON tests 24 passed;
  full app suite 483 passed / 3 skipped / 1 leadhunter e2e flake (passes in isolation).
- Migration `cp002g3a` upgrade/downgrade/upgrade validated (`MIGRATION_OK`, 47 cols / 4 indexes).
- Evidence files under `docs/external-governance-review/evidence/` (`g3_*`, `g2_*`, `g1_*`, `dynamic_*`).
Static inspection is not treated as dynamic proof. Production was not exercised dynamically.

## 7. Reproduction instructions

- Harness: disposable PG 17 (`initdb -A trust`, db `mc_gov_harness`), `$env:GOV_SRC=<repo>` +
  `$env:DATABASE_URL=...` → `python scripts/governance_harness/run_dynamic_harness.py --out r.json`
  (before: GOV_SRC worktree at pre-G3 commit), `python scripts/governance_harness/run_g3_harness.py --out g3.json`,
  `run_g2_harness.py`.
- PG tests: `GOV_TEST_DATABASE_URL=postgresql://.../mc_gov_g3test python -m pytest tests/test_governance_g1_pg.py tests/test_governance_g2_pg.py tests/test_governance_g3_pg.py -q`.
- Full suite: `python -m pytest tests -q`.
- Migration: alembic head `cp002g3a`; validated on disposable DB (upgrade/downgrade/upgrade).
Details: `GOVERNANCE_CORE_G3_TEST_REPORT.md` + evidence logs.

## 8. Proposed assessment scope

In scope: G0/G1/G2/G3 code at `23bfbe7` / `4516b91` / `58c2495` / G3 local branch; runtime
enforcement of approval, authorization binding, budget, audit controls; public claims alignment;
review of dynamic harness/design; proposed G4 sequence. Out of scope: credentials, customer data,
private infrastructure, unrelated code, model quality, commercial terms. Production comparison
read-only (`1f4ebf8`).

## 9. Disclosure and confidentiality terms (for discussion)

Confidential; no public disclosure/reuse without written permission; mutual NDA if required; no
owner/customer/infrastructure identifiers beyond this packet; deeper access needs separate written
owner approval limited to agreed scope; findings shared with the owner first; no public attribution
without consent.

## 10. S1/S2/S3 classification (proposed by Daniel) — provisional

Definitions not received; placeholder to confirm:

| Severity | Provisional view after G2 |
|---|---|
| S1 | Unauthorized approval/execution or budget oversubscription. G0 had many; G1 closed approval identity/atomicity (S3/S4); **G2 closed budget oversubscription (S7) and budget bypass (S8)**. Remaining S1 candidates: none known after G2 among tested controls. |
| S2 | Missing control needing an edge condition: approval payload binding (S5), expiry/revocation (S6), crash recovery (S9), evidence↔approval link — G3/G4. |
| S3 | Documentation/claims mismatch, hardening backlog. |

## 11. Request: original 20-test checklist

We have not received Daniel's 20-test checklist and make no alignment claim. Please share the
checklist (and L4 / S1–S3 definitions) so we can map controls/tests item by item.

## 12. Suggested questions for the reviewer

1. Are G1+G2 guarantees (atomic starts/approvals, actor-bound approvals, transactional budget
   reservations with DB locks, uncertain retention) sufficient as execution-flow controls?
2. Which remaining gaps block an "AI governance" claim: approval binding (S5), expiry/revocation
   (S6), crash recovery/fencing/outbox (G4), tamper-evident audit?
3. Is the G3 order (binding → expiry/revocation → approval_policy → evidence link → budget
   continuation) the minimal sensible path?
4. What evidence would you require before calling approval gates "governed actions"?

## 13. Handling

Confidential. No credentials or customer data provided; deeper dynamic testing requires separate
written authorization and a synthetic environment. Not shared as of 2026-12-26.
