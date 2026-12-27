# GOVERNANCE_CORE_G4_IMPLEMENTATION_PLAN.md

Conciencia Governance Core — G4 implementation plan (PROPOSAL — awaits explicit approval)
2026-12-27 · Predecessor: G3 branch `governance/g3-action-authorization` (local)
No G4 work implemented. No deployment, push, sharing or production migration authorized.

## 1. Objective

Close the remaining reliability/auditability gaps after G3:

- **S9** — budget/reservation crash recovery and oversubscription under failure.
- Transactional outbox for durable dispatch intent.
- Worker leases + fencing tokens for exactly-once effect coordination.
- Uncertain / reconciling execution states with an operator reconciliation path.
- Reservation expiry reaper (never auto-release uncertain).
- Tamper-evident audit chain (hash chaining + verification) if claimed.
- Direct `webmcp/run` boundary (budget + optional authorization).
- Optional: assistant/ask budget coverage.

## 2. Open findings carried from G0–G3 (G4 scope)

| Finding | Status at G3 | Target |
|---|---|---|
| S9 crash recovery / worker crash mid-dispatch | VIOLATION | G4 |
| C18 reservation expiry / reaper | PARTIAL (no expiry) | G4 |
| C21/C23 tamper-evident audit / evidence FK | PARTIAL | G4 |
| P5 outbox / fencing / lease enforcement | columns only | G4 |
| Direct `POST /api/v1/webmcp/run` | no budget/no authz | G4 candidate |
| Assistant/ask path | excluded | G4 decision |
| Capability-matched agent not digest-bound | documented | G4 candidate |

## 3. Work items (REUSE → INTEGRATE → EXTEND → BUILD)

### G4.1 — Transactional outbox + leases/fencing (EXTEND)

- Reuse: `ActionAuthorization` execution-state fields (`lease_owner`,
  `lease_expires_at`, `fencing_token`, `provider_idempotency_key`).
- Add outbox table (`dispatch_outbox`: id, authorization_id, payload snapshot,
  state pending/claimed/dispatched/acked, attempt count, lease owner, fencing
  token, created/claimed/acked timestamps).
- Worker claims with lease + fencing token; stale lease owner cannot commit
  (fencing check). Authorization consumption and outbox insert in the same
  transaction.
- Acceptance: crash mid-dispatch leaves `outcome_unknown` + reservation
  `uncertain`; recovery never double-executes; stale follower fenced.

### G4.2 — Reservation expiry reaper (EXTEND)

- Reuse: `BudgetReservation.status`, `created_at`, `meta`.
- Reaper releases only `reserved` rows past a TTL with no dispatch attempt;
  never auto-releases `uncertain` (requires explicit reconciliation).
- Audit `budget_reservation_expired`.
- Acceptance: expired idle reservations do not block budget; uncertain
  preserved.

### G4.3 — Reconciliation workflow (BUILD/INTEGRATE)

- Operator action to resolve `outcome_unknown`: mark settled with evidence or
  release with reason; audit trail.
- Acceptance: uncertain reservation cannot be released implicitly; explicit
  resolution requires approver authority.

### G4.4 — Tamper-evident audit chain (BUILD, only if claimed)

- Append hash chain (`prev_hash`, `event_hash`) with verification command;
  document threat model (DB-write attacker). If not built, keep the explicit
  "not tamper-evident" claim.

### G4.5 — Address unsupported paths (INTEGRATE/decision)

- `POST /api/v1/webmcp/run`: require budget reservation + optional
  ActionAuthorization; or explicitly deprecate/document.
- Assistant/ask: decide budget coverage or keep exclusion.
- Capability-matched agent: bind resolved agent identity at authorization time
  or document residual risk.

## 4. Order and gates

1. Owner approves G4 scope and policy decisions (outbox semantics, lease TTL,
   reaper TTL, reconciliation authority, audit-chain claim).
2. G4.1 → G4.2 → G4.3 → G4.4/G4.5, each with disposable-PG tests + harness.
3. Re-run original harness + G2/G3 harnesses; expectation: S9 → PASS,
   everything else unchanged.
4. Deployment/push/share remain unauthorized until explicit approval.

## 5. Constraints

- Synthetic data + disposable PostgreSQL; no paid calls or production traffic.
- Additive, reversible migrations validated upgrade/downgrade/upgrade.
- Preserve G0–G3 evidence; no edits to prior result files.
- Do not claim G4 capabilities in public copy before they are implemented and verified.
- G4 is **not** implemented by this plan — explicit approval required.
