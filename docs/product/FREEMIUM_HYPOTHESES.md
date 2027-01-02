# Freemium Hypotheses (no billing implemented)

All numbers are **hypotheses**, not projections.

| Tier | What included | Price hypothesis | Why |
|---|---|---|---|
| **Local Free** | CIW CLI: workspaces, index/search, onboarding, shell, MCP stdio, simulated runtime | €0 forever, no account | adoption, trust, bottom-up |
| **Connected Free** | optional account, device link, sync of manifests/context pointers, 2 devices, limited snapshot history | €0 | activation metric; limits telemetry-free |
| **Professional** | unlimited sync, more devices, snapshot history, hosted inference BYOK, advanced onboarding | €9–15/month | individual developers |
| **Teams** | shared workspaces, policies, audit, roles, SSO-ready, managed runtimes | €25–49/user/month | small teams |
| **Specialized Services** | migration/onboarding, custom connectors (Meta, Hetzner, GitHub), private trainings | fixed project / retainer | cash flow, learn from real needs |

## Unit-economics sketch (hypotheses; must be measured)

- Sync cost driver: snapshot metadata size (allowlist only, KB–MB per workspace) → storage cheap; egress minimal.
- Inference is BYOK by default → platform does not carry model cost; managed inference would be metered with margin.
- Support cost is the real variable → constrain Free to docs + community; paid tiers get SLAs.
- Target gates: conversion ≥3% of activated devs to Professional in 60 days; Teams pilot ≥2 paying teams before building.

## Non-negotiables

- Local Free stays fully usable without registration, telemetry or API keys.
- No paywall on core local features or on user's own data export.
- No monetization implementation in this phase.
