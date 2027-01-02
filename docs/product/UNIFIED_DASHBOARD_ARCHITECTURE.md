# UNIFIED DASHBOARD ARCHITECTURE — Update 4.1

## Objetivo

Un solo Workspace Hub que sirva a **Conciencia Local** (sin cuenta, sin API keys, sin Node en runtime) y a **Conciencia Connected** (Control Plane en `ai.conciencia.software`), compartiendo contratos API, sistema de diseño y componentes — sin duplicar lógica de negocio ni servicios.

## Capas

```
┌──────────────────────────── clientes ────────────────────────────┐
│  Hub embebido (Python stdlib, hub_page.py)  ← runtime local       │
│  Preview Next.js (conciencia-software, rama preview) ← web       │
│  MCP clients (STDIO / HTTP)                                       │
└───────────────────────────────┬──────────────────────────────────┘
                                │  API v1 (JSON, bearer token)
┌───────────────────────────────▼──────────────────────────────────┐
│  app/services (fuente única de verdad, read-only si aplica)       │
│  workspace_registry · workspace_service · workspace_intelligence  │
│  device_identity · backup_service · context_pack · scheduler      │
│  → hub_server.build_overview()  = agregado para el Hub            │
└───────────────────────────────┬──────────────────────────────────┘
                                │
        ┌───────────────────────┼────────────────────────┐
        ▼                       ▼                        ▼
   Datos locales          Datos exportados         Datos sincronizados
   (SQLite, CONCIENCIA_HOME)  (manifest.json v2)   (autorizados · futuro Control Plane)
```

## Contrato API (v1)

| Endpoint | Método | Auth | Respuesta |
|----------|--------|------|-----------|
| `/health` | GET | no | `{ok, service}` |
| `/` | GET | no | HTML del Hub (single-file SPA) |
| `/api/hub/overview` | GET | `Authorization: Bearer <token>` | agregado (ver abajo) |

`overview` (campos estables; crece por adición, nunca por renombre):
`state{status,roots,artifacts}`, `current_project`, `workspaces[]`, `devices[]`, `devices_count`, `context_packs`, `context_packs_list[]`, `missions_planned[]`, `missions_completed[]`, `recent_audits[]`, `recent_deliverables[]`, `connections[]`, `schedules[]`, `backups{count,latest}`, `sync{state,last_sync_at,remote}`, `audit[]`, `diagnostics[]`, `recent_changes[]`, `recommended_actions[]`, `connect{remote,policies}`, `generated_at`.

- **Códigos**: `200` ok · `401` sin token/ inválido · `403` Host no permitido · `404` ruta · `413` cuerpo grande · `503` concurrencia saturada.
- **Versionado**: el prefijo `/api/hub/v1` es el objetivo; el Hub actual expone `/api/hub/overview` por compatibilidad (alias estable).
- **Solo lectura**: ningún endpoint muta estado. Las acciones (scan, audit, backup, sync) son comandos CLI y se muestran como *quick actions* copiables.

## Modos de ejecución

| Modo | Cómo se sirve | Node | Datos | Auth |
|------|---------------|------|-------|------|
| **Local (embebido)** | `conciencia hub` → stdlib `ThreadingHTTPServer` en `127.0.0.1:8791` | ❌ no | SQLite local | bearer local (`$CONCIENCIA_HOME/mcp_gateway_token` o token individual) |
| **Staging privado** | contenedor `conciencia-staging`, puertos loopback 8790/8791, túnel SSH | ❌ no | SQLite del volumen de staging | bearer de staging |
| **Preview integrado** | rama preview de `conciencia-software` (Next.js) | build time | sintéticos o túnel autorizado | sesión de Control Plane (futuro) |

## Por qué el Hub no exige Node.js

La experiencia local debe funcionar con `pip install -e ".[recovery]"` y nada más. El Hub embebido es **una página HTML + fetch** servida por el propio proceso Python: sin bundler, sin CDN, sin assets externos, sin build. El frontend Next.js se reserva para el dashboard público (Control Plane) y se compila en su pipeline, no en la máquina del usuario.

## Separación de datos (regla dura)

1. **Local** — todo lo que el usuario tiene en `$CONCIENCIA_HOME`. Nunca sale sin consentimiento.
2. **Exportado** — `manifest.json` (metadatos sin secretos, `secrets_excluded: true`, límites declarados).
3. **Sincronizado** — subconjunto autorizado por workspace/policy (futuro `sync push/pull`).
4. **Administrado por el Control Plane** — usuarios, cuentas, políticas, auditoría central.

El Hub local **no** conoce las capas 3 y 4: muestra `connect.remote = not_available` y `sync.state = never` hasta que existan.

## Rendimiento y seguridad

- Concurrencia limitada (semáforo 6), timeout 20 s, body sin POST (solo GET).
- Host allowlist (anti DNS rebinding) y `X-Content-Type-Options: nosniff`, `Cache-Control: no-store`.
- Token nunca en query string ni en logs; sólo header `Authorization`.
- El HTML es autocontenido (escapado en JS con `esc()`), sin `eval` ni HTML de terceros.
