# GOVERNANCE_G0_G1_G2_G3_COMPARISON.md

Conciencia Governance Core — phase comparison (local branches only).
Baselines: G0 `28242dc` · G1 `4516b91` + docs `4c98d11` · G2 `58c2495` + docs `d17d8c6` ·
G3 `governance/g3-action-authorization` (implementation + docs commits recorded in the final report) ·
Production `1f4ebf8` unchanged.

| Dimension | G0 | G1 | G2 | G3 |
|---|---|---|---|---|
| Focus | Evidence baseline + isolated harness | Atomic authorization (mission start/approval) | Transactional budget enforcement | Action authorization binding (approval → canonical action) |
| Key artifacts | harness, static baseline | CAS mission start, RBAC, row-lock approval, idempotency | `budget_service` advisory locks, micro-USD, unified dispatch, lifecycle | `ActionAuthorization`, RFC 8785 digest, single-use consume at dispatch boundary |
| Migration | — | `cp002g1a` | `cp002g2a` | `cp002g3a` (47 cols, 4 indexes) |
| Original harness | S1 PASS; S2–S5/S7–S11 VIOLATION; S6 OOS; S12 neg. control | S2, S3, S4, S10, S11 → PASS | S7, S8 → PASS; rest as G1 | **S5, S6 → PASS**; S7/S8 remain PASS; S9 VIOLATION (G4) |
| PG tests | — | 11 passed | 13 passed | **23 passed** |
| Dedicated harness | 12 scenarios | G1 checks | 14/14 PASS | **10/10 PASS** |
| Full app suite | — | (G1 baseline) | 460 passed / 2 skipped | 483 passed / 3 skipped / 1 flaky leadhunter e2e |
| C8 approval bound to payload/target | RFC | NOT IMPLEMENTED | NOT IMPLEMENTED | **ENFORCED** (digest + target + tool identity) |
| C9 expiry / revocation / single-use | RFC | NOT IMPLEMENTED | NOT IMPLEMENTED | **ENFORCED** |
| C10 execution-time revalidation | NOT IMPL | NOT IMPL | NOT IMPL | **ENFORCED** |
| C11 `Mission.approval_policy` enforced | NOT IMPL | NOT IMPL | NOT IMPL | **ENFORCED** (fail closed; requires declared gate) |
| C12 alternative-path bypass | PARTIAL | PARTIAL | budget bypass closed | budget + gate binding closed on supported paths; documented unsupported paths (`webmcp/run`, direct agent run) |
| P10 non-mission workflow resume budget gap | open | open | documented gap | **CLOSED** (hold kept / continuation reservation / settle-release) |
| C25 evidence ↔ approval link | PARTIAL | PARTIAL | PARTIAL | **ENFORCED** (authorization_id + evidence_ref in step results, audit, row) |
| S9 crash recovery / fencing / outbox | VIOLATION | VIOLATION | VIOLATION | VIOLATION — **G4 scope** |
| Tamper-evident audit | NOT IMPL | NOT IMPL | NOT IMPL | NOT IMPL (explicitly not claimed) — G4 |
| Deployment | none | none | none | none; local branch only |

## What G3 adds over G2

- **Binding**: approval now references an explicit `ActionAuthorization` with a
  canonical descriptor (target, tool identity, parameters) and SHA-256 RFC 8785 digest.
- **Lifecycle**: `proposed → waiting_approval → approved → consumed`; terminal
  `rejected | revoked | expired`; atomic single-use consumption; deterministic
  concurrent consume/revoke.
- **Execution boundary**: the actual dispatch path re-derives the digest,
  verifies binding and budget, consumes atomically and dispatches the validated
  snapshot (not mutable workflow state).
- **Policy**: `Mission.approval_policy` validated and enforced (requires a gate).
- **Evidence**: audit events transactionally consistent with state changes;
  step results / authorization / audit reference each other.
- **Budget continuation**: non-mission workflow pauses keep the hold; approval
  resumes either reusing the hold or creating a `workflow_resume` reservation and
  settles/releases based on outcome.
- **G4 preparation**: execution state, deterministic provider idempotency key,
  lease/fencing columns, unknown-outcome preservation (uncertain budget retained).

## What remains open after G3

- S9 crash recovery, worker leases/fencing enforcement, transactional outbox,
  reservation reaper, tamper-evident audit chain (G4).
- Direct `POST /api/v1/webmcp/run` lacks budget + approval boundary.
- Direct agent run has budget only (no approval gate).
- Assistant/ask path excluded from the claim.
- No control over actions executed inside external runtimes beyond dispatch.
