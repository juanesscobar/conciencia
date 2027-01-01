# PRIORITIZED IMPLEMENTATION ROADMAP + VALIDATION METRICS

Mission CP-002 / CAP-2027-001 · STOP AT APPROVAL GATE · Date: 2026-12-25

No production migration, deploy, DB write path, publication, message or paid resource is executed
by this mission. Items below require explicit approval before implementation.

## A. Roadmap (prioritized)

| # | Item | Reuse | Gap | Value | Risk | Effort | Acceptance | Depends | Rollback |
|---|---|---|---|---|---|---|---|---|---|
| P0-1 | Prod backup + staging | pg_dump | only Aug-20 backups | safety | low | S | checksum + restore drill | owner | n/a |
| P0-2 | Explain DB divergence in UI | Overview | prod 0 missions vs dev 27 | trust | low | S | "0 (registro vacío)" + coverage badge | P0-1 | flag |
| P0-3 | Alembic baseline in prod | alembic | no version table | safe migrations | low | S | `alembic_version` row | P0-1 | drop table |
| P0-4 | Cost attribution key | cost_records | no mission_id | per-mission cost | low | S | nullable FK + migration | P0-3 | downgrade |
| P1-1 | Budget guard row-lock | budget_service | process-local RLock | concurrency safety | med | M | 2-worker test no over-spend | P0-3 | sqlite/pg fallback |
| P1-2 | Uncertain state + reaper | mission_runs | no recovery | no fake completion | med | M | stuck run → uncertain | P1-1 | flag |
| P1-3 | Worker fencing/lease | mission_runs | none | prevent double write | med | M | lease test | P1-2 | flag |
| P1-4 | Approval entity/audit | workflow_runs JSON | no approver/turnaround | governance | med | M | approvals list with actor/time | P0-3 | keep JSON path |
| P2-1 | OpenClaw telemetry endpoint | adapters/openclaw.py | no session/cost link | traceable work | med | L | mission shows tokens/cost/tools | P0-3 | env flag |
| P2-2 | Economics spend_items + 1 source | economics_service | only LLM | consolidated cost | med | M | DeepSeek/Hetzner with coverage | P0-4 | new tables |
| P2-3 | UX 5-nav + coverage badges | Overview.tsx | flat nav | simpler daily use | med | M | 375px pass, routes kept | P2-2 | VITE flag |
| P3-1 | Pilot missions (4 specs) | workspace_brief, leadhunter | no pilot loop | real internal use | low | S each | first Cost Intelligence run | P1-4/P2-2 | archive |
| P3-2 | Positioning copy | site/readme | 3-pillar framing | consistency | low | S | claim-mapped copy | P2-3 | repo only |

## B. Startup / product validation metrics (Phase 7)

Wire into existing workflows (no new product):
customer discovery sessions, qualified leads, commercial pilot conversion, first successful governed
mission, weekly active organizations, retention by cohort, cost per mission, budget variance,
approval turnaround time, workflow success rate, product recurring revenue vs service revenue.

- Source of truth: Mission Control (`missions`, `mission_runs`, `approvals`, `cost_records`,
  `spend_items`) + CIA/Leadhunter opportunities.
- Never use vanity metrics; each metric shows `value / as_of / coverage`.
- Link results to the Conciencia Startup Operating Plan and Conciencia Ads recovery strategy once
  those documents are re-read in the implementation phase (not modified here).

## C. Approval gate

Awaiting operator decision on P0 items (backup, staging, alembic baseline, cost attribution).
Nothing in production is changed by this mission.

## D. Mission-state checkpoint

- Mission CP-002 registered (`planned`) in Mission Control DB, UUID `796933af-7e22-58d5-93d3-67ae5be8e354`.
- Deliverables 1–8 produced under `docs/control-plane/CAP-2027-001/`.
- Evidence: this audit + DB queries; no commits to production config; no external spend.
- Next action after approval: execute P0 in order, re-audit, then P1.
