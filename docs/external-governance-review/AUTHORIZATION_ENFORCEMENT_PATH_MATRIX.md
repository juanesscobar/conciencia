# AUTHORIZATION_ENFORCEMENT_PATH_MATRIX.md

Conciencia Governance Core — G3 · branch `governance/g3-action-authorization`
Evidence: G3 PG tests (`test_governance_g3_pg.py`, 23 passed), G3 harness 10/10,
original harness after (`evidence/g3_full_harness_after.json`).

## Execution paths and authorization coverage

| # | Path | Entry | Budget (G2) | Approval binding (G3) | Notes |
|---|---|---|---|---|---|
| 1 | Mission step dispatch via approval gate | `mission_service.run_mission` → `workflow_engine.execute_workflow` → `_run_step` → adapter/WebMCP | mission reservation (held across gate) | **ENFORCED** — gate creates ActionAuthorization; approve verifies digest; dispatch consumes atomically and uses snapshot | `test_01`, `test_02`, `test_13`, harness G3-1/G3-2/S5 |
| 2 | Non-mission workflow step dispatch via approval gate | `workflow_engine.execute_workflow` / API `POST /workflows/{id}/run` → `approve_gate` → `approve_step` → `execute_workflow` | `workflow:<id>` reservation kept held while paused; reused or continuation reservation created on approval | **ENFORCED** | `test_15`, `test_15b`, `test_15c`, harness G3-9 |
| 3 | Mission approval via API | `POST /workflows/runs/{id}/approve` → `approval_service.approve_gate` | as #1 | **ENFORCED** | `test_16` (route function), G1 PG tests regression |
| 4 | Mission approval via CLI | `conciencia approve` → `approval_service.actor_from_username` → `approve_gate` | as #1 | **ENFORCED**; trust boundary: username assertion verified against DB role, not cryptographic auth | `test_16`; documented trust boundary |
| 5 | Workflow revoke via API | `POST /workflows/runs/{id}/revoke`, `POST /authorizations/{id}/revoke` | releases workflow reservation on reject | **ENFORCED** (revoke gate cancels run; revoke authz terminal) | `test_07`, `test_07b` |
| 6 | Workflow step direct `approve_step` | `workflow_engine.approve_step(...)` | continuation budget ensured | **ENFORCED** | `test_16` (direct engine path) |
| 7 | WebMCP step inside workflow | `workflow_engine._run_step` → `_run_webmcp_step` | G2 reservation | **ENFORCED** (descriptor `action_type=webmcp_action`, `tool_identity=webmcp:<url>`; digest includes actions/url/selectors) | G3 unit/integration via descriptor; no separate test for webmcp step flow |
| 8 | Parallel block inside workflow | `workflow_engine._run_parallel_block` | G2 reservation | **ENFORCED** for the bound block descriptor (`tool_identity=parallel_block`, children part of parameters digest); child dispatch itself not separately authorized | `test_13` mutation test uses single step; block binding by descriptor |
| 9 | Direct WebMCP tool endpoint | `POST /api/v1/webmcp/run` → `wm.run_script` | **NONE** (no budget reservation) | **NOT IMPLEMENTED** — unsupported path, no approval gate exists | Documented limitation; G4 candidate |
| 10 | Direct agent run | `POST /api/v1/agents/{id}/run` → adapter.dispatch_task | **ENFORCED** (G2 `agent_run` reservation; 402 on denial) | **NOT IMPLEMENTED** — no approval gate/authorization record on this path | Documented limitation; budget only |
| 11 | Workflow run start without gate | `POST /workflows/{id}/run` | **ENFORCED** (`workflow_run` reservation) | N/A (no approval required by workflow definition) | No authorization created; steps execute under budget |
| 12 | Mission run with `approval_policy` requiring approval | `mission_service.run_mission` | **ENFORCED** | **ENFORCED (fail closed)**: policy validated; requires declared approval gate; invalid/absent policy semantics explicit | harness G3-10 |
| 13 | Assistant / ask LLM path | `ask_service` / `assistant` | excluded (G2 documented) | excluded (G3 documented) | Not claimed |
| 14 | Adapters / external runtimes (CLI claude_code, codex, opencode, openclaw) | invoked from #1–#2/#4/#10 | G2 at invoking path | **Covered only through the invoking workflow step authorization**; execution inside the external runtime is outside Conciencia control | Explicit non-claim |

## Boundary enforcement sequence (workflow dispatch)

Implemented in `workflow_engine.execute_workflow` before running a bound step:

1. locate the approved gate bound to this step (`bound_step_index == idx`);
2. recompute the canonical descriptor from the **current** step definition;
3. `authorization_service.consume_authorization(...)`:
   load (row lock) → actor/authority → state/expiry → digest of actual payload
   → target/tool/action type → budget reservation/ceiling → atomically CONSUMED
   → audit, commit;
4. `record_dispatch_attempt` (`dispatched`);
5. dispatch `deepcopy(snapshot["action_payload"]["parameters"])`;
6. `record_dispatch_outcome` (`outcome_known` / `outcome_unknown`; ambiguous →
   budget reservation `uncertain`).

Lock is held only for the short state transaction (step 3), never during the
external call. DB/storage failures return `authorization_unavailable` and fail
the run before any dispatch.

## Approval-time revalidation

`workflow_engine.approve_step` before granting approval recomputes the digest
of the bound step in the current workflow definition; a mismatch writes
`authorization_digest_mismatch` and raises `AuthorizationMismatch`, leaving the
gate `waiting_approval` and the authorization `waiting_approval`.

## Unsupported runtimes / paths (explicit)

- `POST /api/v1/webmcp/run` (direct tool call): no budget/authorization boundary.
- `POST /api/v1/agents/{id}/run` (direct agent run): budget only, no approval binding.
- Actions performed inside external agent runtimes after dispatch are outside
  the Conciencia enforcement boundary.
- `assistant`/`ask` LLM path.
