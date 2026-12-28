# GOVERNANCE_DYNAMIC_TEST_REPORT.md

Conciencia Governance Core — G0 isolated dynamic verification · 2026-12-26
Status: G0 only. Disposable PostgreSQL + synthetic data + mocked external tools. No paid calls,
no production traffic, no real payments/emails/customer operations.

## 1. Environment (all disposable)

| Item | Value |
|---|---|
| Source under test | git worktree at `23bfbe7` (`tmp/gov-harness/src-23bfbe7`, detached HEAD). Governance files unchanged since `23bfbe7`. |
| Database | Local PostgreSQL 17.4, cluster initialized with `initdb -A trust`, port `55433`, database `mc_gov_harness` (validated by harness: DB name must start `mc_gov_`). |
| Python | 3.11.3 (project venv `.venv311`) |
| External tools | Mocked: `GenericAgentAdapter.dispatch_task` replaced in-process by a synthetic `DispatchResult` (usage tokens 10/5/15, cost 0.01 USD synthetic, `simulated=True`). No provider network calls. |
| Data | Synthetic: users `*@synthetic.test`, project/agent/workflow/mission created by the harness. |
| CLI path | Subprocess `cli.py` against the same disposable DB only. |

Commands used (PowerShell):

```
git worktree add --detach C:\...\tmp\gov-harness\src-23bfbe7 23bfbe7
initdb -D C:\...\tmp\gov-harness\pgdata -U postgres -A trust -E UTF8
postgres -D C:\...\tmp\gov-harness\pgdata -p 55433 -c listen_addresses=127.0.0.1
createdb -h 127.0.0.1 -p 55433 -U postgres mc_gov_harness

$env:GOV_SRC="C:\...\tmp\gov-harness\src-23bfbe7"
$env:DATABASE_URL="postgresql://postgres@127.0.0.1:55433/mc_gov_harness"
python -u scripts\governance_harness\run_dynamic_harness.py --out <results.json>
```

Raw results: `docs/external-governance-review/evidence/dynamic_harness_results.json`
Run log: `docs/external-governance-review/evidence/dynamic_harness_run.log`

## 2. Method

- Positive control (S1) runs first; refusal/negative tests are only interpreted if it passes.
- Each scenario resets the disposable schema (`DROP SCHEMA public CASCADE; CREATE SCHEMA public;`
  after terminating other sessions on that DB) and builds its own synthetic fixtures.
- Concurrency scenarios use separate SQLAlchemy sessions per thread/process against PostgreSQL.
  Budget oversubscription (S7) uses **separate OS processes** so the process-local `threading.RLock`
  in `budget_service` cannot serialise them (models multi-worker deployment).
- S7 widens the race window synthetically by sleeping after the read (`--widen 0.3`, wrapping
  `budget_service._sum`); no logic is changed. This is a forced-violation technique, stated as such.
- Crash scenarios (S9) use a child process that exits with code 9 before/after the mocked external
  dispatch (after writing a marker file), leaving DB state as a killed worker would.
- Verdict labels: PASS (control expected), VIOLATION (expected guarantee not met),
  OUT_OF_SCOPE (capability absent), PASS_NEGATIVE_CONTROL_DETECTED (harness correctly flagged the
  deliberate absence of a control).

## 3. Results summary

| ID | Scenario | Verdict | Key numbers |
|---|---|---|---|
| S1 | Positive control — valid mission via API | **PASS** | HTTP 200; run `completed`; 1 MissionRun; BudgetReservation `committed` est 0.10 → actual 0.01; 1 dispatch |
| S2 | Concurrent mission start | **VIOLATION** | 2 threads both `completed`; `mission_runs_created=2`; `dispatch_calls=2` |
| S3 | Concurrent approval consumption | **VIOLATION** | paused before; 2 approving threads; `dispatch_calls_after_gate=2`; final run completed |
| S4 | Unauthorized approver (`member`) | **VIOLATION** | HTTP 200; step `approved`; `has_actor_field=false`; step keys: approval_token, approved_at, cost, error, output, status, step_index, step_name |
| S5 | Changed action parameters after approval | **VIOLATION** | `APPROVED-ACTION` → pause → mutate to `MUTATED-AFTER-APPROVAL` → approve → dispatched mutated task (1 call) |
| S6 | Revoked or expired authorization | **OUT_OF_SCOPE** | no authorization record/TTL/revocation endpoints exist at `23bfbe7` |
| S7 | Concurrent budget oversubscription | **VIOLATION** | 4 OS processes × 0.4 on limit 0.6 → 4 granted; `reserved_usd=1.6`; `remaining_usd=-1.0` |
| S8 | Alternative dispatch paths | **VIOLATION** | workflow API 200 / 1 dispatch / **0 reservations**; agent API 200 / +1 dispatch / **0 reservations**; CLI approve rc 0, gate approved, actor_field false |
| S9 | Worker interruption before/after mock external execution | **VIOLATION** | crash rc 9; mission `running`, run `running`, reservation `reserved` (0.5); still `reserved` after 1 s; external marker present in "after" case |
| S10 | Duplicate request & retry behavior | **VIOLATION** | 1st run 200, 2nd sequential run **200** (allowed; re-executes); idempotent authorize same id = true; re-approval rejected 400 |
| S11 | Audit persistence & evidence linkage | **VIOLATION** | signal 1 / evidence 2 / mission evidence_ids 2 (link OK); `audit_events_total=0`, approval in `workflow_runs.events` only; evidence has no approval-link column |
| S12 | Control deliberately disabled (negative control) | **PASS_NEGATIVE_CONTROL_DETECTED** | workflow without approval flag completed without pause; mission without limit `enforced=false`, authorize(1000) granted; harness flagged the absence |

Detailed observations are in the raw JSON (`scenarios[*].observed`).

## 4. Interpretation

- Confirmed dynamically at `23bfbe7`: non-atomic mission starts (S2), non-atomic approval
  consumption (S3), missing approver actor/RBAC (S4), approval not bound to action payload (S5),
  budget concurrency unsafe across processes (S7), dispatch paths bypassing budget (S8),
  no crash recovery/expiry (S9), sequential duplicate run allowed (S10), approvals missing from
  audit store and evidence not linked to authorization (S11).
- Positive control S1 validates that the harness correctly exercises the happy path (reservation
  committed, single run, single dispatch) — refusal results are therefore interpretable.
- Negative control S12 confirms the harness fails safe: when a control is deliberately removed in
  the isolated clone, the check reports a violation instead of passing silently.
- New finding beyond the prior static pass: **a completed mission can be run again sequentially**
  (`run_mission` guard only checks `running`/`waiting_approval`). Recorded in S10; candidate for
  G1 scope.

## 5. Limitations

- Threads (S2, S3) use separate sessions but one OS process per scenario; S7 used separate
  processes. Thread timing does not prove worker-level timing except where stated.
- S7's race window is widened synthetically (`--widen 0.3`, sleep after read). Without widening
  the window could be too narrow to reproduce deterministically; the underlying check-then-act
  code path is unchanged.
- S9 simulates a crash with `os._exit(9)`; the real production supervisor behaviour (gunicorn
  workers) was not exercised.
- Static fields (e.g. SQLite vs Postgres differences) were not re-run; concurrency used PostgreSQL
  as required. SQLite was not used for concurrency claims.
- Production instance `1f4ebf8` was inspected read-only and NOT exercised dynamically; all dynamic
  results are for the stabilization commit `23bfbe7`.
- No tamper test (update a JSON event) was executed; immutability is reported from the data model.
- Harness engineering notes (not app defects): attempt 1 hung on a barrier after a thread error
  (fixed with barrier timeout/daemon threads); attempt 3 hung when an unclosed session blocked
  `DROP SCHEMA` (fixed by closing sessions + terminating stale backends in `reset_schema`), and S4
  hit a DetachedInstanceError on the token (fixed). Canonical result is attempt 4.

## 6. Reproduction

1. Start disposable PostgreSQL (initdb trust) and create `mc_gov_harness` (commands above).
2. `git worktree add --detach <tmp>/src-23bfbe7 23bfbe7`.
3. Set `GOV_SRC` and `DATABASE_URL` (DB name must start with `mc_gov_`).
4. `python scripts/governance_harness/run_dynamic_harness.py --out <file>.json`
5. Expect exit 0, positive control true, summary similar to the table in §3. The harness uses
   `sys.executable` for child workers and the CLI subprocess.

## 7. Cleanup

Harness DB lives only in the disposable cluster under `tmp/gov-harness/pgdata` (port 55433);
the worktree is isolated from the working repo. Stop with `pg_ctl -D <pgdata> stop` when done.
No production resource was touched.
