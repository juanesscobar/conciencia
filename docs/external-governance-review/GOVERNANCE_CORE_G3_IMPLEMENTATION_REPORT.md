# GOVERNANCE_CORE_G3_IMPLEMENTATION_REPORT.md

Conciencia Governance Core — **G3 Action Authorization Binding**
2026-12-26/27 · Branch: `governance/g3-action-authorization` (local only)
Predecessors: G0 `28242dc` · G1 `4516b91`/`4c98d11` · G2 `58c2495`/`d17d8c6` · Production `1f4ebf8` (unchanged)

Status: **implemented and tested locally**. No deployment, remote push,
publication, external sharing or production migration was performed.
**Local G3 readiness: GO** (see §9).

## 1. Objective and scope

Close the approval → execution binding gap left by G1/G2:

- S5 — approval bound to the canonical action (parameters + target + tool identity);
- S6 — expiration, revocation, single-use consumption;
- execution-boundary revalidation and atomic consumption;
- `Mission.approval_policy` enforcement;
- evidence/audit linkage to authorization;
- non-mission workflow approval-resumption budget coverage (P10).

Out of scope (G4): crash recovery, outbox, leases/fencing enforcement, reservation
reaper, tamper-evident audit chain. Documented non-claims: direct `webmcp/run`,
direct agent run (budget only, no approval gate), assistant/ask path, external
runtime internals.

## 2. Changed files

### New

| File | Purpose |
|---|---|
| `backend/app/services/canonical_json.py` | RFC 8785 (JCS) canonicalization + SHA-256 digest; strict rejection of invalid/ambiguous inputs |
| `backend/app/models/action_authorization.py` | `ActionAuthorization` model (47 columns, statuses, execution state, G4-prep fields) |
| `backend/app/services/authorization_service.py` | propose / approve / reject / revoke / expire / consume / dispatch attempt+outcome; audit; row-lock atomicity |
| `backend/app/routers/authorizations.py` | `GET /api/v1/authorizations`, `GET /{id}`, `POST /{id}/revoke` |
| `backend/alembic/versions/cp002g3a_action_authorization.py` | Additive migration `cp002g3a` (revises `cp002g2a`) |
| `backend/tests/test_canonical_json.py` | RFC 8785 vectors + invalid input rejection |
| `backend/tests/test_governance_g3_pg.py` | 23 PG tests covering the G3 scenario list |
| `scripts/governance_harness/run_g3_harness.py` | G3 harness (10 scenarios) |
| `docs/external-governance-review/ACTION_AUTHORIZATION_CONTRACT.md` | Contract |
| `docs/external-governance-review/ACTION_AUTHORIZATION_STATE_MACHINE.md` | State machine |
| `docs/external-governance-review/ACTION_BINDING_THREAT_MODEL.md` | Threat model |
| `docs/external-governance-review/AUTHORIZATION_ENFORCEMENT_PATH_MATRIX.md` | Path coverage matrix |
| `docs/external-governance-review/GOVERNANCE_CORE_G3_IMPLEMENTATION_REPORT.md` | This report |
| `docs/external-governance-review/GOVERNANCE_CORE_G3_TEST_REPORT.md` | Test report |
| `docs/external-governance-review/GOVERNANCE_G0_G1_G2_G3_COMPARISON.md` | Comparison |
| `docs/external-governance-review/GOVERNANCE_CORE_G4_IMPLEMENTATION_PLAN.md` | G4 plan (proposal) |

### Modified

| File | Change |
|---|---|
| `backend/app/models/__init__.py` | register `ActionAuthorization` |
| `backend/app/services/workflow_engine.py` | gate pause proposes authorization bound to next step; approve revalidates digest and approves/rejects authorization; resume consumes atomically and dispatches deep-copied snapshot; dispatch attempt/outcome; non-mission continuation reservation; reject releases reservation |
| `backend/app/services/mission_service.py` | `approval_policy` validation + gate requirement (fail closed); pass actor/mission ids/reservation/policy to engine; ambiguous failure → `mark_uncertain` (run and approve paths) |
| `backend/app/services/approval_service.py` | `revoke_gate()`: revoke authorization + cancel run + audit |
| `backend/app/routers/workflows.py` | run: keep reservation held while paused, pass actor/reservation, settle/release/uncertain on final status; approve: map authorization errors (403/409/402/400); new `POST /runs/{id}/revoke` |
| `backend/app/main.py` | register authorizations router |
| `scripts/governance_harness/run_dynamic_harness.py` | S5 tolerates a controlled rejection; S6 detects G3 authorization support and tests expiry+revocation (still returns OUT_OF_SCOPE on pre-G3 code) |

### Evidence files (new)

- `docs/external-governance-review/evidence/g3_full_harness_before.json` (G2 code `d17d8c6`, worktree)
- `docs/external-governance-review/evidence/g3_full_harness_after.json` (G3 branch)
- `docs/external-governance-review/evidence/g3_harness_results.json` (G3 harness 10/10)
- `docs/external-governance-review/evidence/g3_pg_tests.txt` (23 passed)
- `docs/external-governance-review/evidence/g3_regression_pg.txt` (G1+G2+G3: 47 passed)
- `docs/external-governance-review/evidence/g3_full_suite.txt` (483 passed / 3 skipped / 1 flaky)
- `docs/external-governance-review/evidence/g3_canonical_and_leadhunter_isolation.txt` (39 passed: canonical + leadhunter e2e isolated)
- `docs/external-governance-review/evidence/g3_migration_check.txt` (`MIGRATION_OK`)
- `docs/external-governance-review/evidence/g3_harness_run.log`

## 3. P0 preflight findings (investigated and disposition)

| Finding | Evidence | Disposition |
|---|---|---|
| Non-mission workflow resumption after approval lacked budget reservation: `workflows.run_wf` settled the reservation immediately after `execute_workflow` returned (even when `paused`), and `approve_gate` → `approve_step` → `execute_workflow` resumed with no reservation | code read at `d17d8c6` (`routers/workflows.py` settle after run; `workflow_engine.approve_step` resume) | **Closed**: hold kept while paused; resume reuses active reservation or creates `workflow_resume` reservation (estimate remaining `max_cost`); settle/release/uncertain by outcome; reject releases. Tests `test_15/15b/15c`, harness G3-9. |
| Protected action bypassing authorization boundary | workflow_engine is the only gate-bound dispatch; `POST /api/v1/webmcp/run` (no budget/gate), `POST /api/v1/agents/{id}/run` (G2 budget only, no approval gate), assistant/ask excluded | Documented in `AUTHORIZATION_ENFORCEMENT_PATH_MATRIX.md`; not claimed as covered. No new bypass introduced: every new gate creates an authorization; a gate bound to a step without an authorization record fails closed. |
| Approval idempotency binding to actor, operation, payload | `approval_service`/`workflow_engine` G1 check was actor+decision+step key; G3 adds `approval_request_hash = sha256(approval|auth_id|actor_id|role|decision|payload_digest)` plus unique key check across authorizations | Enforced in `approve_authorization` / `reject_authorization`; conflicts fail closed. |
| CLI username assertion vs authenticated identity | `approval_service.actor_from_username` resolves an active DB user; role verified against DB; API uses JWT subject | CLI documented as trusted local operator interface only; no authenticated end-user identity is claimed from the username assertion. |
| `approval_policy` persisted without enforcement | `Mission.approval_policy` was stored but unused | **Enforced**: validated fail-closed; `require_approval`/`approvers` require a declared approval gate; policy snapshot stored in authorization (`policy_snapshot`, `approvers` allow-list). |
| `Execution-path inventory` / RFC gap | No dedicated ActionAuthorization model existed; S5/S6 open | Implemented per contract; see §4. |

## 4. Implementation summary

### P1 — domain contract
`ActionAuthorization` binds unique id, schema version, mission/mission run/workflow/run/step
context, requesting actor, approving actor + authority, action type + tool identity,
target resource, canonical parameters, budget reservation or spending ceiling,
policy version/snapshot, creation/approval/expiration timestamps.
Digest: RFC 8785 JCS canonical JSON → SHA-256 (`canonical_json.py`). RFC 8785 test
vector and UTF-16 key ordering verified.

### P2 — lifecycle
`proposed → waiting_approval → approved → consumed`; terminal `rejected | revoked | expired`.
Atomic transitions with row lock; idempotent approval/rejection bound to actor+operation+payload;
explicit expiry and revocation; single-winner concurrent consume; concurrent revoke/consume
deterministic; state-conflation avoided (`execution_state` separate). Revocation boundary
documented: commit of `consume_authorization` / dispatch attempt.

### P3 — execution boundary
`workflow_engine.execute_workflow` before running a bound step:
load authoritative authorization → actor/authority → lifecycle+expiry → recompute digest
from actual dispatch payload → target/tool/action type → budget reservation/ceiling →
atomic consume → dispatch `deepcopy` snapshot parameters. Storage errors fail closed
(`authorization_unavailable`). Locks held only for the short state transaction.
Retries cannot reuse consumed authorization (`record_dispatch_attempt` rejects a second
attempt).

### P4 — policy + evidence
`approval_policy` validation and gate requirement; audit events for proposed, approved,
rejected, expired, revoked, consumed, digest mismatch, authority failure, budget invalid,
execution attempted, execution outcome — all written in the same transaction as the state
change. Explicit references: step results (`authorization_id`, `authorization_digest`,
`authorization_execution_state`, `evidence_ref`), authorization row (`evidence_ref`,
`provider_idempotency_key`, `dispatch_outcome`). No tamper-evident claim.

### P5 — G4 compatibility
Prepared columns/interfaces: `execution_state` (`not_attempted | dispatched | outcome_known |
outcome_unknown`), `dispatch_attempted_at`, `provider_idempotency_key` (deterministic
`authz-<sha256(id:digest)[:40]>`), `lease_owner`, `lease_expires_at`, `fencing_token`,
`dispatch_outcome`. Unknown outcome preserves uncertainty and marks the budget reservation
`uncertain` (no auto-retry/release). Full outbox/lease/fencing/crash-recovery not implemented.

## 5. Migration

`cp002g3a_action_authorization.py`: creates `action_authorizations` (47 columns, 4 indexes,
FK mission_id → missions.id). Purely additive.
Validated on disposable PostgreSQL 17.4 (`mc_gov_g3mig`):
stamp `cp002g2a` → upgrade head (`cp002g3a`, 47 cols, 4 indexes) → downgrade `cp002g2a`
(0 cols) → upgrade head (47 cols, 4 indexes) → `MIGRATION_OK`.

## 6. Commands (reproducible)

```powershell
# disposable PostgreSQL (tmp/gov-harness/pgdata, port 55433)
$env:DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_harness"
$env:GOV_TEST_DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_g3test"
# G3 harness
python -u scripts\governance_harness\run_g3_harness.py --out docs\external-governance-review\evidence\g3_harness_results.json
# original harness (after)
$env:GOV_SRC="...\mission-control"
python -u scripts\governance_harness\run_dynamic_harness.py --out docs\external-governance-review\evidence\g3_full_harness_after.json
# PG tests
python -m pytest tests\test_governance_g1_pg.py tests\test_governance_g2_pg.py tests\test_governance_g3_pg.py -q
# canonical tests (no PG)
python -m pytest tests\test_canonical_json.py -q
# migration validation
$env:DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_g3mig"
python tmp\_g3_migration_check.py   # MIGRATION_OK
```

## 7. Known limitations

- Direct `POST /api/v1/webmcp/run` has no budget or approval-gate authorization.
- Direct `POST /api/v1/agents/{id}/run` has G2 budget enforcement only (no approval gate).
- Capability-matched agent resolution at dispatch time is not part of the digest (declared step parameters are).
- Parallel block children are bound through the block descriptor; each child is not separately authorized.
- `approval_policy` does not auto-insert gates (requires an explicit `approval: true` gate).
- Lease/fencing fields are recorded but not enforced (G4).
- Audit is append-only by convention, not tamper-evident (G4).
- Assistant/ask path excluded from the claim.
- Interaction with external agent runtimes beyond dispatch is not controlled.

## 8. Rollback considerations

- Code rollback: revert the G3 branch commit(s); the migration downgrade
  (`alembic downgrade cp002g2a`) drops `action_authorizations`. Downgrade while
  paused gates exist loses pending authorizations — bound steps would then fail
  closed until re-approved (expected).
- Legacy paused runs without `authorization_id` in their gate entry: not
  retroactively bound (pre-G3 gates); new gates always carry an authorization.
- No production schema change was applied; rollback is local only.

## 9. Readiness

**GO for G3 local readiness.** S5 PASS, S6 PASS, all previously passing G1/G2
controls remain PASS (G1+G2+G3 PG 47 passed; harness before/after), single-use
atomic consumption verified, exact validated snapshot dispatch verified, audit
and evidence references persist and are consistent, additive migration validated
upgrade/downgrade/upgrade. S9 (crash recovery / fencing / outbox) remains G4.

Waiting for explicit human approval before G4 implementation, external sharing,
remote push or deployment.
