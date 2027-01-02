# WORKSPACE HUB ACCEPTANCE — Update 3.9 (P2)

Estado: **NO implementado como dashboard**. La capa de datos que necesita el Hub está implementada y verificada localmente; la UI en rama aislada del frontend **no se construyó** en este sprint (sin backend de staging no hay origen de datos real; construir contra producción está prohibido por el prompt).

## Lo que el Hub mostrará y la fuente ya disponible (probada localmente)

| Sección requerida | Fuente real | Estado |
|-------------------|-------------|--------|
| Overview | `daily_brief()` (CLI `conciencia home --json`, MCP `daily_brief`) | ✅ con backups, sync, devices (Update 3.9) |
| My Workspaces | `workspace_registry.list_roots()` (policy, uid, artifacts) | ✅ |
| Devices | `device_identity.list_devices()` | ✅ |
| Missions | `workspace_home()` → `missions_planned` / `missions_completed` con refs `M-<id[:8]>` | ✅ |
| Context Vault | `context_pack` + `context_get` | ✅ |
| Deliverables | `_recent_deliverables()` | ✅ |
| Backups & Recovery | `backup_service.list_backups()` (id, fecha, cifrado, portable, verify) | ✅ |
| Connections | `connection_service.list_connections()` | ✅ |
| Scheduler | `scheduler_service.list_schedules()` | ✅ |
| Security & Activity | `mcp_audit.jsonl` + `device_identity` + `audit_events` | ✅ (lectura) |

Estados vacíos / errores / preview de permisos: el `home --json` ya expone `devices_count=0`, `backups.count=0`, `sync.state=never`, `connect.remote=not_available` — los estados vacíos son derivables sin invención de datos.

## Por qué no hay UI todavía

- Requiere staging privado (P1) como origen de datos real; éste está **pendiente de aprobación** del owner.
- Alternativa recomendada (cuando se apruebe P1): rama `feat/workspace-hub-preview` en `conciencia-software` consumiendo un endpoint `GET /api/hub/overview` que devuelva el `daily_brief` extendido; identidad visual actual (componentes `components/site/*`); sin merge a `main`/`controlplane-web`.

## No simulado

No se presentaron datos ficticios como producción ni se creó una "otra aplicación desconectada".
