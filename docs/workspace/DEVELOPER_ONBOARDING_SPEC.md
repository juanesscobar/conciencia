# Developer Project Onboarding — Specification (Phase E)

Command: `conciencia workspace onboard <path> [--out FILE.md] [--json] [--context-pack/--no-context-pack]`
Service: `app/services/workspace_onboarding.py`. **Read-only with respect to the target folder.** Never executes
project scripts, never reads secret file contents (only notes presence).

## Workflow (reusable, ordered, deterministic)

| Step | Output | Evidence rule |
|---|---|---|
| 1. Path validation | canonical path, label | `observed` |
| 2. Stack discovery | markers (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `Dockerfile`, compose, Makefile) → stacks | `inferred` (from marker files) |
| 3. Dependency manifests | declared deps per ecosystem (node/python), `requires` (python/node/go), bounded (≤ 80 names) | `observed` |
| 4. Configuration diagnosis | config files present (`.env` presence noted, content never read), CI paths, `.git`, `.gitignore` | `observed` |
| 5. Architecture overview | top-level dirs with file counts (bounded 5 000/entry, 25 dirs) + root files (≤ 40) | `observed` |
| 6. Development requirements | declared runtime versions + tools detected via `shutil.which` (python/node/npm/git/docker/uv/pip) | `observed` |
| 7. Test/build instructions | commands **detected, not executed** from `package.json scripts` (test/build/dev/start/lint), `Makefile` targets | `observed` + explicit `executed: false` |
| 8. Runtime compatibility | pointer to `conciencia runtime --json` (static preflight) | no execution |
| 9. Security observations | `.env` present (warn, content unread), missing `.gitignore` (info), sensitive filenames never indexed (info) | `observed` |
| 10. Context pack | `ContextPack` (`target="onboarding"`, content = full report) persisted in local DB; id returned | optional (`--no-context-pack`) |
| 11. Next actions | deterministic recommendations (register+scan, review detected commands, document missing test/build) | deterministic |
| 12. Unavailable | explicit list: git facts (not a repo), manifests missing, `.conciencia` metadata missing | `unavailable` |

## Safety rules

- No script execution of any kind (true for the entire command).
- Manifests read with a 128 KiB cap; malformed TOML/JSON is reported as a warning, never a crash.
- Secret files are never read or printed; only presence booleans are reported.
- The only write is the optional local `ContextPack` row in the Conciencia DB.

## Evidence (synthetic test repository)

`tests/test_mcp_p0.py::test_onboarding_report_is_read_only_and_structured` & `test_onboarding_context_pack_and_cli`:
- synthetic project with `package.json` (scripts test/build, react dependency, node engine), `pyproject.toml`
  (requires-python >=3.11, httpx), `.env`, `src/main.py`
- report contains: `mode: read-only`, stacks `node`+`python`, deps `react`, `requires.python == ">=3.11"`,
  commands `test -> jest` / `build -> vite build`, `executed: false`, `env_present` security observation,
  `next_actions`, `unavailable` entries; target folder unchanged after the run (file list identical)
- `workspace onboard --json` creates a `ContextPack` (`target == "onboarding"`); `--no-context-pack` returns
  `context_pack: null`; markdown rendering contains all sections; missing path → error exit 1.

## Limits / next steps

- Python dependency parsing uses `tomllib` (PEP 621 only); `setup.cfg`/`requirements-dev.txt` are listed but not parsed.
- Full architecture graphs / symbol indexes are out of scope (P2+).
- Optional LLM interpretation stays off; the report is deterministic.
