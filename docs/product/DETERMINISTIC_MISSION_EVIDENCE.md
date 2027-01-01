# Deterministic Mission Evidence (Update 3.6, Phase G)

## Implemented: `workspace.audit` schedule kind

`conciencia schedule add --kind workspace.audit` + `schedule run <ref>` produces a **real, deterministic** result:

- inventory (`project_inventory`: totals, by_category, by_language)
- diagnostics (per root `workspace_doctor` state)
- related groups + duplicates total (`workspace_insights`)
- recommendations (observed-based)
- **persistent deliverable**: `Deliverable` row (type=REPORT, status=FINAL, external_id = digest[:16],
  url = report file under `$CONCIENCIA_HOME/reports/workspace-audit-<ts>.json`, author_type=system)
- evidence: report JSON with sha256 digest; `cost_llm_usd: 0.0`, `simulated: false`, `deterministic: true`

No LLM, no simulated data presented as evidence. Tested in `tests/test_update36.py`
(`test_workspace_audit_schedule_produces_real_deliverable`).

## Scheduler hardening (Phase G)

- Transactional uniqueness: partial unique index `ux_schedule_runs_period_key ON schedule_runs(period_key)
  WHERE period_key IS NOT NULL` created before runs; duplicate insert → `ValueError("already_ran_period")` (tested).
- Concurrency: `run_due` skips a schedule with a still-running run (`concurrent_run`).
- Lease/recovery: runs stuck in `running` >30 min are marked `interrupted` on next `run_due`.
- Missed periods: not replayed; one run covers the current period (`missed_periods_skipped` reported).
- Pause/remove respected; `schedule install` prints OS lines only (`installed: false`).
- G1–G4 untouched; any future LLM/cost operation must go through budget + authorization + outbox.
