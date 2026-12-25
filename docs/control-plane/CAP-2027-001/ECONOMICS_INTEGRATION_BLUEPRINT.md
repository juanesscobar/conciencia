# ECONOMICS INTEGRATION BLUEPRINT (Phase 3 — FinOps)

Mission CP-002 / CAP-2027-001 · Status: DESIGN ONLY (no code, no spend) · Date: 2026-12-25

## 1. What exists today

- `cost_records` (LLM-call granular): `timestamp, provider, model, prompt_tokens, completion_tokens,
  total_tokens, cost_usd, meta`. **No mission_id / project_id** — attribution is impossible.
  - Dev: 143 rows / USD 0.9942 (Aug–Sep 2026). Prod: 8 rows / USD 0.0123 (DeepSeek only).
- `mission_runs.cost_usd` (json `{llm, tools, total}`) + `economics_service` aggregation
  (`GET /api/v1/economics`, per-mission economics, `POST /external-cost`).
- `budget_reservations` (estimated vs actual) — 0 rows in dev/prod.
- No infra, subscription, ads or consulting spend anywhere in the model.

## 2. Target model — FOCUS-inspired, additive

Reuse `cost_records` for LLM call detail (do not duplicate). Add a separate **spend ledger** for
non-call costs:

`spend_items` (proposed, additive):
`id, source, category, project_id, mission_id, period_start, period_end, currency, amount,
kind (ACTUAL|ESTIMATE|BUDGET|RESERVED|CREDIT|INVOICE|PAYMENT), reconciled (bool), sync_status
(SYNCED|PARTIAL|STALE|UNVERIFIED), coverage_note, external_ref, meta, created_at, updated_at`

Categories: `llm_api`, `cloud_infra`, `hosting_domain`, `software_subscription`, `ads`,
`consulting_service`, `project_resource`.

Normalisation (light FOCUS mapping, no enterprise machinery):
- ChargePeriodStart/End ↔ `period_start/period_end`
- BilledCost ↔ `amount` (ACTUAL)
- ServiceName ↔ `source`/`category`
- ResourceId/Project ↔ `project_id`
- Currency from source; store original currency + `amount_usd` computed at sync with rate+date.

## 3. Sources (read-only first)

| Source | Method | Category | Notes |
|---|---|---|---|
| DeepSeek | official billing/usage API or export | llm_api | cross-check `cost_records` sum |
| Hetzner | Cloud API / invoice export | cloud_infra / hosting_domain | 46.62.196.151 + related servers |
| Nebius | billing export/API | llm_api / cloud_infra | token factory usage |
| Crusoe | invoice/export | cloud_infra | if active |
| Meta Ads | official read-only insights + billing | ads | do not activate ads |
| Manual entry | UI form (later) | consulting_service / subscriptions | owner-only |

Rules: read-only API keys only; no write scope; no ad activation; no purchases.

## 4. Distinctions enforced in the API

Actual charges ≠ estimates ≠ approved budget ≠ reserved commitments ≠ available balance ≠ credits ≠
invoices/payments ≠ reconciled/unreconciled. The API returns these as separate fields and never
sums estimates into "total spend" without a `kind` filter.

## 5. Coverage & honest zero

Every economics response carries:
`{ as_of, sources: [{source, status: SYNCED|STALE|UNAVAILABLE, last_sync, coverage}], currency }`
If a source was not queried, return `null` with `status: UNAVAILABLE`, never `0`.

## 6. Prevent double counting

- `cost_records` = call-level only. Provider invoices are `spend_items` with `kind=INVOICE` and
  `external_ref`; reconciliation view compares `sum(cost_records)` vs invoice, flags variance.
- Import batch id on every row (`meta.import_batch`) for idempotency and rollback.

## 7. Reuse / gap / value / risk / effort / acceptance

- **Reuse:** `economics_service`, `CostRecord`, `MissionRun.cost_usd`, `budget_reservations`.
- **Gap:** no attribution key, no non-LLM sources, no currency/period/coverage fields.
- **Value:** one honest consolidated spend view per project/mission; variance vs budget.
- **Risk:** double counting, stale/unavailable sources presented as zero.
- **Effort:** M (2–3 phases: schema + one source adapter + UI coverage card).
- **Acceptance:** a project's month shows LLM actual vs invoice vs budget with coverage badges;
  querying without credentials returns UNKNOWN, not 0.
- **Dependencies:** R3 migration (nullable mission_id) on `cost_records`; R1 prod backup.
- **Rollback:** new tables/columns only; drop new adapter/endpoint.

## 8. Explicitly out of scope

General accounting ERP, payments, invoicing issuance, wallet balances (Wallets product owns that),
and any automatic purchasing.
