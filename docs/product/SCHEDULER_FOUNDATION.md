# Scheduler Foundation (update 3.4) — implemented local deterministic slice

## Implemented

- Models: `schedules` (`Schedule`: name, kind, interval_minutes, enabled, paused, root_ref, last_run_at, next_run_at),
  `schedule_runs` (`ScheduleRun`: schedule_id, started_at, finished_at, status, stats JSON).
- Service `app/services/scheduler_service.py`: allowlist `KINDS = ("workspace.maintenance", "workspace.rescan", "workspace.diagnose")`;
  create (validates kind + interval ≥ 5 + root), list, find, pause, resume, remove, run, history.
- **Run semantics**: for each active root (or `root_ref`): incremental `scan_root` (reports `new/updated/removed/reused`,
  i.e. modified-file detection) and/or `workspace_doctor`; plus `workspace_summary` counts. Run stored with `stats`,
  `status`, timings. Fully deterministic: no LLM, no network, `external_calls: 0`.
- Pause blocks execution (`run` raises "paused"); resume re-enables and sets `next_run_at`; remove cancels;
  run history persisted (CLI `schedule history`).
- CLI: `conciencia schedule add [--kind] [--every MIN] [--name] [--root]`, `list`, `run <ref>`, `pause <ref>`,
  `resume <ref>`, `history`, `remove <ref>`.

## OS-native scheduling (evaluated; registration is opt-in, not performed automatically)

| OS | Wrapper for `conciencia schedule run <ref>` |
|---|---|
| Windows | `schtasks /Create /SC MINUTE /MO 60 /TN "Conciencia\<name>" /TR "C:\path\to\conciencia.exe schedule run <ref>"` |
| Linux / macOS (cron) | `*/60 * * * * /path/to/conciencia schedule run <ref> >> ~/.conciencia/scheduler.log 2>&1` |
| macOS (launchd) | `~/Library/LaunchAgents/com.conciencia.schedule.<ref>.plist` with `StartInterval` 3600 calling the same command |

Conciencia does not start a daemon; the OS scheduler invokes the CLI (idempotent per period by design of the job).
Commands with LLM, costs or side effects must route through existing G1–G4 services (budget reservation, approvals,
authorization, outbox); this slice contains none, by design ("no arbitrary remote command execution").
