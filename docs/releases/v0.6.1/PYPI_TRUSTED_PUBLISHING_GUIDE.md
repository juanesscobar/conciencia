# PyPI Trusted Publishing — owner checklist (v0.6.1)

Prepared for the owner. **Nothing was published or registered by the agent.** All steps below are
actions on `pypi.org` and GitHub settings (owner account required).

## 0. Prerequisites

- [ ] PyPI account with 2FA enabled (Trusted Publishing requires it).
- [ ] Confirm the PyPI project name is still free:
      `https://pypi.org/pypi/conciencia-platform/json` → **404** (checked 2027-01-01: 404, available).
      Also free: `conciencia` → 404 (reserved for a possible future CLI package).
- [ ] Confirm the repository's current GitHub slug: the repo was renamed
      `juanesscobar/mission-control` → **`juanesscobar/conciencia`** (old URLs redirect).
      Use the **current** name in every field below.

## 1. Create a *pending publisher* (first publication of a project that does not exist yet)

PyPI requires a "pending publisher" when the project is not registered yet. Once the first
trusted-publishing upload succeeds, the project exists and the publisher becomes a normal one.

1. Log in to <https://pypi.org> as the owner account.
2. Open <https://pypi.org/manage/account/publishing/> → **"Add a new pending publisher"**.
3. Fill exactly:

| Field | Value |
|---|---|
| PyPI Project Name | `conciencia-platform` |
| Owner | `juanesscobar` |
| Repository name | `conciencia` |
| Workflow name | `publish.yml` |
| Environment name | `pypi` |

4. **Add publisher** → done. No API tokens are created or stored.

## 2. GitHub repository configuration

1. Settings → **Environments** → *New environment* → `pypi`
   - [ ] Required reviewers: `juanesscobar` (this is what makes every upload an explicit approval)
   - [ ] Deployment branches and tags: *Selected branches and tags* → add tag rule `v*`
          (and optionally branch `release/v0.6.1-developer-experience` while testing)
2. Settings → **Environments** → `release`
   - [ ] Required reviewers: `juanesscobar`
   - [ ] Deployment branches and tags: tag rule `v*`
3. Settings → **Secrets and variables → Actions → Variables** → *New repository variable*
   - [ ] `PUBLISH_ENABLED` = `true` **only when you decide to publish** (the workflow checks it).
4. `publish.yml` must exist on the **default branch** (`v2-refactor`) before `workflow_dispatch`
   can be triggered from the Actions tab. Merge the release branch first (draft PR #4).
   Tag pushes (`v*`) work from any branch once the file is on the tagged commit.

## 3. Publication (explicit, owner only)

Two equivalent ways; both require the `pypi` environment approval:

- **Tag (recommended for the first release):**
  ```bash
  git checkout v2-refactor && git pull
  git tag -a v0.6.1 -m "Conciencia Platform v0.6.1" && git push origin v0.6.1
  ```
  The workflow builds, audits, generates SBOM/checksums, attests provenance, then waits for
  environment `pypi` approval before uploading.
- **Manual dry-run first** (no publish): Actions → *Release (manual, disabled by default)* →
  *Run workflow* on the branch with `dry_run = true` (default). Publishing requires `dry_run = false`
  **and** `PUBLISH_ENABLED=true`.

## 4. Verify after publishing

```bash
pip index versions conciencia-platform              # expect 0.6.1
python -m venv "$HOME/cvenv" && "$HOME/cvenv/bin/python" -m pip install conciencia-platform==0.6.1
"$HOME/cvenv/bin/conciencia" setup --local && "$HOME/cvenv/bin/conciencia" doctor && "$HOME/cvenv/bin/conciencia" demo
```

- [ ] <https://pypi.org/pypi/conciencia-platform/0.6.1/json> shows version `0.6.1`.
- [ ] The PyPI file page shows **Trusted Publishing** provenance/attestation for the wheel and sdist.
- [ ] `sha256sum` of the downloaded files equals `backend/dist/SHA256SUMS.txt` from the CI run
      (workflow artifact `conciencia-platform-release-dryrun`).
- [ ] `pip install "conciencia-platform[web]"` etc. resolve (extras published with metadata).

## 5. Rollback / unpublish

- PyPI does not allow re-uploading the same version. If 0.6.1 must be withdrawn:
  <https://pypi.org/manage/project/conciencia-platform/releases/> → *Delete* (yanks/deletes the release)
  and publish `0.6.2` from a new commit/tag.
- Y**ank** (not delete) is preferred when a version is broken but already pinned by users.

## 6. What is already prepared in the repo

- `.github/workflows/publish.yml` — build + clean-venv verify + SBOM + checksums + audit, PyPI OIDC
  publish job (environment `pypi`), SLSA provenance attestation, draft GitHub Release (environment
  `release`), versioned Docker build (no registry push).
- `.github/workflows/ci.yml` → job `release-artifacts` — the same build/audit/SBOM/install-from-sdist
  pipeline executed as a **dry-run** on every push (nothing is published).
- `scripts/audit_wheel.py` (wheel + sdist audit), `scripts/generate_sbom.py` (CycloneDX 1.5),
  `backend/requirements-core.lock` (26 pinned core packages).
