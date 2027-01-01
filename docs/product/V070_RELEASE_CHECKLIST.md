# Release Checklist — v0.6.1 (stable) and v0.7.0 (beta)

## CI evidence (green)

| Commit | Run | Result |
|---|---|---|
| `c93bd79` (HEAD) | `53203478119` | **success 8/8** (backend, frontend, docker-quickstart-smoke, release-artifacts, cli-clean-install ubuntu/windows/macOS) |
| `7d12e0d` | `53203411500` | success 8/8 |
| `834ef3e` | `53200934411` | 7/8 (release-artifacts failed → fixed in 7d12e0d without weakening the secret audit) |

## Wheel / sdist audit (v0.7.0)

- wheel `conciencia_platform-0.7.0-py3-none-any.whl` — 447 416 B, 215 files → **clean**
- sdist `conciencia_platform-0.7.0.tar.gz` — 455 810 B, 304 files → **clean**
- CI `release-artifacts` rebuilt both, audited, built wheel **from the sdist**, installed in a clean venv and ran
  `setup --local` + `doctor` (READY) + `demo` (ok) — success.

## PR #4 — v0.6.1 review and merge checklist (owner)

Branch: `release/v0.6.1-developer-experience` → base `v2-refactor`, **draft**. Status: unmerged, ready for review.
Evidence pack: `docs/releases/v0.6.1/` (BASELINE, DX_AUDIT, IMPLEMENTATION_REPORT, TEST_EVIDENCE,
CLEAN_INSTALL_BENCHMARK, RELEASE_READINESS, RELEASE_NOTES, RELEASE_NOTES.es, VALIDATION_REPORT, FINAL_RELEASE_CLOSURE,
PYPI_TRUSTED_PUBLISHING_GUIDE, LAUNCH_ANNOUNCEMENT, WINDOWS_RETEST, QUICKSTART_LANDING_PATCH).

1. [ ] Review PR #4 diff; confirm local suite (508 passed / 4 skipped) and CI runs referenced in FINAL_RELEASE_CLOSURE.
2. [ ] Merge PR #4 into `v2-refactor` (owner action; squash recomedado).
3. [ ] Configure PyPI **pending publisher** (project `conciencia-platform`, owner `juanesscobar`, repo `conciencia`,
       workflow `publish.yml`, environment `pypi`) — see PYPI_TRUSTED_PUBLISHING_GUIDE.md.
4. [ ] GitHub environments `pypi` and `release` with required reviewers; variable `PUBLISH_ENABLED=true` only when ready.
5. [ ] Create tag `v0.6.1` from the merge commit and push → `publish.yml` builds, attests, waits for `pypi` approval →
       publishes to PyPI; draft GitHub Release with artifacts.
6. [ ] Verify: `pip download conciencia-platform==0.6.1` + sha256 vs `SHA256SUMS.txt`; PyPI page shows provenance.
7. [ ] Post-publish 3-OS install: run (or trigger) a matrix `pip install conciencia-platform==0.6.1` on Ubuntu,
       Windows and macOS + `conciencia setup --local && conciencia doctor && conciencia demo`
       (the `publish.yml` verify step + `ci.yml` matrix can be pointed at the released version).
8. [ ] Update README badge / CHANGELOG link; announce only after verification (LAUNCH_ANNOUNCEMENT copy is ready).

## Stacked PR for v0.7.0 (owner)

- Base: `release/v0.6.1-developer-experience` (NOT v2-refactor until #4 merges) ← head `feat/intelligent-workspace-p0`.
- GitHub API returns 401 with the session token → **manual create**:
  `https://github.com/juanesscobar/conciencia/compare/release/v0.6.1-developer-experience...feat/intelligent-workspace-p0`
- After #4 merges, retarget the stacked PR to `v2-refactor`.

## Prerelease versioning (PEP 440)

- Current branch version: `0.7.0` (final-style). For a beta on PyPI use a PEP 440 pre-release: **`0.7.0b1`**
  (or `0.7.0rc1` for release candidate): `pip install conciencia-platform==0.7.0b1` or `--pre`.
- Ordering: `0.6.1 < 0.7.0b1 < 0.7.0rc1 < 0.7.0`. Publishing `0.7.0b1` does NOT block publishing `0.7.0` later.
- If beta is distributed: set `pyproject.version = 0.7.0b1`, `CLI_VERSION = 0.7.0b1`, update the version test, tag `v0.7.0b1`,
  and state "beta" in the release notes. Owner decision; not applied yet.

## Release hardening applied to `publish.yml` (update3.3)

- `PUBLISH_ENABLED == 'true'` is now an **effective condition** for `publish-pypi` and `github-release`
  (in addition to tag/workflow_dispatch dry_run=false). Publication stays disabled by default.
- New step **"Verify release tag matches package version"** (tag `vX.Y.Z` must equal pyproject version).
- The build job now audits **wheel and sdist** (`audit_wheel.py *.whl *.tar.gz`).
- New step **"Stage only distributable packages (wheel + sdist)"**: only `.whl`/`.tar.gz` go to `publish/`;
  SBOM, checksums and provenance files are never staged for upload (`packages-dir: publish`).
