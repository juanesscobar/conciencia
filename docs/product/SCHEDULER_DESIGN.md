# Conciencia Scheduler — Design (provider-independent, G1–G4 native)

## Goal

Scheduled local work without any LLM: periodic workspace diagnosis, index refresh, local reports, activity summaries,
deterministic missions, and (future) connector audits. **No arbitrary command execution** — each schedule maps to a
fixed internal job kind.

## Job kinds (allowlist)

| Kind | What it does | Uses |
|---|---|---|
| `workspace.diagnose` | `workspace_doctor` per selected root; writes an audit/diagnose record; reports DEGRADED items | workspace_registry |
| `workspace.rescan` | incremental `scan_root` (reuse unchanged) | workspace_registry |
| `report.local` | builds local report from `work_summary`/`workspace_summary`; saved as file/deliverable | work_service |
| `activity.summary` | local summary of missions/deliverables in the period | mission_service |
| `mission.deterministic` | runs a **deterministic** mission workflow (e.g. research-simulated) via `mission_service.run_mission` | G1–G4 |
| `connector.audit` (future) | read-only connector snapshot audit (P2 Connect) | n/a yet |

## Schedule definition (contract)

`ScheduleDefinition {id, name, kind, targets[], every (cron|interval), enabled=false, created_by, authorization_id,
budget_usd?, idempotency_window, last_run_at?, next_run_at?, lease?}`.
Creating a schedule requires an explicit `--authorize <actor>` (approver role recorded in `authorization`); until
authorized it stays `enabled=false`. `disable`/`remove` revokes it.

## OS-native scheduling (no new daemon)

A single native entry per schedule invokes `conciencia schedule run <id>`:

- **Windows**: `schtasks /Create /SC DAILY /TN "Conciencia\<name>" /TR "conciencia schedule run <id>"` (or Task XML for intervals).
- **Linux**: systemd user timer `~/.config/systemd/user/conciencia-<id>.timer` + `.service` (`OnCalendar=*:0/30` etc.).
- **macOS**: launchd plist `~/Library/LaunchAgents/com.conciencia.schedule.<id>.plist` (`StartInterval`).

Conciencia does not run its own long-lived loop for these (the existing APScheduler/LeadHunter scheduler is left
untouched). `conciencia schedule run <id>` is idempotent: if a run for the current period already exists or a valid
lease is held, it exits 0 without duplicating work.

## Governance (reuse G1–G4, no duplication)

| Control | Mechanism |
|---|---|
| Explicit authorization | schedule creation requires approver actor; `enabled=false` by default; audit event `schedule_created` / `schedule_authorized` |
| Idempotency | `idempotency_key = "schedule:{schedule_id}:{period_key}"` passed to `mission_service.run_mission(idempotency_key=…)` (G1 unique key) |
| Leases / fencing | schedule run claims a lease row `(schedule_id, period_key, lease_expires_at, fencing_token)`; expired lease can be re-claimed; fencing token checked at completion |
| Budget | deterministic missions carry `mission.budget={cost_limit}` → budget_service reservation (G2) |
| Cancellation | `conciencia schedule cancel <id>` marks cancel flag; current run stops at the next checkpoint |
| Failure recovery | missed periods are reported (`missed`), never silently replayed; lease expiry → next invocation may retry once |
| Audit | audit_events: schedule_created/authorized/disabled, run_started/run_finished/run_failed/denied |
| No arbitrary commands | `kind` must be in the allowlist; no shell strings accepted from CLI input, manifest or schedule file |

## Delivery slices (estimation)

- **S0** (2–3 d): `ScheduleDefinition` local table + `conciencia schedule add/list/enable/disable/remove` + `run <id>` executing `workspace.diagnose` and `workspace.rescan` only.
- **S1** (2–3 d): OS installer commands (`schedule install --os`), lease/idempotency/period computation, audit events.
- **S2** (2–3 d): `report.local` + `activity.summary` + `mission.deterministic` (G1–G4), budget + cancel.
- **S3** (future): connector audits, Hub visibility of schedule status.

## Non-goals

Remote command execution, cloud-side scheduling, running arbitrary project scripts, notifications beyond local output.
