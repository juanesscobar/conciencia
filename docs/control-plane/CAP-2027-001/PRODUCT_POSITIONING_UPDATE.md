# PRODUCT POSITIONING UPDATE (Phase 6) — PREPARED, NOT PUBLISHED

Mission CP-002 / CAP-2027-001 · Draft only. No site was modified or published.

## 1. Approved positioning

**Conciencia AI Control Plane** — *Know what your AI does, what it costs, and who authorized it.*

Pillars:
- **EXECUTION** — missions, agents, workflows, tasks, operational results.
- **ECONOMICS** — costs, budgets, estimates, usage, subscriptions, resource allocation.
- **GOVERNANCE** — human approvals, permissions, auditability, accountability.

Mission Control = operational execution component. Conciencia CLI = developer/operator interface.
CIA and ARM = complementary strategic intelligence and relationship management. Preserve Software
Factory, AI Lab and commercial services.

## 2. Proposed copy changes (source-controlled drafts only)

### conciencia.software
- Hero: "Know what your AI does, what it costs, and who authorized it."
- Sub: "Control Plane para misiones de IA: ejecución, economía y gobierno en un solo lugar."
- Keep: Software Factory services, custom development, automation, integrations, case studies.
- Feature the **existing** Mission Control + CLI demo video (already produced, `devpost-media/`,
  `scripts/ai_lounge/` assets).
- Do NOT claim: multi-worker budget enforcement, recovery/fencing, invoice reconciliation, Client
  Hub, Wallets, ARM — none verified today.

### ai.conciencia.software
- Lead with the same positioning; show `controlplane-web` as the product site.
- Add "AI Lounge" launch copy following the AI Lounge feedback (draft in launch assets).

### Product descriptions / GitHub README
- README.md / README.es.md: add a short "Positioning" section; link the CLI; remove/qualify any
  claim that implies unverified features.

### Claim guardrails (verified vs unverified)

| Claim allowed | Because |
|---|---|
| missions, runs, approvals (workflow gates), tracking, leadhunter, action center | code + data verified |
| costs of LLM calls (`cost_records`) | code + data verified |
| "budget guard MVP (single-process)" | matches ���`budget_service.py` docstring; avoid "enforced across workers" |
| "multi-provider harness" | `services/llm_harness` exists |
| "audit/traces" | endpoints exist; note prod audit_events = 0 currently |

**Do not publish until:** UX proposal accepted, dashboard divergence explained publicly only if
relevant, and operator approves copy.

## 3. Reuse / gap / value / risk / effort / acceptance

- **Reuse:** existing site copy, demo video, AI Lounge assets.
- **Gap:** copy still mixes services and product claims without the 3-pillar framing.
- **Value:** one consistent story across site, README and launch assets.
- **Risk:** over-claiming unverified capabilities (reputational + trust).
- **Effort:** S (copy + review).
- **Acceptance:** every claim maps to the verified table above; no publish step without approval.
- **Dependencies:** approved UX + baseline audit.
- **Rollback:** drafts live in repo only; no deployment performed.
