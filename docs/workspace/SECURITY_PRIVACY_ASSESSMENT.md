# Security & Privacy Assessment — Intelligent Workspace P0

Scope: the two new tables (`workspace_roots`, `workspace_artifacts`), `workspace_registry` service and the seven
`conciencia workspace` CLI commands. Baseline platform controls (G1–G4, approval RBAC, secrets handling) were not modified.

## 1. Threats considered and mitigations

| Threat | Control implemented | Verified |
|---|---|---|
| Scanning outside authorized scope | Every scan/search/summary/doctor path joins `workspace_roots.active = 1`; roots exist only after explicit `workspace add`; no default root, no home/whole-disk scan | `test_revoked_root_is_not_searchable`, `test_add_root_refuses_home_and_missing_paths` |
| Path traversal / symlink escape | Roots canonicalized with `Path.resolve()`; symlinks are skipped during scan (`entry.is_symlink()` → excluded); results contain `rel_path` built by `Path.relative_to(base)`; searching never opens arbitrary user-provided paths | unit tests (scan skips symlinked entries by design); code review |
| Secret files indexed | Exclusion patterns: `.env*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*/id_ed25519*`, `*.db`, `*.sqlite*`, `*.bak`, `*.log`, `.tracking_sync_token`; dot-directories skipped | `test_scan_indexes_files_and_skips_excluded_and_secrets` (`.env`, `server.pem` skipped) |
| SQL / FTS injection | All SQL uses bound parameters (`text()` + `:q`, `:rids`); FTS tokens are quoted and `"` stripped; LIKE fallback uses SQLAlchemy `.ilike()` expressions | `test_search_is_safe_with_quotes_and_operators` |
| Command execution via discovery | No project code is executed. `git` is invoked as an argument list (`subprocess.run([...], timeout=4)`), never a shell, only read-only subcommands (`rev-parse`, `symbolic-ref`, `log -1`, `status --porcelain`) | code review |
| Data leakage between projects/roots | Results filtered by active root; optional `--project` filter resolves to root IDs; revoked root's artifacts and FTS rows are deleted | tests + code |
| Large/unbounded scans (DoS/env) | `max_files=20 000`, `max_bytes=50 MB`, per-file read cap 256 KiB, excerpt cap 1 200 chars, hash cap 1 MiB, `truncated` flag surfaced; iterative walk (no recursion depth issue) | `test_scan_respects_max_files_limit` |
| Sensitive data sent externally | None: no network calls, no LLM, no telemetry in any workspace command (simulated runtime only when `conciencia demo` is used) | code review |
| Index as authority | Index is derived cache: revoke deletes it; scan rebuilds it; governance tables untouched | implementation |

## 2. Privacy properties

- **Local-first**: all data stays in the local SQLite database (`$CONCIENCIA_HOME/data/conciencia.db`); nothing is transmitted.
- **No account / no API key**: workspace commands work in the `setup --local` profile.
- **Bounded excerpts**: only the first 1 200 chars of text-like files (≤256 KiB read) are stored; binary files store metadata only.
- **Hashes**: `sha256` computed for files ≤1 MiB (provenance/version handle; not a security control).

## 3. Residual risks / accepted limitations

1. **Local DB is not encrypted** — the index may contain snippets of sensitive-but-indexed documents. Recommendation:
   OS full-disk encryption; the DB is per-user under `$CONCIENCIA_HOME`. Documented.
2. **Snapshot freshness** — a file modified after a scan is not re-validated on read; search results show the snapshot's
   mtime/hash. A stale snippet is possible until the next `workspace scan`.
3. **TOCTOU between scan and use** — excerpts are copies; nothing is executed from the index.
4. **Repo detection relies on `git` in PATH** — if missing, doctor reports `git: degraded` (never crashes).
5. **User-chosen roots are trusted** — if the user registers a folder containing secrets under non-standard names,
   those could be indexed. Exclusion list covers common patterns only.
6. **Single-user local model** — no OS-level isolation between local processes sharing the same `$CONCIENCIA_HOME`.
7. **P1 MCP boundary** — not implemented. Contract (ADR-0004): STDIO, read-only tools, opaque IDs, no path parameters,
   every call re-checks `workspace_roots.active`; never forward third-party tokens; no write/execute tools in P1.

## 4. Governance preservation

- G1–G4 modules and tables untouched.
- `conciencia approve` change is a strict tightening: approver identity is validated **before** the interactive
  confirmation prompt (fail closed).
- No new execution/action path was added; no write access to project files.

## 5. Redaction hygiene

- Evidence in this pack contains no secrets or passwords (the local admin generated password is never printed in tests
  or docs).
- `workspace summary` and `doctor` outputs contain paths and git refs only — no file contents.
