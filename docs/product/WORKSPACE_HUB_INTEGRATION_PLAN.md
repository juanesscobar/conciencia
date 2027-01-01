# Workspace Hub — Integration Plan (update 3.4)

## Audit of ai.conciencia.software (observed)

- Lives in the `conciencia-software` repo: `main` → landing `conciencia.software`; `controlplane-web` → `ai.conciencia.software`
  (Next.js `app/`, `components/`, `data/`, `db/`, `lib/`). Auth components exist in-repo (server routes) and should be
  **reused** for Hub login instead of adding a second auth stack.
- No evidence of device enrollment, manifests, snapshots or sync cursors → those remain **[D] design**.

## Incremental integration map

| Hub capability | Local source (implemented) | Gap |
|---|---|---|
| Workspace registry | `workspace_roots` (+ `uid`, `policy`), `workspace add/list/remove` | link to Hub account id [D] |
| Authorized devices | `local_devices` (`connect devices`) | enrollment codes + pubkey [D] |
| Summary & selected inventory | `workspace summary`, `project_inventory`, `workspace recent` | "selected inventory" stored as manifest section (exists) |
| Last sync | `sync preview` (`remote: not_configured`) | cursors/snapshots [D] |
| Related missions | `mission list`, `mission inspect` | `Mission.workspace_id` [D] |
| Health | `workspace doctor` | — |
| Audit history | `audit_events` | export to Hub [D] |

## Local vertical slice (H2) — status

Ready to assemble from existing commands today (no Hub deploy, no cloud):

```
conciencia workspace add <path>          # registro de workspace
conciencia connect devices               # dispositivo autorizado (local)
conciencia workspace summary --json      # resumen + inventario seleccionado (indexados)
conciencia workspace doctor --json       # estado y salud
conciencia mission list --json           # misiones relacionadas
conciencia sync preview --json           # "ultima sincronizacion": none (local-only)
# historial: audit_events via API/DB
```

Proposed next slice command: `conciencia hub dashboard [--json]` composing those outputs into one local view
(estimate 1–2 days); no network; reuses `workspace_summary`, `device_identity`, `audit_events`.
