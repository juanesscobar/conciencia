# GOVERNANCE_CORE_G5_VERIFICATION_PLAN.md

Conciencia Governance Core — G5 verification plan (PROPOSAL — awaits explicit approval)
2026-12-27 · Predecessor: G4 branch `governance/g4-reliable-execution` (`a43a540`)
No G5 work implemented. After G4 the project enters **functional freeze**.

## 1. Objective

Independent verification and scoped closure of G0–G4 claims before any external
assessment, sharing, remote push or deployment. No new products, architectural
subsystems or unrelated features.

## 2. Preconditions / gates

1. Explicit owner approval for G5 scope, external assessment, sharing, push or deployment.
2. G4 remains at functional freeze: only verification, documentation and
   defect fixes; no feature expansion.
3. All G0–G4 evidence preserved; any new evidence written in `evidence/g5_*`.

## 3. Verification scope (proposed)

### 3.1 Independent reproduction

- Reproduce G0–G4 harnesses and PostgreSQL suites on fresh disposable PostgreSQL
  from a clean checkout of the G4 branch; compare summaries byte-for-byte with
  committed evidence.
- Re-run the full application suite; require 0 failures (flake fixed in G4).
- Re-validate migrations `cp002g1a`→`cp002g4a` upgrade/downgrade/upgrade chain.
- RFC 8785 interop vs independent reference (Node) re-run.

### 3.2 Claim review (read-only)

- Review `GOVERNANCE_CORE_G4_IMPLEMENTATION_REPORT.md` limitations and
  `AUDIT_EVIDENCE_INTEGRITY_REPORT.md`; ensure public copy claims only verified
  properties (no tamper-proof, no universal exactly-once, no provider idempotency
  claim for real adapters).
- Verify inventory of excluded paths (`assistant`/`ask`, external runtime
  internals, non-gated mission crash auto-resume) matches code and docs.

### 3.3 Known defect / hardening candidates (only if approved)

- Tamper-evident audit: hash chain + trusted external anchor + tests (mutation,
  deletion, insertion, ordering, concurrent append) — requires explicit scope
  decision; otherwise keep documented non-claim.
- Remote status lookup client for providers that support it.
- Non-gated mission/workflow crash handling (stale `running` mission detection,
  reservation TTL reaper already implemented).
- Optional assistant/ask budget coverage decision.

### 3.4 External assessment readiness

- Prepare sanitized evidence packet (already DRAFT) for Daniel Fairbanks
  assessment; wait for owner approval before any sharing.
- Map the external 20-test checklist once received (not aligned today).

## 4. Deliverables (proposed)

1. `GOVERNANCE_CORE_G5_VERIFICATION_REPORT.md`
2. Updated `GOVERNANCE_CONTROL_MATRIX.md` / inventory / assessment packet
3. Fresh `evidence/g5_*` reproduction outputs
4. Defect/fix log (if any) with commits and re-verification evidence

## 5. Constraints

- Local only unless explicit written authorization for deployment/push/sharing.
- Synthetic data, disposable PostgreSQL, mocked providers; no paid calls or
  production traffic.
- Preserve all prior evidence; never suppress/remove failing tests.
- No tamper-proof or exactly-once claims without independent implementation and tests.

## 6. Status

**NOT STARTED.** Awaiting explicit human approval for G5 / external assessment /
sharing / remote push / deployment.
