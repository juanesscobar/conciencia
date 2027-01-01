# Architecture Decision Records — Intelligent Workspace (P0)

Status: accepted for P0 implementation (2027-01-01). Scope is the isolated branch `feat/intelligent-workspace-p0`.

---

## ADR-0001 — Authorized roots are the unit of scope (no automatic scanning)

**Context.** The strategy requires "Do not scan the whole computer automatically" and "no access outside authorized
roots". The product has no concept of an authorized folder today.

**Decision.**
- New table `workspace_roots`: `id, project_id, label, path (canonical absolute), kind (project|folder),
  active, exclude_globs, stats, created_at, last_scanned_at`. One row per explicitly registered folder.
- `add_root()` canonicalizes the path (`Path.resolve`), refuses filesystem roots, the user home directory,
  `$HOME`'s parent, and system directories (`%SystemRoot%`, `Program Files`, `/etc`, `/usr`, ...).
- Every read/search/diagnosis path joins through `workspace_roots.active = 1`. Revoking (`workspace remove`) sets
  `active=false` and deletes the derived index rows (`workspace_artifacts` + FTS rows).
- `kind="project"` also ensures a `Project` row (the `init ↔ project list` consistency fix); `kind="folder"`
  requires no project.

**Consequences.** Nothing outside a registered root can be read by the workspace features. The registry is
single-user/local (no multi-tenant ACL). Roots are additive; re-adding the same canonical path is idempotent.

---

## ADR-0002 — The artifact index is a derived cache (SQLite FTS5, LIKE fallback)

**Context.** Search must work offline, without an API key, fast enough for local corpora, and must never need a
new database service.

**Decision.**
- `workspace_artifacts` stores metadata per file: `root_id, rel_path, size, mtime, sha256 (≤1 MiB), language,
  category, content_excerpt (bounded, first 256 KiB read / 1200 chars stored)`.
- `workspace_fts` (FTS5, `unicode61`) is created lazily on SQLite; the query is tokenised and quoted, parameters are
  bound. When FTS5 is unavailable (or non-SQLite backend), search falls back to `LIKE` over path + excerpt.
- Categories are deterministic: extension + filename rules (`test_*`, `*.test.*` → `test`; code/docs/config/data/other).
- Scanning: `os.scandir`-based walk, iterative, skips symlinks, dot-directories, `node_modules`, `.git`, venvs,
  caches, build dirs (`EXCLUDED_DIRS`) and secret-like files (`.env*`, `*.pem`, `*.key`, `*.p12`, `id_rsa*`,
  `*.db`, `*.sqlite*`, `*.bak`, `*.log`, `.tracking_sync_token`). Limits: `max_files` (20 000),
  `max_bytes` (50 MB), `max_excerpt`; `truncated` is reported when a limit is hit.
- Re-scan replaces the rows of that root (idempotent, no duplicates).

**Consequences.** Index is always rebuildable; deleting rows never loses user data. FTS5 is an optimisation, not a
requirement. A changed file becomes visible after the next `workspace scan` (P1: opt-in incremental watcher).
Hashes are provenance/version handles (`SourceRef`), not a security control.

---

## ADR-0003 — Summaries separate observed facts, inferences and unavailable data

**Context.** I03 showed the previous summary duplicated milestones, reported mission-creation events of completed
missions as pending work, and labelled `coverage: full` (misleading). The strategy requires "los resúmenes
distinguen hechos observados, inferencias y datos no disponibles" and real source references.

**Decision.**
- `work_service.summarize_work` (used by `ask`):
  - pending work only for missions whose status is not terminal (`completed/cancelled` excluded, using
    `item.metadata.status`);
  - every section deduplicated;
  - new `coverage_scope` string states explicitly: local workspace events only (git in cwd + DB records),
    not a full-disk/full-history scan.
- New `workspace_registry.workspace_summary()` returns three explicit groups:
  - `observed`: roots (path, artifacts, last scan, stacks, git facts), missions (counts, pending, recent),
    deliverables, signals, evidence;
  - `inferred`: e.g. "stack inferred from marker files";
  - `unavailable`: e.g. "git facts unavailable (not a git repository)", "artifact index empty (run scan)";
  - `sources[]`: `{kind: filesystem|git|database, ref}`.
- Git facts are read-only queries (`rev-parse`, `symbolic-ref`, `log -1`, `status --porcelain`) with a timeout;
  no repository code is executed.

**Consequences.** A reader can tell facts from guesses and knows what was not observed. No LLM is involved.

---

## ADR-0004 — Deliverables are persisted, verifiable artifacts; MCP is read-only and scoped (design)

**Context.** A mission with `status=completed` and empty `outcome` was presented as success (I03). Strategy:
"Los entregables verificables… no outcome vacío presentado como éxito". MCP is P1 but its boundary must be decided
now to avoid later rework.

**Decision (implemented for simulated missions).**
- When `conciencia demo` completes: `Mission.outcome` gets a deterministic JSON document
  (`summary, steps, cost_usd, simulated, verified, digest`) and a `Deliverable` row (`type=report`,
  `status=final`, `external_id=sha256[:16]`, `url=mission://<id>`) is created and linked into
  `Mission.evidence_ids`. The digest is `sha256` of the canonical outcome JSON.

**Decision (MCP contract for P1, not implemented in P0).**
- STDIO only; **read-only** tools with opaque IDs; no filesystem browsing tool; every call resolves through
  `workspace_roots.active`; no tool accepts an arbitrary path.
- Candidate tools: `workspace_search`, `workspace_summary`, `workspace_doctor`, `project_inventory`,
  `runtime_status`, `context_get`, `mission_list`, `mission_inspect`, `connection_status`.
- Streaming HTTP requires identity/scopes and is deferred; the server must never forward third-party tokens.

**Consequences.** Deliverables are auditable artifacts in the DB (with digest), matching the "evidence-first"
principle. MCP in P1 inherits the same scope rules from ADR-0001 without a new permission model.

---

## ADR-0005 — Schema strategy: additive tables, no migration tooling change

**Context.** v0.6.1 established: SQLite local profile uses `Base.metadata.create_all` at bootstrap; PostgreSQL
production uses Alembic revisions; the bootstrap never stamps Alembic.

**Decision.** Two additive tables (`workspace_roots`, `workspace_artifacts`) are registered in `app.models`
so SQLite (`conciencia setup --local`) creates them automatically. For PostgreSQL deployments an additive Alembic
revision is required before enabling the feature there (P0 note: **not part of this commit** to keep the change
minimal and PostgreSQL migration/testing out of this local-scope mission; tracked in the roadmap and
`RELEASE`-style follow-up). No existing table or column is modified.
