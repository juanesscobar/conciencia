# Scheduler Acceptance Report (Update 3.5, P5)

Extends the local deterministic scheduler (update 3.4) with due-task execution, idempotency and recovery.

## Implemented

- `ScheduleRun.period_key` (idempotency per schedule period).
- `scheduler_service.run_due(db, now=None)`:
  - recovers runs stuck in `running` > 30 min → `status="interrupted"` (recovered count in the result);
  - runs only `enabled` and non-`paused` schedules whose `next_run_at` is due (or never run);
  - period key `"{schedule_id}:{floor(now / interval)}"` → a second run_due in the same period is skipped (`already_ran_period`), plus a concurrency guard (`concurrent_run`) for any still-running run of the schedule;
  - missed-run policy: missed periods are **not replayed**; one run covers the current period and `missed_periods_skipped` is reported;
  - each run stores stats (incremental scan stats with `new/updated/removed/reused`, `modified_detected`, `doctor_state`, summary counts; `external_calls: 0`).
- CLI: `conciencia schedule run-due [--json]`.
- `conciencia schedule install <ref>` — prints the OS-native command line only (`schtasks`, cron, launchd interval); `installed: false`, never registers a system task without explicit owner consent. Pause/resume/remove remain.

## Tests (`tests/test_update35.py`)

- `test_p5_run_due_idempotent_and_paused`: first `run_due` runs 1 (completed); second is skipped (`not_due` / `already_ran_period`); paused schedule skipped (`paused`).
- `test_p5_schedule_install_prints_only`: `installed: false` + schtasks line present.

## Governance

Deterministic local operations only (no LLM, no provider calls, no budget spend). Any future external/LLM/cost operation
must go through G1–G4 (authorization, budget reservation, outbox/leasing). G1–G4 untouched.
