# First User Activation — 3 reproducible scenarios without external AI

Target: a new user reaches a useful result in **< 10 minutes** from a clean machine with Python 3.11+.
No account, no API keys, no telemetry. Commands verified on this branch (Windows 11, Python 3.11.x).

## Scenario 1 — Diagnose an unknown repository (≈ 2 min)

```powershell
conciencia setup --local
conciencia workspace onboard "C:\path\to\client-repo" --out onboarding.md
conciencia workspace add "C:\path\to\client-repo"
conciencia workspace scan
conciencia workspace doctor
```
Deliverable: `onboarding.md` (stack + nested projects, manifests/deps, architecture map, config, test/build commands
**not executed**, security observations, next actions, ContextPack id) and `doctor` READY/DEGRADED per check.

## Scenario 2 — Organize several local projects (≈ 2 min)

```powershell
conciencia workspace add "C:\work\project-a"
conciencia workspace add "C:\work\project-b"
conciencia workspace scan            # one index for all authorized roots
conciencia workspace list
conciencia workspace summary         # per-root git facts, artifact counts, missions, deliverables
conciencia project list              # projects + git branch/head/dirty
```
Deliverable: one local index over the selected roots; `summary` separates observed / inferred / unavailable.
Revoke any root with `conciencia workspace remove <ref>` (index + derived context packs purged).

## Scenario 3 — Find information and generate context for an external agent (≈ 2 min)

```powershell
conciencia workspace search "release checklist"
conciencia workspace recent --limit 10
conciencia ask "resumen del workspace"      # or: conciencia workspace summary
# connect an MCP client (Claude Code example, local scope):
claude mcp add -s local conciencia -- conciencia mcp serve
```
Deliverable: search hits with path/snippet/sha256; `workspace recent` list; MCP server exposing 10 read-only tools to
the agent (the agent pulls context; nothing is uploaded by Conciencia).

## Beta tester guide (< 10 minutes)

Use `BETA_TESTER_GUIDE.md` (EN + ES). Minimum path: install → `setup --local` → `workspace add` → `scan` → `search` →
`summary` → (optional) `mcp serve` in a client.

## Measurement (manual / opt-in only — no telemetry)

A short form (owner sends it; responses stored by owner, never auto-collected):

| Field | Values |
|---|---|
| OS, Python version | free text |
| Install succeeded | yes/no + error text |
| Time to first useful result | minutes (stopwatch) |
| Which scenario | 1 / 2 / 3 |
| Errors encountered | free text / none |
| Would use again (W1) | yes / no / maybe |

KPIs: install success rate, TTFV minutes (median), blockers, W1 return intent.
