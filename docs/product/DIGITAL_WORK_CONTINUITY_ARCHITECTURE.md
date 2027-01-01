# Digital Work Continuity Architecture (Update 3.6)

Thesis: *your work should survive your computer, your IDE and your AI provider.*

## Layers (status legend: [E] implemented · [D] design)

| Layer | What | Status |
|---|---|---|
| Local core (CIW) | workspace registry (uid, policy), FTS5 index, onboarding, shell, MCP stdio (10 read-only tools) | [E] |
| Portable manifest | `conciencia.workspace.manifest` **v2** — projects, workspaces, context packs, missions, deliverables, agents, workflows, schedules, non-secret settings; checksum; secrets excluded; sections selection; path remap | [E] |
| Backups & restore | local SQLite backup + sha256 sidecar + integrity verify + restore preview/apply with automatic safety backup | [E] |
| Deterministic intelligence | insights (related remotes, duplicates, inactive), discovery, doctor, daily brief (`home`), workspace audit deliverable | [E] |
| Scheduler | local deterministic jobs, due-run idempotency (period_key unique), interruption recovery | [E] |
| Device identity | local device key (hash stored), fingerprint, revoke | [E] |
| Remote sync / Hub | accounts, enrollment, encrypted snapshots, selective sync | [D] only |
| MCP gateway (HTTP) | authenticated Streamable HTTP gateway | [D] only |

## Continuity flow (local, verified pieces)

```
workspace add → scan → doctor/search → manifest export (v2) → [other machine: setup → import preview → apply → scan]
backup create → verify → restore preview → restore apply (safety backup automatic)
schedule add --kind workspace.audit → run → Deliverable FINAL (real data, sha256, LLM cost 0)
```

## Invariants

- Local Free: no account, no API key, no telemetry, no Docker.
- Secrets never leave the machine (excluded by field name **and** textual redaction).
- Nothing outside authorized roots is read; revocation purges index + derived context packs.
- G1–G4 untouched. SQLite ≠ PostgreSQL concurrency claims.

## Owner acceptance scenario (H) — steps

1. Notebook: `workspace add` + `scan` + `onboard`; `backup create`; `workspace export --out manifest.json`.
2. Simulated device loss: drop the local DB (keep backups/manifest only).
3. New PC: install wheel → `setup --local` → `workspace import manifest.json --apply` (with `--remap` if paths differ) → `workspace scan` → `restore apply <backup>` for DB state → `home` shows packs/missions/devices.
4. Continue a mission (`mission create/plan/run`, approvals) and query via MCP (`conciencia mcp serve`).
5. Measure: restore time, preserved rows, conflicts, bytes, errors. (Pending owner run with real data; local pieces validated by tests.)
