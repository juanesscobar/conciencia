# Web & GitHub Proposals (for review — NOT deployed)

All items are drafts. **Do not announce PyPI installation until `pip install conciencia-platform` is verified post-publication.**

## GitHub repository (juanesscobar/conciencia; was mission-control)

- **Description**: "Local-first control plane for work with AI: find, resume and govern missions across repos and agents. CLI + MCP (read-only), no account, no API keys."
- **Topics**: `local-first`, `mcp`, `model-context-protocol`, `ai-agents`, `workspace`, `search`, `sqlite`, `fts5`, `governance`, `cli`, `python`, `developer-tools`.
- **README EN** (v0.7 delta): add section "Intelligent Workspace" with the commands
  `workspace add|list|remove|scan|search|recent|doctor|summary|onboard` + `mcp serve` example;
  keep the v0.6.1 quickstart (install script) as "Try it locally".
- **README ES** (new): mirror the quickstart block and workspace section (see BETA_TESTER_GUIDE.md ES).
- **Version note**: 0.6.1 = stable RC; 0.7.0 = beta (`0.7.0b1` if published as pre-release).
- **Not present yet**: PyPI install section (greyed/marked "pending publication").

## conciencia.software — new page "Intelligent Workspace"

Sections: hero ("One workspace. Many intelligences. One purpose." — tagline hypothesis), 3 steps
(Authorize folders → Index locally → Search & diagnose), the 6 commands, MCP read-only bullets (10 tools),
privacy box (local DB in ~/.conciencia, no account/keys/telemetry, revoked root purges index + context packs),
"Available today vs Coming (PowerD by Hub/sync — design only)".
Copy must avoid claiming PyPI or hosted features.

## ai.conciencia.software — conceptual Workspace Hub section

"Workspace Hub (design): devices, workspace policies (local-only · connected · synchronized · managed), selective sync
of manifests/digests (never files by default), encrypted snapshots, revocation". Mark as **design preview**, not available.

## Privacy / local-first page (both sites)

Short doc: where data lives, what is indexed, what is never indexed, secret redaction limits, revocation behavior,
MCP read-only scope, no telemetry; link to docs/workspace/WORKSPACE_SECURITY_ACCEPTANCE.md.

## 90-second demo script (screen recording)

1. (0–10 s) `conciencia setup --local` → 42 tables, 11 agents.
2. (10–25 s) `conciencia workspace add "C:\demo\client-repo"` → `workspace scan` (files/sec counter on screen).
3. (25–40 s) `conciencia workspace doctor` → READY/DEGRADED; `workspace onboard` → onboarding.md highlights.
4. (40–55 s) `conciencia workspace search "release checklist"` → results with path + snippet; `workspace recent`.
5. (55–70 s) `conciencia shell` → `@`, `archivos recientes`, `resumen del workspace`.
6. (70–85 s) Claude Code: `claude mcp add -s local conciencia -- conciencia mcp serve`; show 10 read-only tools.
7. (85–90 s) End card: local-first, no account, no API keys — link to docs.

## Graphic material list

- 1280×640 og-image: tagline + "local-first · MCP read-only · no account".
- Diagram: CLI/Hub/Control Plane layered model (from CONCIENCIA_UNIFIED_PRODUCT_ARCHITECTURE_2027.md).
- 3 terminal GIFs: search, doctor, shell.
