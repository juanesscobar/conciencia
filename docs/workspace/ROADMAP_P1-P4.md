# Roadmap P1–P4 — design and backlog (NOT implemented in this mission)

Vision reference: `CONCIENCIA_INTELLIGENT_WORKSPACE_2027.md`.
P0 (delivered): workspace registry, authorized-root discovery, inventory, local FTS5 search, categorization,
diagnosis, summary with sources, consistency fixes, verifiable deliverable, CLI without registration/keys.

---

## P1 — Conciencia MCP (stdio, read-only) + resume

**Goal.** Expose the Core read-only capabilities to MCP clients so a client can search a workspace, read a summary,
inspect a mission, without leaving its own tool.

**Design constraints (ADR-0004).** STDIO first; read-only; opaque IDs; no path parameters; every call resolves
through `workspace_roots.active`; logs only to stderr; no third-party token forwarding; Streamable HTTP deferred.

### Backlog
| ID | Item | Acceptance |
|---|---|---|
| P1-1 | `conciencia mcp serve` (stdio) with tools: `workspace_search`, `workspace_summary`, `workspace_doctor`, `project_inventory`, `runtime_status`, `context_get`, `mission_list`, `mission_inspect`, `connection_status` | tools return the same JSON as CLI `--json`; schema pinned (`mcp` SDK version locked); logs on stderr |
| P1-2 | Permission re-check per call | revoking a root makes `workspace_search` return zero results without restart |
| P1-3 | Two independent MCP clients tested (e.g. a script client + one real client available locally) | transcript/fixtures in evidence pack; hostile-text fixture; unknown tool → structured error |
| P1-4 | Optional LLM synthesis in `workspace summary` | off by default; explicit flag + explicit provider; output marked `simulated`/`llm`; sources always shown |
| P1-5 | Resume flow: context pack from search results (`context export`) | pack versioned, refs + hash, expires_at; no content outside active roots |
| P1-6 | Incremental watcher (opt-in, reconciliation) | `workspace scan --watch` optional; re-scan remains the default |
| P1-7 | Alembic migration for `workspace_roots` / `workspace_artifacts` (PostgreSQL) | additive revision; `alembic upgrade head` on a disposable PG; no stamping from metadata |

## P2 — Conciencia Connect (connector contract)

**Goal.** Extensible API/MCP connector contract separated into: **collect** → **deterministic analysis** → optional
LLM interpretation → **action execution** (only via G3/G4 authorization).

### Backlog
| ID | Item | Acceptance |
|---|---|---|
| P2-1 | `Connector` contract (manifest: id, provider, auth kind, scopes, capabilities, read/write separation) | schema validated; no credentials in the contract |
| P2-2 | Reference connectors (read-only first): GitHub (repos, commits, CI), Meta Marketing API (campaign audit), Hetzner Cloud API (inventory/diagnostics) | tests use fixtures / fake credentials only; real API calls out of scope without approval |
| P2-3 | Deterministic analyzers per connector (pure functions over collected snapshots) | snapshot hash recorded; analysis reproducible offline |
| P2-4 | Optional LLM interpretation | opt-in, budgeted, sources cited |
| P2-5 | Action proposals go through `authorization_service` + budget | no connector can execute without G3/G4 |

## P3 — Intelligent Execution (optional providers, runtimes, agents)

**Goal.** Optional LLM providers, external runtimes, agents, teams, workflows and harnesses on top of existing G1–G4.

### Backlog
| ID | Item | Acceptance |
|---|---|---|
| P3-1 | Simulated vs real provenance everywhere (`simulated: true`, cost $0 vs real cost) | summary/doctor/report label both clearly |
| P3-2 | Workspace-aware mission context (context pack from search results) | mission uses refs with hashes; approval shows payload |
| P3-3 | Real read-only audit missions (e.g. "audit this repo without changing it") | budget reservation, approval gate, deliverable with digest, evidence |
| P3-4 | Runtime capability contract (`installed/authenticated/adapter_supported/enabled/can_execute`) surfaced in `doctor` | presence in PATH ≠ can_execute |
| P3-5 | Never weaken G1–G4 for convenience | governance suites stay green (PG) |

## P4 — Portable Workspace (manifest export/import)

**Goal.** Versioned, portable manifest to export/import: projects & repositories, preferences, selected context,
non-sensitive settings, agent definitions, workflows & harnesses, connection references, environment requirements.
**Secrets excluded by default.** Restore only with preview + explicit authorization.

### Backlog
| ID | Item | Acceptance |
|---|---|---|
| P4-1 | `conciencia workspace export --out manifest.json` | versioned schema; `secrets: excluded` marker; no credentials, tokens, `.env` |
| P4-2 | Import with preview + authorization | dry-run diff, explicit confirm, never overwrite user secrets |
| P4-3 | Schema versioning + migration | v1 manifest readable by future versions |
| P4-4 | Remote sync / backup | explicitly future premium, not a P0–P4 requirement |

---

## Suggested immediate next step

P1-1/P1-2/P1-3 (MCP stdio read-only + revoke test + two clients) on a new isolated branch, then P1-7 (Alembic revision)
before enabling the workspace feature on PostgreSQL deployments.
