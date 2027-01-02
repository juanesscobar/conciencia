# Final Release Reconciliation — update3.3.1

## 1. publish.yml reconciled (v0.6.1 → v0.7.0)

Merged origin/release/v0.6.1-developer-experience (56a93b6) into eat/intelligent-workspace-p0 (merge commit
745dd1d); the conflict in .github/workflows/publish.yml was resolved in favour of 56a93b6's hardened workflow
(replacing the earlier 4b3a947 variant; no duplicated work). Controls preserved:

- **Opt-in**: ars.PUBLISH_ENABLED == 'true' gate on publish-pypi and github-release; dry-run remains default.
- **Tag ↔ version + ancestry**: Verify release tag and ancestry (tag == vVERSION, git merge-base --is-ancestor HEAD origin/<default>, checkout etch-depth: 0).
- **Audit in workflow**: Audit wheel and sdist (both archives) before install verification.
- **Checksums**: sha256sum -c SHA256SUMS.txt in publish job.
- **Isolation**: exactly 1 wheel + 1 sdist copied to publish-dist/; SBOM/checksums/provenance never uploaded.
- Publication remains disabled by default.

## 2. Documentation audit + sanitization

Audited docs/control-plane/CAP-2027-001/ (+21 evidence files) and the release/workspace/product docs pack.
Sanitized automatically: **3 operational IPv4 → 203.0.113.10**, **3 emails → redacted@example.invalid**,
**11 user paths → <user>**, **1 fixture-token placeholder → ghp_<REDACTED_FIXTURE>**.
Kept intentionally: public GitHub repo slug in canonical URLs and the PyPI trusted-publisher Owner field (required
for the owner to configure publishing; no secrets).

## 3. Historical exposure (evaluated, NOT rewritten)

git log -S across docs/backend/frontend/scripts: 46.62.196.151 appears in **12 commits**, Iron Toto in **13**,
Pc juan in **2**, juane@ in **0**. No history rewrite, branch deletion or force-push was performed — owner decision
whether to purge history (script exists: workspace skill secret-history-purge).

## 4. workspace export/import round-trip (two isolated local environments)

Env A (CONCIENCIA_HOME=homeA): setup --local → workspace add → scan → onboard → workspace export --out.
Env B (CONCIENCIA_HOME=homeB, fresh): setup --local → import (preview: applied=False) → import --apply.
Result: preview applied: False | apply created: {'projects': 1, 'workspaces': 1, 'settings': 0, 'context_packs': 1} B workspaces: 1 | B projects: 1 ['proj']

Found & fixed during the round-trip: project duplication in B (imported project + dd_root's _ensure_project with
utoflush=False) → added db.flush() before the roots loop. Search in B returns 0 until workspace scan
(the index is a machine-local derived cache, not part of the manifest — by design).

## 5. v0.7.0b1 closure

PEP 440 pre-release version applied coherently: pyproject, CLI_VERSION, API fallback, frontend package.json, README
badge → **0.7.0b1** (test_dx_v061 + test_iw006 updated). Test run: 63 passed (manifest + shell/router + dx).
Connect (manifest H0.1) and Scheduler (design) remain incremental.

## 6. PR #4 merge recommendation

**GO for merge of PR #4 (v0.6.1)** once the CI run for 56a93b6 on elease/v0.6.1-developer-experience is green
(workflow-only change; no code paths touched). Not merged, no tag, no publish, PUBLISH_ENABLED untouched.
