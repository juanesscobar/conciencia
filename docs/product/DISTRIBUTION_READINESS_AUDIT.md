# Distribution Readiness Audit (as of 2027-01-01)

Status: [ok] consistent · [gap] needs change · [blocked] external/auth · [pending] not yet done

| Surface | State | Findings | Proposal (review only, no deploy) |
|---|---|---|---|
| `conciencia.software` (landing) | [gap] | quickstart copy refers to older commands; needs v0.7 language (workspace commands, MCP) | apply `QUICKSTART_LANDING_PATCH.md` + add workspace section; no deploy |
| `ai.conciencia.software` (control plane site) | [pending] | capability claims not audited against code | audit pass next; no claims about Hub/sync until implemented |
| GitHub repo `juanesscobar/conciencia` (was mission-control) | [ok]/[gap] | default branch `v2-refactor`; PR #4 (v0.6.1 draft) unmerged; feat branch based on it; feature Branch Draft PR blocked by API 401 | open stacked Draft PR manually; document rename in README |
| README EN / README.es | [gap] | EN updated for v0.6.1 quickstart; ES quickstart not aligned; v0.7 commands only in docs/USAGE | add ES quickstart block + workspace section |
| Install docs (`docs/DEVELOPMENT.md`, `WINDOWS_RETEST.md`) | [ok] | PowerShell/Bash split; UTF-8 note; Windows retest guide | keep updated as v0.7 commands land |
| Versions/artifacts | [ok] | 0.7.0 coherent (pyproject, CLI, API, frontend, README); wheel+sdist audit clean | bump on release tag only |
| PyPI | [blocked] | `conciencia-platform` → 404; publishing needs owner trusted-publishing setup | follow `PYPI_TRUSTED_PUBLISHING_GUIDE.md` |
| Demos / videos | [pending] | none published | script a 3-minute demo: setup → add → scan → search → doctor → summary → MCP serve → client connected |
| AI Lounge | [pending] | announcement copy prepared (`LAUNCH_ANNOUNCEMENT.md`) using only verified metrics | owner posts after release gate passes |
| Hacker News | [pending] | no post | draft title: "Show HN: Conciencia – local-first control plane for AI work (no account, no API keys)" |

Top gaps to close before any public announcement: landing copy, ES quickstart, PyPI publish (owner), Draft PR merge
(owner), demo video.
