# Terminal UX Acceptance (Update 3.6, Phase B)

`conciencia home` redesigned with Rich (`Panel` header + compact sections), preserving `--json`.

## Content

Header panel: `Conciencia <version> | <state> | roots N | artifacts N | packs N`.
Then: Device (name + fingerprint prefix, Connect remote status) · Current project · Workspaces table (label, policy) ·
Related projects · Pending (approvals, active missions) · active missions · Diagnostics (per root state) ·
recent changes (top 5) · Runtimes · upcoming maintenance · Quick actions (with source) · quick command hints.

## Compatibility

- `--json`: unchanged schema (adds `context_packs`), `deterministic: true` — scripts unaffected.
- Windows/Linux/macOS: Rich `Console` adapts to terminal width; when stdout is not a TTY or `NO_COLOR` is set,
  Rich emits plain text (no ANSI).
- No AI required; every value comes from local services (`workspace_registry`, `workspace_intelligence`,
  `scheduler_service`, `device_identity`, `capability_readiness`).

## Fixes included

- **Unicode**: header/section separators use ASCII-safe `|`/`-` (no emoji dependency); console reconfigured to UTF-8.
- **Renamed repo aliases**: `normalize_remote` maps `github.com/juanesscobar/mission-control` →
  `github.com/juanesscobar/conciencia` (local/clone relations still detected).
- **Truncated duplicate count**: `workspace_insights` now reports `duplicates_total` (full count from DB) while the
  detailed list remains capped at 20 entries.

## Tests (`tests/test_update36.py`)

- `test_home_ui_and_json`: JSON has `context_packs` + `deterministic`; human output contains `conciencia home` panel
  and `Workspaces`.
- `test_alias_normalization_maps_renamed_repo`; `test_insights_reports_duplicates_total`.
