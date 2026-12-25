# CONTROL PLANE UX PROPOSAL (Phase 5 — information architecture)

Mission CP-002 / CAP-2027-001 · PROPOSAL ONLY · Date: 2026-12-25

## 1. Today's surface

- `frontend/src/pages/Overview.tsx`: 6 KPI cards (health, active missions, pending approvals, agents
  executing, failures/blocks, total cost), recent missions table, latest context pack.
  Cost card reads `/api/v1/costs/summary` → `total_usd`, `week_usd`, `records`.
- Navigation (see `Layout.tsx`) still exposes the full module list; no progressive disclosure.
- Overview already uses `UNKNOWN` placeholders for some errors — keep and extend that behavior.

## 2. Proposed primary navigation (5 items)

1. **Overview** — what needs attention, current mission activity, pending approvals, consolidated
   costs + data coverage, recent results, latest intelligence brief.
2. **Missions** — registry, run state, detail with runs/economics/approvals/evidence.
3. **Intelligence** — CIA/ARM/LeadHunter signals and briefs (read-only first).
4. **Costs** — LLM records, external spend sources, coverage, budget vs actual.
5. **Control** — agents, policies, harnesses, workflows, settings, audit, integrations.

Existing routes remain reachable via "Advanced" (progressive disclosure). Keep mobile
responsiveness; keep CLI access unchanged.

## 3. Honest data states (mandatory)

Every metric returns one of: `VALUE`, `0 (real)`, `UNKNOWN (not queried)`, `STALE (as_of aged)`,
`UNAVAILABLE (source down)`. The UI must render `UNKNOWN/STALE/UNAVAILABLE` distinctly — never
`0`. Coverage badges: `source · status · last_sync`.

## 4. Overview priority order

1. Needs attention (blocked, failed, high-priority approvals).
2. Current mission activity (running/waiting_approval).
3. Pending approvals (from `approval_service.pending_gates`, single source of truth).
4. Consolidated costs + coverage (LLM actual, external sources status).
5. Recent results/deliverables.
6. Latest intelligence briefing.

## 5. Cost card fix (design)

Replace the single `COSTO_TOTAL` number with:
- `LLM (records)` sourced from `/costs/summary`,
- `External spend` + coverage (once `spend_items` exists),
- explicit `data coverage: partial / stale / unknown`.
If prod has 0 missions, the UI already says "UNKNOWN: sin misiones registradas" — change to
explicit `0 misiones (registro vacío)` + a link "explicar divergencia" to the audit.

## 6. Reuse / gap / value / risk / effort / acceptance

- **Reuse:** `Overview.tsx`, `api.ts` hooks, existing routes.
- **Gap:** flat nav, single cost number, no coverage state.
- **Value:** founder opens one screen and knows what needs action and how trustworthy the numbers are.
- **Risk:** regressions on mobile routes; hide-by-default could confuse → keep Advanced visible.
- **Effort:** M (nav refactor + coverage badges + cost card).
- **Acceptance:** 5 primary nav items; every unknown/stale number visibly labeled; all old routes
  reachable; mobile 375px screenshot pass; no fabricated demo activity.
- **Dependencies:** costs coverage API from Economics blueprint.
- **Rollback:** feature flag `VITE_SIMPLE_NAV=0` restores old nav; routes unchanged.
