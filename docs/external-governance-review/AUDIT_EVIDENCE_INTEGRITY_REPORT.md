# AUDIT_EVIDENCE_INTEGRITY_REPORT.md

Conciencia Governance Core — G4 · branch `governance/g4-reliable-execution`
2026-12-27

## 1. What is implemented (G4)

- **Transactional audit consistency**: every execution/authorization state
  transition writes its `AuditEvent` in the same database transaction
  (`commit=False` then single `db.commit()`). A rollback leaves no misleading
  audit row. Verified by `test_15_audit_transaction_rollback` and harness G4-15.
- **ActionAuthorization → ExecutionIntent → ExecutionAttempt linkage**:
  - `execution_intents.authorization_id` + `authorization_digest`
  - `execution_attempts.intent_id` + `fencing_token` + `provider_idempotency_key`
  - step results carry `authorization_id`, `execution_intent_id`,
    `authorization_digest`, `evidence_ref`
  - authorization row carries `evidence_ref`, `provider_idempotency_key`,
    `dispatch_outcome`; intent carries `evidence_ref`, `correlation_id`.
  Verified by `test_16_authorization_execution_evidence_linkage` and harness G4-16.
- **Execution audit events** (all transactional): `execution_intent_claimed`,
  `execution_intent_dispatching`, `execution_intent_outcome`,
  `execution_reconciled`, `execution_intent_lease_expired_requeued`,
  `execution_intent_lease_expired_reconciling`,
  `execution_intent_recovery_requeued`, `execution_authority_failed`,
  `authorization_execution_attempted`, `authorization_execution_outcome`.
- **Existing G1–G3 audit events** preserved (approval, budget, authorization,
  mission transitions).

## 2. Tamper-evident audit chain: NOT implemented (explicit)

G4 did **not** implement a hash chain or any tamper-evident audit mechanism.

Rationale (per prompt allowance "only if it can be integrated without a parallel
audit architecture"):
- A hash chain bolted onto `audit_events` without an independently trusted
  checkpoint (external anchor/signature/WORM destination) cannot withstand a
  privileged database administrator rewriting the entire history.
- Existing AuditEvent writes happen in many transactions; introducing a shared
  chain-head lock would couple unrelated transactions and add deadlock risk
  without a trusted anchor delivering real protection.
- Building a separate audit store/anchor would be a parallel audit architecture
  and is out of G4 scope.

### Threat model / limitations (documented)

| Threat | Current state | Consequence |
|---|---|---|
| Application-level modification/deletion of audit rows | No DB trigger/constraint/hash; app code only appends by convention | A compromised app with DB credentials can alter history |
| Privileged DBA rewriting history | No trusted checkpoint/signature | Undetectable from the DB alone |
| Concurrent append ordering | Timestamp ordering; no chain sequence | Ordering not cryptographically attested |
| Insertion of forged rows | No signature/anchor | Cannot be detected from the DB alone |
| Rollback of a state change | Same-transaction audit (G1–G4) | State and audit roll back together (consistent, not tamper-proof) |

**Trusted anchors:** none implemented. The only integrity properties claimed are:
- append-only *by application convention*,
- transactional consistency between state changes and their audit rows,
- referential linkage between authorization, execution intent, attempts and
  evidence.

**Not claimed:** tamper-proof auditing, tamper-evident auditing, immutability at
the database level.

## 3. Recommended future work (G5+ / explicit decision)

- Hash chain (`prev_hash`, `event_hash`) with a verification command and a
  documented trusted anchor/key held outside the DB (or WORM/append-only sink).
- DB-level permission separation and/or audit export for external retention.
- Tests (only if implemented): mutation, deletion, insertion, ordering and
  concurrent append behavior.
- Until then, public claims must state audit is append-only by convention and
  transactionally consistent, not tamper-evident.
