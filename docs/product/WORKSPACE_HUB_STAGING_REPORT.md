# WORKSPACE HUB STAGING REPORT — Update 3.8 (P2)

Estado: **BLOQUEADO en la parte de staging** (requiere aprobación de infraestructura, ver `STAGING_INFRASTRUCTURE_REPORT.md`). La capa de datos que consumirá el Hub **sí está implementada y probada** localmente.

## Lo que el Hub debe mostrar y su fuente real (ya disponible)

| Sección Hub | Fuente canónica | Estado |
|-------------|-----------------|--------|
| Devices | `device_identity.list_devices()` / MCP `device_status` | listo |
| Workspaces | `workspace_registry.list_roots()` + policy | listo |
| Context Packs | `context_pack` + `context_get` | listo |
| Missions | `workspace_service.workspace_home()` → `missions_planned` / `missions_completed` (Update 3.8) | listo |
| Deliverables | `workspace_intelligence._recent_deliverables()` (Update 3.8) | listo |
| Backups | `backup_service.list_backups()` (id, sha256, tamaño, cifrado, portable) | listo |
| Estado de sincronización | `sync preview`/`connect` local (no remoto) | local; remoto bloqueado |
| Permisos | `workspace_registry` policy por root | listo |

Endpoint agregado recomendado para el Hub (no expuesto aún): `GET /api/hub/overview` que devuelva el `daily_brief` extendido. Hoy el mismo payload ya se obtiene por CLI (`conciencia home --json`) y por MCP (`daily_brief`), verificado en `tests/test_update38.py::test_home_separates_planned_completed_audits_and_deliverables`.

## Incremento P5 aplicado a la experiencia diaria (`conciencia home`)

- Misiones **planeadas** y **completadas** se muestran en secciones separadas.
- Se listan **auditorías recientes** (`type=workspace-audit`) y **deliverables** recientes con su `external_id`.
- Nombres duplicados de misión se desambiguan con su **ref estable** (`M-<id[:8]>`), nunca con un contador.
- `workspace audit` ahora reporta: nombre único (`Workspace Audit NNN`, sin colisiones), estado de misión/run, **costo LLM total** (0.0), `simulated=false`, **ruta del reporte** y **evidence_ids**.

## Por qué no hay UI de Hub todavía

Construir la página en `conciencia-software` sin un backend de staging accesible obligaría a apuntar al backend productivo (prohibido: "no modificar producción", "no exponer bases productivas"). Se preparó el plan de página en una rama preview (sección Devices/Workspaces/Missions/Deliverables/Backups read-only, consumiendo `/api/hub/overview`), pendiente de las aprobaciones de P1.
