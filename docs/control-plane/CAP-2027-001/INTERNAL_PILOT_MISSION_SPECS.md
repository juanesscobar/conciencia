# INTERNAL PILOT MISSION SPECS (Phase 4)

Mission CP-002 / CAP-2027-001 · DESIGN ONLY · Date: 2026-12-25

All pilots run under explicit operator approval. Recurring execution, external writes and resource
consumption require an approved schedule and budget policy. Each mission defines: objective, scope,
permissions, budget policy, execution state, persistent results, cost attribution, audit evidence.

Common contract (reuse existing mission model):

```
type: research | technical-audit | ...
runtime: openclaw
budget: {status, cost_limit, external_incremental_authorized_usd, currency}
approval_policy: {deployment: requires_approval, external_writes: requires_approval}
outcome: {results: [], evidence_ids: [], cost_attribution: {...}}
```

## 1. Cost Intelligence

- **Objective:** consolidate AI + operational spend, flag anomalies, compare budget vs actual,
  recommend optimizations.
- **Scope:** `cost_records` (LLM), proposed `spend_items` (infra, hosting, subscriptions, ads,
  consulting). Read-only provider APIs.
- **Permissions:** read-only billing APIs; no purchases; no email/messages.
- **Budget policy:** $0 external incremental; no new paid API keys.
- **State machine:** planned → running → waiting_approval → completed/failed.
- **Results:** monthly spend table by source/category with coverage badges; variance list;
  top-3 optimization recommendations.
- **Cost attribution:** mission cost = LLM calls of its own run (via telemetry plan) + 0 external.
- **Audit evidence:** source query logs (ids, timestamps, coverage), report file.
- **Success metric:** ≥ 90% of known spend sources represented or explicitly marked UNAVAILABLE;
  zero double-count rows.
- **Reuse:** `economics_service`, `costs` router, `budget_service.snapshot`.

## 2. AI Lounge Strategic Intelligence

- **Objective:** discover relevant founders, commercial opportunities, partnerships, infrastructure
  programs, relationship follow-ups.
- **Scope:** reuse CIA, ARM (when implemented), LeadHunter and existing AI Lounge artifacts;
  no scraping that violates terms.
- **Permissions:** read-only web/research; **no external outreach** without approval.
- **Budget policy:** approved research cap; no paid ads; no purchases.
- **Results:** ranked opportunity list (score, source URL, rationale), follow-up queue draft.
- **Cost attribution:** LLM cost of the research run + any paid data source (none by default).
- **Audit evidence:** sources with timestamps, saved search ids, report md.
- **Success metric:** ≥ 5 qualified opportunities with sources; 0 unverified claims.
- **Reuse:** `modules/leadhunter`, `commercial_opportunities`, `signals`.

## 3. Science & Technology Radar

- **Objective:** investigate relevant advances in AI, science, infrastructure, technology, markets;
  produce sourced intelligence briefs.
- **Scope:** bounded sources per run; citation required for every claim.
- **Permissions:** read-only web.
- **Budget policy:** $0 incremental; no paid feeds.
- **Results:** brief with items (title, date, source URL, why-it-matters, maturity).
- **Audit evidence:** source list + fetch timestamps; model/provider logged.
- **Success metric:** every item has ≥ 1 verifiable source; brief delivered to owner.
- **Reuse:** `research` mission type, `signals`, report renderer.

## 4. Weekly Workspace Review

- **Objective:** summarize project activity, completed work, costs, opportunities, blockers,
  decisions and next actions.
- **Scope:** read-only over workspace + Mission Control (missions, runs, costs, approvals, signals).
- **Permissions:** read-only; no writes.
- **Budget policy:** $0 external; runs on existing local runtime.
- **Results:** weekly brief (md + json) similar to `conciencia-workspace/scripts/workspace_brief.py`.
- **Audit evidence:** input snapshot range, script version, week id.
- **Success metric:** brief produced for the ISO week with costs and data coverage; persisted.
- **Reuse:** `workspace_brief.py` (existing, do not duplicate), `missions`/`costs` endpoints.

## Approval gate

Pilot execution can only start after the operator approves:
- the mission record (already registered as `planned` in Mission Control);
- the budget policy;
- (for AI Lounge) permission to research publicly and *not* contact anyone.
