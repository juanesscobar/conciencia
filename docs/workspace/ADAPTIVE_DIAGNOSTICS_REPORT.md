# Adaptive Developer Diagnostics — Report (Phase D)

`conciencia workspace onboard <path> [--json|--out FILE.md] [--no-context-pack]`
plus `workspace doctor`.

## Improvements in this round

- **Monorepos / nested subprojects (IW-004)**: `workspace_registry.detect_stack(path, max_depth=2, max_projects=30)`
  walks subdirectories (skipping dot dirs, symlinks, `node_modules`, `.git`, venvs, build dirs) and returns:
  `markers[]` (dir + marker + stack), `stacks[]` (union), `projects[]` (per-dir stacks), `nested_projects`.
  Stacks recognized from manifests: python (pyproject/requirements/setup.py), node (package.json),
  typescript (tsconfig), go, rust, java, php, docker (Dockerfile/compose), make.
- **Stacks for FastAPI/React** are inferred from manifests (FastAPI appears as python + dependency names in
  `dependency_manifests`; React as node dependency name) — labelled as *inferred from manifest*, not observed at runtime.
- **Onboarding report sections** (from earlier round, still current): stack, dependency manifests (names,
  `requires-python`, node engines), architecture top-level map, configuration files/CI (names only),
  development requirements (declared + `which` detection of python/node/npm/git/docker/uv/pip),
  test/build commands **detected and never executed** (`executed: false`), security observations
  (`.env` present warn, contents never read), optional ContextPack (with `root_id`), next actions,
  `observed / inferred / unavailable`.

## Honest gaps (not yet implemented)

- Required configuration **variable names** are not yet cross-checked against environment (only file presence is reported).
- Installed tool **versions** are not probed (only presence via `which`); a `--version` subprocess probe is pending.
- The explicit three-dimension matrix (project requirements × machine capabilities × user goal) is partially present:
  report includes requirements + detected tools + next_actions, but not a scored "satisfied/missing" table per requirement.
- No scripts executed, no dependency installation, no project modification (rule preserved).
