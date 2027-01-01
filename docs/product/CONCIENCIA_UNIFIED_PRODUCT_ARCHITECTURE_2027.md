# Conciencia Unified Product Architecture 2027

Status legend: **[E]** exists (verified in code/evidence) · **[P]** partial · **[D]** designed (not implemented) · **[H]** hypothesis.

## Product family

| Component | What it is | Status |
|---|---|---|
| **CIW** — Conciencia Intelligent Workspace | Local CLI + shell + FTS5 index + onboarding + read-only MCP server | [E] v0.7.0-dev on `feat/intelligent-workspace-p0` (unmerged) |
| **MCP server** | `conciencia mcp serve` (stdio, read-only, 10 tools) | [E] tests; 1 real client connected (Claude Code) |
| **AI Control Plane** (`ai.conciencia.software`) | Web control plane (Next.js app in `conciencia-software` repo, branch `controlplane-web`) | [E] site exists; capabilities audit [P] (see WORKSPACE_HUB_ARCHITECTURE.md) |
| **Mission Control** (`mission-control` repo) | Mission engine + governance G1–G4 (approvals, budget, action authorization, outbox/leases/fencing) | [E] backend 66 PG tests; CLI; FastAPI; React UI |
| **Workspace Hub** | Multi-device, multi-workspace sync/identity layer above CIW | [D] design only (this pack) |
| **Specialized services** | Lead Hunter, Email MCP, WebMCP, Economics, Growth modules | [E] inside mission-control; not productized |

## Unified layered model

```
 S urfaces      CLI (conciencia) · Shell · MCP clients · (later) Workspace Hub UI · AI Control Plane
 ─────────────  ─────────────────────────────────────────────────────────────────────────────────
  Core (CIW)    workspace registry · FTS5 index · onboarding · shell router · read-only MCP
  Governance    Mission engine · G1 atomicity · G2 budget · G3 ActionAuthorization · G4 reliable execution
  Hub (design)  Identity · Devices · Workspaces · Manifests · Snapshots · Selective sync · Context packs
  Storage       local SQLite (per user)  ·  optional remote object store (Hub, design)
```

## Policies (per workspace, explicit)

| Policy | Data leaves machine? | Status |
|---|---|---|
| `local-only` (default) | No. Everything in `$CONCIENCIA_HOME` | [E] |
| `connected` | Metadata/queries only when the user invokes a cloud capability | [D] |
| `synchronized` | Encrypted manifests/snapshots to the user's Hub space | [D] |
| `managed` | Org policies/audit; self-hosted or managed deployment | [D] (depends on Workspace Hub + AI Control Plane integration) |

## Invariants

1. Local profile needs no account, no API key, no telemetry, no Docker. [E]
2. Nothing outside explicitly authorized roots is read; secrets redacted from excerpts. [E]
3. Governance G1–G4 unchanged by UX/distribution work. [E]
4. Hub/sync never uploads file content, secrets or source code by default. [D] — enforced by manifest keys allowlist.
