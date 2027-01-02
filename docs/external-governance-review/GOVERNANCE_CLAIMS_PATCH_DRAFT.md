# GOVERNANCE_CLAIMS_PATCH_DRAFT.md

Conciencia Governance Core — G0 · 2026-12-26 · PROPOSED WORDING ONLY — DO NOT PUBLISH

Purpose: proposed wording changes for the website and READMEs so public claims distinguish
implemented capabilities, partial enforcement, known limitations, active RFCs and unverified
guarantees. Nothing here is deployed or published; owner approval is required.

Sources: `conciencia.software/plataforma` (fetched 2026-12-26), `labs.conciencia.software`
(fetched 2026-12-26), `README.md` / `README.es.md` (repo `23bfbe7`), launch assets
(`artifacts/ai-lounge-launch/`). Evidence: `GOVERNANCE_CLAIMS_ALIGNMENT.md` and G0 dynamic report.

## 1. Claim categories

- **Implemented**: observable in code and covered by a test/positive control.
- **Partial**: implemented only under stated conditions/paths.
- **Known limitation**: absent or not guaranteed today.
- **Active RFC**: designed, not implemented.
- **Unverified**: no evidence collected; must not be presented as a feature.

## 2. Website — `conciencia.software/plataforma`

| # | Current claim (near-verbatim) | Proposed replacement (draft) | Category |
|---|---|---|---|
| W1 | "Cada acción sensible requiere aprobación humana y queda registrada." | "Los workflows pueden declarar puertas de aprobación humana: la ejecución se pausa hasta la decisión y la traza queda en el historial de ejecución. La aprobación queda vinculada al paso (no todavía a un payload firmado: en roadmap)." | Partial |
| W2 | "Human-in-the-loop, by design" / approval flow "01 AGENT → 02 DECISION → 03 APPROVAL REQUIRED → 04 HUMAN → 05 APPROVE/REJECT → 06 EXECUTE" | Keep label, add footnote: "Gates por workflow; roles de aprobador y registro de aprobador en roadmap." | Partial |
| W3 | "Observability — Todo queda registrado. Todo. … un registro completo y auditable de cada acción" | "Trazas de ejecución por misión/workflow (eventos, tokens, costos) y eventos de auditoría para acciones seleccionadas. Registro inmutable/encadenado: en diseño." | Partial + limitation |
| W4 | "Audit trails — Cada acción de cada agente queda registrada y trazable." | "Trazabilidad de ejecuciones y acciones de agentes; el registro de auditoría es mutable hoy (append-only por convención). Endurecimiento planificado." | Partial + limitation |
| W5 | "Cost tracking — Costo por ejecución, agente y proyecto. Sin sorpresas." | "Costo por llamada LLM y agregados por misión; atribución a proyecto y conciliación con facturas son roadmap. Sin atribución retroactiva." | Partial + limitation |
| W6 | "Todo agente tiene identidad, owner, capacidades, permisos, límites, presupuesto, políticas, historial y nivel de riesgo." | "Cada agente tiene rol, runtime, proveedor, capacidades y estado. Presupuesto por misión aplica a la ejecución de misiones (no a todos los caminos de dispatch todavía); RBAC granular en roadmap." | Partial + limitation |
| W7 | "Governance by design … permisos y límites" | Add footnote: "Permisos: autenticación JWT en API; controles de rol parciales (runtimes/settings). Enforcement por rol en aprobaciones y misiones: roadmap." | Partial + limitation |
| W8 | "Provider independence / runtime-agnostic" | "Multi-proveedor LLM (DeepSeek/OpenAI/Anthropic/Google/Ollama/OpenRouter/Nebius). Runtimes: generic y openclaw implementados; Claude Code/Codex definidos en contrato, en roadmap." | Implemented + limitation |
| W9 | Pricing / budget implication (page invites "fuerza laboral de IA gobernada") | Add: "La contención de presupuesto es una reserva pre-dispatch en el camino de misión con lock de proceso (multiproceso en roadmap); no garantiza límites duros entre workers todavía." | Known limitation |
| W10 | Labs page "Approval gate genérico para acciones de SO: PARTIAL (no integrado)" / "binding de aprobación (hash, target, identidad, expiración)" | Keep as is (already honest). Cross-link from product page as the transparency model. | Implemented (claims honest) |

## 3. README (EN/ES)

| # | Current line | Proposed wording | Category |
|---|---|---|---|
| R1 | README.md:48 "Approval gates - human-in-the-loop by design" | "Approval gates — pause/resume on declarative workflow steps. Reviewer identity/RBAC and action binding: roadmap (see docs/external-governance-review)." | Partial |
| R2 | README.md:49 "Full audit trail - every action, decision and cost" | "Execution timelines, audit events for selected actions, cost records. Events are mutable JSON today; tamper-evident audit log: roadmap." | Partial + limitation |
| R3 | README.md:52 "Policies, roles, traceability, cost tracking" | "Policies/roles records exist; role enforcement is partial (runtime config, settings, lead search). Approval/mission routes not role-gated yet." | Partial |
| R4 | README.md:105 "Workflows - multi-step flows with approval gates and DAG task dependencies" | Keep; add "approval gates are opt-in per step; Mission.approval_policy does not create gates today." | Implemented + limitation |
| R5 | README.md:146 "token budgets" | "Token/cost tracking per LLM call; mission budget reservation on the mission-run path (process-local lock; multi-worker-safe lock: roadmap)." | Partial + limitation |
| R6 | README.md:149-159 "encrypted secrets, full audit" | Keep secrets claim only if verified; change "full audit" per R2; add a "Governance status" section with the control matrix link (sanitized subset). | Unverified/partial |

Proposed new README block (EN):

```
## Governance status (honest)

Implemented today: workflow approval gates (pause/resume), JWT auth on the API, budget reservation
on the mission-run path, execution timelines and cost records, LeadHunter/agent audit events.
Partial: RBAC (only runtime-config/settings/lead search), budget coverage (not all dispatch paths),
crash recovery/lease, approver identity.
Not implemented (RFC/roadmap): ActionAuthorization binding (payload digest/target/expiry/revocation/
single-use), transactional outbox, tamper-evident audit, multi-worker budget locking.
```

Spanish equivalent in `README.es.md` mirroring the same categories.

## 4. AI Lounge launch assets

- `artifacts/ai-lounge-launch/LAUNCH_ASSETS_REPORT.md` already labels the data as synthetic
  (`demo-ai-lounge.db`, "isolated copy … re-seeded with synthetic data"), and says "for human review —
  nothing published, pushed or deployed". Keep the synthetic/demo notice in any published asset.
- Do not present the demo approval/cost screens as production data.

## 5. Claims to avoid until implemented (do not publish)

- "Every sensitive action requires human approval."
- "Immutable / tamper-proof audit trail."
- "Cost per project / per execution out of the box, no surprises."
- "Role-based permissions enforced end-to-end."
- "Approval bound to the exact action (hash/target/expiry/revocation)."
- "Hard budget limits safe across concurrent workers."

## 6. Approval and next step

- Suggested location for this draft: docs-only change, separate PR after G1.
- Awaiting owner approval before any wording is applied or published. No website/README change was
  made in G0.
