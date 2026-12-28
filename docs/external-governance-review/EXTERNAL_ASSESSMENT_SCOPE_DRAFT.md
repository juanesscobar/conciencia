# EXTERNAL_ASSESSMENT_SCOPE_DRAFT.md

Draft scope for an independent external governance assessment by **Daniel Fairbanks**.
Status: DRAFT — not sent, not shared. Sharing requires explicit owner approval.

## 1. Objective

Independently assess whether the Conciencia AI Control Plane's governance controls are real,
sufficient and honestly described: human approval gates, budget/cost controls, audit/evidence
integrity, and mission execution authorization. The assessment should validate or refute the
technical findings attributed to Harman Rathi (AegisCBT) against the stabilization release and
production deployment, and not rely on the public branch `v2-refactor`.

## 2. Baselines offered to the reviewer

| Baseline | Commit | Notes |
|---|---|---|
| Public branch | `v2-refactor` @ `383ac44` | Oldest of the three; lacks `budget_service` and `approval_service` |
| Stabilization commit | `23bfbe7` (branch `stabilization/ai-lounge-v1.1`) | Primary review target |
| Production deployment | repo `1f4ebf8`, image `sha256:29913824…` | Read-only inspection only; approval source-of-truth service absent; schema has additive `cp002econ01` columns not used by the running app |

## 3. In scope

- Mission lifecycle & concurrency (`mission_service.py`, routers, CLI).
- Approval gates, pending-gate source of truth, approval consumption (`approval_service.py`,
  `workflow_engine.approve_step`).
- Approval-to-execution binding and the proposed `ActionAuthorization` RFC.
- Budget reservation lifecycle and concurrency (`budget_service.py`), cost accounting
  (`llm_harness.cost_tracker`, `cost_records`), alternate dispatch paths.
- Audit/evidence: `workflow_runs.events`, `step_results`, `AuditEvent`, signals/evidence, system logs.
- Public claims alignment: `conciencia.software/plataforma`, `labs.conciencia.software`, README,
  AI Lounge launch assets.

## 4. Out of scope

- Writing fixes, migrations or production changes during the assessment.
- Customer data, credentials, private infrastructure details, commercial contracts.
- The unrelated `conciencia-workspace` governance protocol repository (can be offered separately
  if desired, with its own sanitized summary).
- Provider/LLM quality, model evaluations, billing reconciliation accuracy beyond what code shows.

## 5. Evidence packet & access rules

- Reviewer receives `SANITIZED_REVIEW_PACKET.md` plus the code references in the control matrix.
- No credentials, no hostnames/IPs, no customer data, no production database access.
- A read-only code review session can be arranged on a sanitized export; the owner must approve
  any resulting disclosure.
- Any dynamic/concurrency tests would be proposed first; execution only with owner approval, on
  synthetic data, against an isolated environment (no paid provider calls).

## 6. Method requested

1. Code-level review of the controls in `GOVERNANCE_CONTROL_MATRIX.md` against the baselines.
2. Reproduce/refute the findings in `HARMAN_FINDINGS_VALIDATION.md` (read-only reasoning), and
   review the proposed forced-violation tests.
3. Assess whether public claims require qualification.
4. Deliver a short independent report with severity, evidence, and recommended minimal hardening
   sequence (REUSE → INTEGRATE → EXTEND → BUILD).

## 7. Proposed schedule (owner approval pending)

- Day 0: scope confirmation + packet delivery.
- Day 1–3: repository/evidence review (async).
- Day 4: 60–90 min findings call.
- Day 5: written assessment delivered.

## 8. Deliverables expected from the reviewer

- Independent findings list with severity and baseline applicability.
- Control-by-control verdict (adequate / partial / inadequate / not implemented).
- Plain-language statement of residual risk and what must be fixed before production governance
  claims are made.
- Optional: prioritized hardening list.

## 9. Confidentiality

- Mutual NDA/confidentiality if the owner requires it.
- Materials are confidential; no public disclosure or reuse without written permission.
- Evidence includes no secrets, no customer data, no private infrastructure identifiers.

## 10. Status

Not shared. Waiting for owner approval to (a) finalize scope, (b) choose sharing date/venue,
(c) approve the sanitized packet and (d) authorize any contact with Daniel Fairbanks.
