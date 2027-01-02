# Daily Workspace Intelligence (Update 3.5, P4)

Audit: `app/services/workspace_service.workspace_home()` already exists (read-only workspace home). Rather than
creating a second home aggregator, the daily brief is a thin layer over it plus the new intelligence/scheduler data.

- Service: `workspace_intelligence.daily_brief(db, cwd)` — deterministic, no LLM/network; reusable by CLI, MCP
  (`conciencia mcp serve` tools already cover workspace_summary/doctor/recent; a `home` tool can call the same
  service) and the future Workspace Hub.
- CLI: `conciencia home [--json]`.

```
{ state {status, roots, artifacts},
  current_project,
  related_projects [ {remote, labels} ],
  recent_changes [ {rel_path, mtime, uri, ...} x5 ],
  pending {approvals, active_missions},
  diagnostics [ {root, state (READY/DEGRADED/..)} ],
  missions_active [...],
  runtimes "<overall>",
  connect {device, remote: "not_available", policies:[{label, policy}]},
  upcoming_maintenance [ {ref, kind, next_run_at} ],
  recommended_actions [ {action, source} ],
  sources [...], deterministic: true }
```

Tests: `tests/test_update35.py::test_p4_home_daily_brief_cli` (all sections present).
