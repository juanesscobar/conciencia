# Gap Analysis — Vision 2027 vs current product (v0.6.1 + P0)

Each gap: what the strategy asks, what exists today, and what this P0 does (or defers).

## P0 gaps (priority for this mission)

| # | Gap (strategy) | Before | P0 change | Status |
|---|---|---|---|---|
| G1 | Workspace registry & isolation per project/client | No authorized-root concept; only a DB `Project` table not linked to paths | `workspace_roots` table + `workspace add/list/remove`; roots are explicit and revocable; revoked roots are purged from the index and excluded from search | ✅ done |
| G2 | Discovery of authorized folders, repos, stacks, runtimes | `init` wrote `.conciencia/` but registered nothing | `workspace add` (refuses home/drive/system roots) + `scan` (exclusions, symlink skip, limits), `detect_stack` (markers), `git_facts` (branch/head/dirty, read-only git) | ✅ done |
| G3 | Inventory of files, modules, resources | None | `workspace_artifacts` (rel_path, size, mtime, sha256, language, category, bounded excerpt) + `project_inventory` | ✅ done |
| G4 | Local lexical + metadata search | Only lead-hunter / semantic workspace retrieval | `workspace search` (SQLite FTS5 with LIKE fallback, parametrized, token-quoted), filters by root/project/category; results carry path, version hash, snippet | ✅ done |
| G5 | Deterministic categorization | Advisory only | Extension + filename rules → category (code/docs/config/test/data/other) and language | ✅ done |
| G6 | Project diagnosis | Only environment `doctor` | `workspace doctor` per root: path, readable, git, metadata, stack, index, project; READY/DEGRADED/BLOCKED/NOT_INITIALIZED | ✅ done |
| G7 | Summaries with real source references | `ask` summary showed duplicated milestones and marked completed missions as pending; `coverage: full` was misleading | `summarize_work`: pending excludes completed/cancelled missions, lists deduplicated, `coverage_scope` states the true scope; new `workspace summary` separates **observed / inferred / unavailable** with `sources[]` | ✅ done |
| G8 | Consistency between init / project list / summary / outcome / evidence | `init` did not register project → `project list` empty; mission outcome empty; approval prompt asked to confirm before validating actor | `init` now registers the workspace root + project; `demo` persists `Mission.outcome` with digest + a `Deliverable` linked in `evidence_ids`; `approve` validates actor before any prompt | ✅ done |
| G9 | Verifiable mission deliverables | Demo completed with empty outcome, 0 signals/evidence | Demo report deliverable with sha256 digest (external_id) + deterministic content; mission.outcome.digest | ✅ done (simulated missions) |
| G10 | CLI & install without registration/API keys | ✓ already (v0.6.1) | Kept; new `workspace` commands use the same local SQLite profile | ✅ preserved |

## Gaps NOT addressed in P0 (deferred, by design)

| Gap | Why deferred | Phase |
|---|---|---|
| MCP server (stdio, read-only) with 2 real clients | P1 scope; needs protocol pin + security review | P1 |
| Optional LLM synthesis for summaries | Rules-first is enough for P0; LLM must be opt-in with explicit scope | P1 |
| Resume flow / ContextPack from workspace search results | Needs context pack versioning + export format | P1 |
| Connectors contract (Meta / Hetzner / GitHub) | P2 scope; no real credentials in tests | P2 |
| Portable workspace manifest (export/import, preview, secrets excluded) | P4 scope; depends on stable P0 entities | P4 |
| Vector/semantic search over workspace | Evaluate only if FTS5 recall is insufficient (strategy §09) | P1/P2 spike |
| Filesystem watchers (`watchdog`) | Re-scan is explicit; watchers add background complexity | P1 opt-in |
| Non-technical UX / Home local UI | Post-validation | P2+ |
| Cloud sync / managed features | Premium future, explicitly not a requirement | P4+ |

## Risks carried forward

1. **Index freshness** — the index is a snapshot; changes are visible after `workspace scan` (P1: incremental opt-in watcher).
2. **Scale** — FTS5 + per-file excerpt is fine for a few thousand files; limits (`max_files`, `max_bytes`, `truncated`) are explicit and surfaced.
3. **Isolation** — roots are explicit and single-user local; no OS-level sandbox against another local process (documented in security assessment).
4. **MCP boundary** — not implemented; read-only contract drafted in ADR-0004 (must never expose arbitrary filesystem reads).
