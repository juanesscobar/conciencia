# GOVERNANCE_G0_G1_G2_G3_G4_COMPARISON.md

Conciencia Governance Core — phase comparison (local branches only).
Baselines: G0 `28242dc` · G1 `4516b91`/`4c98d11` · G2 `58c2495`/`d17d8c6` ·
G3 `a354d63`/`ae5a49c` · G4 `a43a540` (+ docs commit on
`governance/g4-reliable-execution`) · Production `1f4ebf8` unchanged.

| Dimension | G0 | G1 | G2 | G3 | G4 |
|---|---|---|---|---|---|
| Focus | Evidence baseline + harness | Atomic authorization (mission start/approval) | Transactional budget enforcement | Action authorization binding | Reliable execution & recovery |
| Key artifacts | harness, static baseline | CAS start, RBAC, row-lock approval, idempotency | `budget_service` advisory locks, micro-USD, unified dispatch, lifecycle | `ActionAuthorization`, RFC 8785 digest, single-use consume | `ExecutionIntent` outbox, leases/fencing, capability matrix, reconciliation, budget recovery |
| Migration | — | `cp002g1a` | `cp002g2a` | `cp002g3a` | `cp002g4a` (35+12 cols, 5 idx) |
| Original harness | S1 PASS; violations elsewhere | S2/S3/S4/S10/S11 PASS | S7/S8 PASS | S5/S6 PASS | **S9 PASS**; S1–S8, S10, S11 PASS; S12 neg. control |
| PG tests | — | 11 | 13 | 23 | **19** (G1–G4 total 66) |
| Dedicated harness | 12 scenarios | G1 checks | 14/14 | 10/10 | **20/20** (G4-20 not implemented/documented) |
| Full app suite | — | baseline | 460 passed / 2 skipped | 483 passed / 3 skipped / 1 flake | **484 passed / 4 skipped / 0 failed** |
| S9 crash recovery | VIOLATION | VIOLATION | VIOLATION | VIOLATION | **PASS within tested recovery scope** |
| Durable outbox/upsert | ✗ | ✗ | ✗ | ✗ (columns only) | **✓ ExecutionIntent + ExecutionAttempt** |
| Leases/fencing | ✗ | ✗ | ✗ | ✗ | **✓ claim/lease/heartbeat/fencing** |
| Provider idempotency handling | ✗ | ✗ | ✗ | deterministic key | **✓ capability matrix + same-key retry / no blind retry** |
| Reconciliation | ✗ | ✗ | uncertain status | outcome_unknown | **✓ authorized reconcile with evidence** |
| Budget recovery | ✗ | ✗ | lifecycle | unknown retains uncertain | **✓ linked to intent; reaper only idle reserved; never uncertain** |
| Direct webmcp/agent paths | exposed | exposed | budget on agent only | documented exclusion | **governed (policy-authorized + outbox) / blockable via setting** |
| Tamper-evident audit | ✗ | ✗ | ✗ | ✗ | **NOT implemented — documented non-claim** |
| Deployment | none | none | none | none | none (local branch) |

## What G4 adds over G3

- Durable execution intent created atomically with authorization consumption
  (no consumed authorization without a durable intent).
- Claiming with `FOR UPDATE SKIP LOCKED`, monotonic fencing tokens, lease
  ownership/expiration, conditional heartbeat/state updates; stale workers
  cannot overwrite authoritative state.
- Explicit recovery states (`queued, claimed, dispatching, executed,
  failed_confirmed, uncertain, reconciling, verified`) and reconciliation by
  authorized actors with persistent audit/evidence.
- Provider idempotency capability matrix; same key preserved on authorized
  retry; non-idempotent/unknown ambiguous outcomes never retried automatically.
- Budget recovery linked to execution state: settle once, release confirmed
  pre-dispatch failure, retain uncertain; reaper only releases idle reserved
  reservations past TTL (never uncertain, never linked to intents/gates).
- Governed direct WebMCP/agent paths (policy-authorized authorization + outbox),
  blockable via `governance.direct_execution_policy=blocked`.
- Referential linkage `ActionAuthorization → ExecutionIntent → ExecutionAttempt →
  evidence`.
- Root-cause fix of the recurring LeadHunter execution test flake (session
  isolation + worker lifecycle), full suite stable 484 passed / 0 failed.

## What remains open / non-claims after G4

- Tamper-evident audit chain / trusted anchor (not implemented; documented).
- Non-gated synchronous mission/workflow steps have no durable intent; crash
  there leaves mission `running` + idle reservation (reaper TTL) — no auto-resume.
- Remote status lookup capability class reserved, no client implemented.
- Real provider idempotency not verified (only mock provider in isolated tests).
- `assistant`/`ask` path excluded.
- Capability-matched agent resolution not in digest (G3 limitation).
- External side effects inside agent runtimes beyond dispatch boundary.
- No deployment/push/sharing.
