# Product Positioning and Brand

## One-line positioning

**Conciencia** — the local-first control plane for your work with AI: find it, resume it, govern it.

## Message architecture (by audience)

| Audience | Pain | Message | Proof (verified) |
|---|---|---|---|
| Developer, many repos/agents | losing context between tools | "Find, understand and resume your work across tools — with or without AI." | FTS5 search, onboarding report, `workspace summary` with observed/inferred/unavailable |
| Governance-minded teams | no control over what agents do | "Every mission can carry approvals, budget and an action authorization." | G1–G4 suites (66 PG tests), 508+ tests green |
| Local-first / privacy | data leaving the machine | "Nothing leaves your machine unless you explicitly connect it." | no network, no account, no API key in local profile |

## Brand pillars

1. **Local-first**: data in `~/.conciencia`, explicit roots, revocation purges derived data.
2. **Evidence-first**: missions produce outcomes with sha256 digests; summaries separate facts from inferences.
3. **Human-governed**: agents propose, humans approve; read-only surfaces stay read-only.

## Verified proof points (do not inflate)

- TTFM: 137,79 s cached / 141,98 s cold (v0.6.1 clean venv, Windows 11); `setup+doctor+demo` ≈ 12 s after install.
- 606 files indexed in 6,21 s end-to-end (user machine, v0.7 dev).
- 10k corpus (v0.7 sprint): rescan 3,41 s, search p95 252,6 ms, memory 44,8 MB — initial scan 167,8 s (not a claim).
- Tests: 508 (v0.6.1) + 16 P0 + 15 MCP + 4 security + shell/router tests; PG G1–G4: 66 passed.
- MCP: 10 read-only tools; Claude Code connected (real client).

## What not to claim

No PyPI listing yet (404), no public MCP endpoint, no hosted cloud, no Docker images published, no managed/sync
service. Positioning avoids comparisons with specific competitors unless verified in a dedicated audit.

## Naming

- Product: **Conciencia** (CLI: `conciencia`).
- Zones: **Conciencia Intelligent Workspace (CIW)** = local core; **Workspace Hub** = productized sync/identity
  layer (design); **AI Control Plane** = web control plane; **Mission Control** = mission engine.
