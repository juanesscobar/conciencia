<div align="center">

# 🧠 Conciencia

### The Open Control Plane for Autonomous Work

**AI agents are easy to build. Running them reliably in production is the hard part.**

[![Version](https://img.shields.io/badge/version-0.7.0b1-00ff41?style=flat-square&labelColor=0a0f1a)](CHANGELOG.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-00ff41?style=flat-square&labelColor=0a0f1a)](LICENSE)
[![Stack](https://img.shields.io/badge/stack-FastAPI%20%2B%20React-00d9ff?style=flat-square&labelColor=0a0f1a)]()
[![Tests](https://img.shields.io/badge/tests-508%20green-00ff41?style=flat-square&labelColor=0a0f1a)]()
[![Made with ❤️](https://img.shields.io/badge/made%20with-❤️-ff4d4d?style=flat-square&labelColor=0a0f1a)]()

[▶ Try the live demo](https://app.conciencia.software) · [Website](https://conciencia.software) · [Docs](docs/ARCHITECTURE.md) · [Usage guide](docs/USAGE.md) · [Contributing](CONTRIBUTING.md)

> 🏆 **WebMCP Challenge (Devpost)** — Conciencia es un *control plane* para el web
> agent-native: misiones que ejecutan sobre apps WebMCP-enabled con evidencia,
> aprobación humana y economics. Kit de submission: [DEVPOST_SUBMISSION.md](docs/DEVPOST_SUBMISSION.md)
> · Demo app agent-native: `python -m app.services.webmcp.demo_runner`

</div>

---

## What is Conciencia?

Conciencia is the **layer between AI models + agents + tools and real-world
autonomous work**. It gives you the control plane to run agents in production:

- **BUILD** — agents, tools, models, skills, MCP servers
- **OPERATE** — missions, workflows, execution, observability
- **CONTROL** — governance, approvals, audit, costs, policies

One central abstraction: the **MISSION** — a unit of autonomous work with
agents, tools, state, approvals and a full audit trail.

> Not another chatbot. Not another agent framework. Not another workflow
> builder. Conciencia is **infrastructure for reliable autonomous systems**.

---

## Why Conciencia?

| Problem | Conciencia |
|---|---|
| Agents are demo-only | **Missions** with real state, retries and execution |
| No human control | **Approval gates** — human-in-the-loop by design |
| No accountability | **Full audit trail** — every action, decision and cost |
| Fragile LLM chains | **LLM Harness** — multi-provider with automatic fallback |
| Silos everywhere | **MCP native** — attach any tool/server, email included |
| No governance | **Policies, roles, traceability, cost tracking** |

---

## 🚀 Quick Start

Two supported profiles. Pick one — no API keys are required for either.

### A. Local CLI — no Docker (recommended first run)

PowerShell (Windows):

```powershell
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
.\scripts\install.ps1        # Python >= 3.11; creates .venv, installs, runs setup --local + doctor
.venv\Scripts\Activate.ps1
conciencia demo
```

Bash (Linux / macOS):

```bash
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control
sh scripts/install.sh          # Python >= 3.11; creates .venv, installs, runs setup --local + doctor
. .venv/bin/activate
conciencia demo
```

Manual equivalent (any shell, no venv activation needed):

```powershell
# PowerShell
cd backend
py -3.11 -m venv ..\.venv
..\.venv\Scripts\python.exe -m pip install .
..\.venv\Scripts\conciencia.exe setup --local
..\.venv\Scripts\conciencia.exe doctor
..\.venv\Scripts\conciencia.exe demo
```

```bash
# Bash
cd backend
python3 -m venv ../.venv
../.venv/bin/python -m pip install .
../.venv/bin/conciencia setup --local
../.venv/bin/conciencia doctor
../.venv/bin/conciencia demo
```

State lives outside the repository in `~/.conciencia` (`data/conciencia.db`, `config.json`).
No environment variables are needed for this profile.

### B. Docker quickstart (HTTP, no TLS, SQLite volume)

PowerShell: `pwsh -File scripts\quickstart.ps1` · Bash: `sh scripts/quickstart.sh`

Or manually, after generating a secret:

```bash
python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(32))" >> .env
docker compose -f docker-compose.quickstart.yml up -d --build
```

Then open `http://localhost:8080` (API docs: `http://localhost:8000/docs`).

> The production compose (`docker-compose.yml`) is **self-hosted production**:
> PostgreSQL, Redis, nginx TLS certificates and strong secrets from `.env`
> (see `.env.example`). It is not the quickstart path.

### C. Install from PyPI — **pending publication** (not available yet)

`conciencia-platform` is not on PyPI yet. Publication is pending owner approval
(see `docs/releases/v0.6.1/PYPI_TRUSTED_PUBLISHING_GUIDE.md`). Once published:

```bash
python -m venv .venv && . .venv/bin/activate     # PowerShell: .venv\Scripts\Activate.ps1
pip install conciencia-platform                  # core CLI (SQLite local profile)
pip install "conciencia-platform[web]"           # + FastAPI API, PostgreSQL driver, Alembic
pip install "conciencia-platform[agents]"        # + LangChain/OpenAI/Anthropic providers, numpy
pip install "conciencia-platform[all]"           # + web, agents, worker, dev
conciencia setup --local && conciencia doctor && conciencia demo
```

**Prefer local dev with hot reload?** See [Quickstart local](docs/DEVELOPMENT.md).

> **SQLite vs PostgreSQL (honest limits):** the local profile uses SQLite for development and
> simulation only. Concurrency guarantees (row locks, atomic budget reservations, outbox leases and
> fencing) are verified on PostgreSQL (governance suites G1–G4) and are **not** claimed for SQLite.
> Production/self-hosted setups must use PostgreSQL.

> 🧪 No API keys? The LLM Harness runs in **simulated mode** and semantic search
> uses deterministic simulated embeddings — explore the whole control plane
> without spending a cent.

### D. Local workspace (Intelligent Workspace P0)

Authorize specific folders (never the whole computer), build a local index and search it offline:

```powershell
conciencia workspace add "C:\\work\\my-project"      # registers the root + project (idempotent)
conciencia workspace scan                          # inventory: files, size, sha256, language, category, bounded excerpts
conciencia workspace search "release checklist"    # local lexical search (SQLite FTS5, LIKE fallback)
conciencia workspace doctor                        # per-root checks: path, git, stack, metadata, index, project
conciencia workspace summary                       # observed facts / inferences / unavailable data + sources
```

Roots are explicit and revocable (`workspace remove`), secret-like files (`.env*`, keys, databases, logs) and
dependency/build directories are never indexed, and discovery never executes project code.
Design and evidence: `docs/workspace/` (capability matrix, gap analysis, ADRs, roadmap P1-P4).


### E. Workspace Hub (local dashboard, no Node.js)

```powershell
conciencia hub                                       # read-only dashboard on http://127.0.0.1:8791/
conciencia mcp token-create --label hub --kind hub   # token for the Hub (printed once)
```

The Hub is a single-file page served by the Python process itself — no frontend build, no account, no API
keys, no outbound network. Views: **Home · Workspace · Context · Intelligence · Mission Control · Connect**,
with `Ctrl+K` search, light/dark themes, `es/en/pt` and Essential / Operator modes. It is read-only, binds
to loopback and keeps the token in `sessionStorage` only (Sign out clears it). Hub tokens (`--kind hub`) are
separate from MCP tokens (`--kind mcp`). Screenshots: `docs/product/screenshots/`.
Connected workspace (device enrollment, sync push/pull, OAuth) is in progress and is never faked: the Hub
shows `remote: not_available` until a staging/Control Plane endpoint actually exists.

**Complete walkthrough** (web UI, CLI and API): [📖 docs/USAGE.md](docs/USAGE.md)

---

## 🎬 The flagship demo: Autonomous Lead Qualification

```
Lead enters system        →  Lead Hunter (Overpass/OSM)
      ↓
Research agent            →  company enrichment (website → email/tel)
      ↓
AI enrichment & scoring   →  LLM Harness (0-100 score, sector, questions)
      ↓
Human approval           →  review the qualified prospect
      ↓
Outreach agent           →  proposal PDF + email via MCP (SMTP/IMAP)
      ↓
CRM update               →  kanban, notes, events
      ↓
Audit trail              →  everything logged, traced and costed
```

The whole pipeline runs on the live demo — from raw lead to sent proposal,
with agents, tools, models, approvals, logs, cost and audit visible.

---

## Core concepts

- **Missions** — units of autonomous work (a lead to qualify, a feature to ship)
- **Agents** — 8 built-in roles (dev, ops, qa, pm, rd, comms, fin, admin), each
  with its own `SOUL.md` identity used as the system prompt
- **Workflows** — multi-step flows with approval gates and DAG task dependencies
- **LLM Harness** — multi-provider routing (DeepSeek, OpenAI, Anthropic, Google,
  OpenRouter, Ollama) with fallback, cost tracking and latency metrics
- **MCP** — attach external tool servers; built-in email server exposes
  `email_send`, `email_inbox`, `email_test` to agents
- **Control plane** — governance, policies, decisions, audit log, traces, costs
- **Command center** — Operator mode (full control) vs Client mode (results only)

---

## Architecture

<div align="center">

![Conciencia architecture](docs/architecture.svg)

</div>

```
CONCIENCIA
   │
┌──┼─────────┬────────────┐
BUILD      OPERATE      CONTROL
Agents     Missions    Governance
Tools      Workflows   Approvals
Models     Runtime     Audit
Skills     Execution   Observability
```

**Stack:** FastAPI · PostgreSQL · Redis · React + Vite + Tailwind · Docker · MCP
(stdio) · nginx (production entrypoint).

Full details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

---

## ✨ Features

- 🤖 **11 agents** with `SOUL.md` identities (8 core roles + 3 LeadHunter:
  research / classify / contacts), permissions ALLOW/DENY, full audit
- 🧠 **LLM Harness** — multi-provider (DeepSeek, OpenAI, Anthropic, Google,
  OpenRouter, Ollama), fallback, cost & latency tracking, token budgets
- 🔀 **Multi-Runtime agent execution** — generic, claude_code, codex, opencode,
  openclaw, mcp (secure subprocess runner, no shell)
- ⚙️ **Workflows + approval gates** — human-in-the-loop execution
- 🔀 **Task DAG** — dependencies with READY/ASSIGNED/BLOCKED states
- 📬 **Email module** — multi-provider (Gmail/Outlook/generic), IMAP read +
  SMTP send, encrypted credentials (Fernet), exposed as MCP tools
- 🔌 **MCP Tool Registry** — attach any stdio MCP server
- 🎯 **Lead Hunter Intelligence** — the flagship pipeline (see below)
- 📊 **Governance** — projects, sprints, metrics, reports, decisions
- 👤 **User memory** — persistent per-operator context
- 🖥️ **CLI `conciencia`** — same domain logic as web/API, zero duplicated code
- 🔒 **Security by default** — nginx-only exposure, internal Postgres/Redis,
  encrypted secrets, full audit

### 🎯 Lead Hunter Intelligence (F1-F11, spec complete ✅)

Full prospecting pipeline — hunt → enrich → rank → qualify → propose → deliver:

- **Discovery**: Overpass/OSM (no API key), configurable bbox, dedupe by
  normalized name/domain/phone, async jobs + APScheduler cron
- **NL search**: free-text interpretation + structured filters (country, region,
  city, category, industry, segment, online presence, min score)
- **Semantic search**: vector backend (InMemory / pgvector), real or simulated
  embeddings (OpenAI-compatible provider)
- **Score Intelligence**: 4 explainable scores — Search Relevance, Lead Score,
  Opportunity Score, Data Quality — with configurable weights and "why this
  match" reasons
- **Enrichment**: website scraping (email/phone, anti-junk) + AI agents
- **Proposals**: PDF generation + delivery by email/WhatsApp
- **Pipeline kanban**: new → contacted → qualified → proposal → won/lost
- **Exports**: CSV/JSON · **Saved searches & lead lists**

### 🖥️ CLI `conciencia`

```bash
# desde la raíz del repo (no desde otra carpeta)
pip install -e ./backend          # instala el entry point `conciencia`

conciencia health
conciencia search "empresas logísticas" --country PY --online website
conciencia leads list --status qualified
conciencia leads export --format csv --out leads.csv
conciencia lead inspect LEAD_ID     # full detail + reasons (LEAD_ID es un placeholder)
conciencia lead score LEAD_ID       # 4 explainable scores
conciencia lead enrich LEAD_ID      # enrich from website
conciencia hunt --industry distribuidoras
conciencia config get               # settings (get/set)
conciencia agents                   # catálogo de agentes
conciencia modules                  # catálogo de módulos
conciencia ask "investigar el mercado de logística"   # texto natural → propuesta de misión
conciencia mission list             # ver misiones existentes
conciencia mission inspect MISSION_ID   # detalle (MISSION_ID es un placeholder)
conciencia approve MISSION_ID STEP_INDEX  # human-in-the-loop
conciencia status
conciencia doctor
conciencia map
```

> ℹ️ Un comando por línea: no pegues separadores como `·` o `|` (causan errores de shell).

Full CLI reference: [docs/USAGE.md](docs/USAGE.md#4-uso-cli)

---

## 📸 Screenshots

<!-- TODO: add real screenshots (login, dashboard, missions, email, lead hunter) -->
_Coming soon — see the live demo meanwhile: https://app.conciencia.software_

---

## 🗺️ Roadmap

- **v0.6** — current: control plane + Lead Hunter Intelligence complete
  (F1-F11, 140 backend tests, DoD 21/21)
- **v0.7** — model/tool registry UI, source_records provenance, pgvector in prod
- **v0.8** — agent marketplace, more MCP servers
- **v1.0** — Conciencia Cloud (managed), enterprise integrations, teams

See [CHANGELOG.md](CHANGELOG.md), [docs/LEADHUNTER_INTELLIGENCE_PLAN.md](docs/LEADHUNTER_INTELLIGENCE_PLAN.md)
and open issues for details.

---

## 🤝 Community & Contributing

- [Contributing guide](CONTRIBUTING.md) — from 30-min good-first-issues to deep integrations
- [Issue templates](.github/ISSUE_TEMPLATE/) — bug, feature, docs
- [Security policy](SECURITY.md) — private vulnerability reporting
- Discussions, issues and PRs are welcome — we reply fast.

---

## 📄 License

[MIT](LICENSE) © 2026 Juan Andrés Escobar Vega

---

<div align="center">

*

</div>
