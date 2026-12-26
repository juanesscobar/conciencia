# GOVERNANCE_CLAIMS_ALIGNMENT.md

Conciencia — External Governance Review · 2026-12-26 · READ-ONLY

Comparison of public/external claims against implemented capabilities at `23bfbe7` (and production
`1f4ebf8` where relevant). Fetched pages are external content; wording is quoted for assessment.

## 1. Sources reviewed

| Source | Retrieved | Content status |
|---|---|---|
| `https://conciencia.software/plataforma` | 2026-12-26 | 200, product page (marketing copy) |
| `https://labs.conciencia.software` | 2026-12-26 | 200, Lab page with explicit "what this does not prove" |
| `README.md` / `README.es.md` | repo (`23bfbe7`) | OSS README |
| `docs/SECURITY.md`, `docs/ARCHITECTURE.md` | repo | internal security/architecture notes |
| AI Lounge launch assets (`artifacts/ai-lounge-launch/`) | workspace | assets generated for human review; demo data synthetic ("isolated copy ... re-seeded with synthetic data", `LAUNCH_ASSETS_REPORT.md`) |

## 2. Claim-by-claim assessment

| # | Claim (verbatim/near-verbatim) | Source | Implemented reality at `23bfbe7` | Verdict |
|---|---|---|---|---|
| K1 | "Cada acción sensible requiere aprobación humana y queda registrada" / "Human-in-the-loop, by design" | plataforma | Approval gates exist only where a workflow step sets `approval: true` (`workflow_engine.py:87`); mission `approval_policy` is persisted but not enforced (`docs/SECURITY.md:54-55`); approvals are not written to `audit_events`, and the approver is not recorded. | **Requires qualification** — "where an approval step is defined"; record is the run's JSON, not an audit-grade decision record. |
| K2 | "Audit trails — Cada acción de cada agente queda registrada y trazable" / "Todo queda registrado. Todo." | plataforma | `WorkflowRun.events` + `step_results` exist for workflows (mutable JSON), `AuditEvent` for some actions; agent dispatches (`routers/agents.py`) record `AgentExecution` + some audit events. There is no tamper-evident/immutable audit log; system logs are an in-memory 200-entry deque. | **Requires qualification** — observable execution trails, not an immutable audit ledger. |
| K3 | "Control plane — governance, approvals, audit, costs, policies"; "Policies, roles, traceability, cost tracking" | README.md | Policies/roles exist as CRUD + a few role checks (agents/settings/leadhunter); approvals/missions/workflows have no RBAC enforcement. Cost tracking is LLM call-level records. | **Requires qualification** — policies exist as records; role enforcement is partial (not on approvals/missions). |
| K4 | "Cost tracking — Costo por ejecución, agente y proyecto. Sin sorpresas." | plataforma | `CostRecord` per LLM call (best-effort persist) has no mission/project columns at `23bfbe7`; budget reservations are per mission (inspection shows commitments/estimates); no invoice reconciliation, no provider-failure cost capture. | **Requires qualification** — cost per provider/model call today; per mission via `MissionRun.cost_usd` aggregates step costs; per project not implemented in cost data. |
| K5 | "Todo agente tiene identidad, owner, capacidades, permisos, límites, presupuesto, políticas, historial y nivel de riesgo" | plataforma | Agent model has role/runtime/provider/capabilities/autonomy; mission budgets are enforced on the mission-run path only; approvals/agent-run bypass; no per-action budget enforcement. | **Requires qualification** — "presupuesto y límites" apply only to missions routed through `run_mission`. |
| K6 | "Workflows — multi-step flows with approval gates and DAG task dependencies" | README.md | Workflow approval gates and parallel blocks implemented; task dependencies exist on `tasks`. | **Aligned** (as described) |
| K7 | "Approval gate genérico para acciones de SO: PARTIAL (no integrado)" and next step "Controlar el binding de aprobación (hash, target, identidad, expiración)" | labs.conciencia.software | Matches code: gate is workflow-level; no ActionAuthorization record. | **Aligned / honest** |
| K8 | AI Lounge launch assets show approval gates, costs (94 records, $4.3096), agents | `artifacts/ai-lounge-launch/LAUNCH_ASSETS_REPORT.md` | Captured from isolated synthetic demo DB (`demo-ai-lounge.db`), explicitly labelled demo assets; no production writes. | **Aligned if presented as demo**; do not present as production data |
| K9 | "Policies, roles" and "encrypted secrets, full audit" (README) | README.md | Secrets stored in Settings; encryption/audit claims not verified in this pass. | **NOT VERIFIED** (not assessed) |
| K10 | "Provider independence / runtime-agnostic" | plataforma | Adapters: `generic` + `openclaw` registered (`adapters/registry.py`); Claude Code/Codex described in contract but not implemented (registry comment). | **Requires qualification** — "provider independence" yes (multi-provider LLM harness); additional runtimes are contract-only |

## 3. Required qualifications (suggested wording, for owner approval — nothing published)

1. Replace "Cada acción sensible requiere aprobación humana" with: "Los workflows pueden declarar
   puertas de aprobación humanas; cada puerta pausa la ejecución hasta la decisión y queda
   registrada en la traza de ejecución." (Do not claim universal enforcement.)
2. Replace "Todo queda registrado / audit trail" with: "Traza de ejecución por workflow/misión
   (eventos, costos, tokens) y eventos de auditoría para acciones seleccionadas; registro
   inmutable/encadenado: roadmap."
3. Qualify cost tracking: "costo por llamada LLM y agregados por misión; atribución a proyecto e
   ingreso de costos externos: roadmap."
4. Qualify "permisos": "endpoint auth via JWT; RBAC granular en roadmap."
5. Keep Labs' honest disclaimers as the model for the product page.

## 4. Assessment scope note

This alignment is based on code at `23bfbe7` + the current live pages on 2026-12-26. The public
branch `v2-refactor` is materially weaker (no budget guard at all) — claims should reference the
stabilization release only.
