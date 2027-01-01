# OPENCLAW ↔ MISSION CONTROL INTEGRATION PLAN (Phase 2)

Mission CP-002 / CAP-2027-001 · DESIGN ONLY · Date: 2026-12-25

## 1. Current state (evidence)

- `backend/app/adapters/openclaw.py`: `dispatch_task()` runs `openclaw run --agent <role> <prompt>`
  (600s timeout), returns stdout/stderr, `simulated=True` + explicit error if the CLI is missing.
- It captures **no** session/thread id, tool calls, model, tokens, cost, or approvals.
- `adapters/registry.py`: only `generic` and `openclaw` are registered; Claude Code / Codex are
  described in the base contract but have no adapter (return "unsupported").
- `agent_executions` (9 rows both envs) has no live mission linkage.
- Canonical persistence layer for missions/runs: `missions`, `mission_runs`, `workflow_runs`,
  `agent_executions`, `cost_records` (all SQLAlchemy models in `backend/app/models/`).
- Observed gap: this very audit ran on OpenClaw with no mission execution record written to prod.

## 2. Design — one canonical record, no parallel truth

Reuse `mission_runs` as the execution record for a mission attempt; add an additive
`external_execution` JSON column (or a child table `external_executions`) holding OpenClaw identity:

```
external_execution = {
  runtime: "openclaw",
  session_key: "...",            # OpenClaw session/thread id
  agent_id: "main",
  model: "deepseek/deepseek-v4-flash",
  provider: "deepseek",
  objective: "...",
  state: "queued|running|waiting_approval|completed|failed|uncertain",
  started_at, ended_at,
  tokens: {prompt, completion, total},
  cost_usd: {...},
  tool_calls: [{name, ts, ok}],
  approvals: [{gate, decision, actor, ts}],
  deliverables: [...],
  errors: [...],
  resume: {checkpoint_ref}
}
```

`mission_runs.id` is the **execution ID**; `missions.id` the **mission ID**. `project_id` and
requester come from the parent mission. Every OpenClaw turn reports these via one API call
(`POST /api/v1/missions/{id}/runs/{run_id}/telemetry`, additive), idempotent on
`(run_id, session_key, event_seq)`.

## 3. Linkage flow

1. Mission created in Mission Control (or by operator prompt) → `mission_id`.
2. Dispatch records a `MissionRun` (status `running`, runtime `openclaw`, session_key if known).
3. During execution, OpenClaw posts incremental telemetry (tool/model/usage).
4. Human approval gates map to `workflow_runs.step_results[].status=waiting_approval` (existing
   canonical mechanism) — OpenClaw must wait on the same gate, not invent a second queue.
5. On completion: status, tokens, cost, deliverables, errors written to the same `MissionRun`.

## 4. Deduplication & idempotency

- Unique key per telemetry event: `(mission_run_id, event_seq)`.
- Adapter retries must not create a second `MissionRun`; dispatch accepts an idempotency key.
- Runtime identity stored once; updates are upserts by `session_key`.

## 5. Uncertain states & crash recovery (design)

- Add `status = "uncertain"` when the adapter cannot confirm completion (timeout, lost session).
- On backend startup, scan `running` runs with no heartbeat `> N min` → mark `uncertain`, never
  silently `completed`.
- Worker fencing: add `worker_id` + `lease_expires_at` to `mission_runs`; only the lease holder may
  write completion. (Gap confirmed: none exists today.)

## 6. Security / permissions

- Telemetry endpoint authenticated with the existing bearer auth; scoped to mission owner.
- No secrets in telemetry; redact prompts by default (store hash + length; opt-in content).
- External writes from OpenClaw require approved policy on the mission.

## 7. Reuse / gap / value / risk / effort / acceptance

- **Reuse:** missions/mission_runs models, `adapters/openclaw.py`, `approval_service.pending_gates`.
- **Gap:** zero telemetry persistence, no session id, no cost link, no lease/fencing.
- **Value:** every real OpenClaw work item becomes traceable, costed and auditable.
- **Risk:** duplicate runs, leaked prompts, blocked backend if telemetry is synchronous → make it async/best-effort.
- **Effort:** M–L (adapter telemetry + schema + endpoint + migration).
- **Acceptance:** an OpenClaw mission appears in `GET /api/v1/missions` with run, tokens, cost,
  tools and approval decision; replaying the same event does not duplicate.
- **Dependencies:** DB migration approval; interface contract with OpenClaw.
- **Rollback:** telemetry columns nullable; adapter flag `OPENCLAW_TELEMETRY=0` disables posting.

## 8. Phase gate

Do not implement until operator approves schema change and the OpenClaw-side hook.
