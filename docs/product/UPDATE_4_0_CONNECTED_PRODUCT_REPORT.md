# UPDATE 4.0 — First Connected Product: Workspace Hub & Digital Continuity

Base: `b9362c6` → rama `feat/intelligent-workspace-p0`. Commits: `e976ee3` (imagen/entrypoint staging + restore hardening), `d60865d` (Workspace Hub), más este informe.
Sin merge, sin publicación, sin DNS/nginx/firewall, sin producción, sin costos adicionales.

## Veredicto por componente

| Componente | Veredicto | Evidencia |
|------------|-----------|-----------|
| B. Correcciones previas | **GO** | imagen/entrypoint staging propios (sin gunicorn), tokens solo de staging, IP sanitizada, restore tolera WAL/SHM y conexiones activas |
| C. Staging privado | **GO (operativo y verificado)** | `conciencia-staging Up (healthy)`; MCP 401→200 con 8 tools; Hub 200/401; 116 MiB/512 MiB; producción sin reinicios; persistencia y rollback probados |
| D. Workspace Hub | **GO (primer slice read-only)** | UI con 10 secciones servida en `127.0.0.1:8791`, `/api/hub/overview` con datos reales de staging; 3 tests |
| E. Conciencia Connect | **NO-GO completo** | flujo local (`status/devices/logout`) OK; enrollment/sync remoto no implementados sobre staging |
| F. Context Vault & Sync | **NO-GO completo** | sync local por manifest v2 OK (3.9); falta endpoints de sync, cifrado por workspace y versionado remoto |
| G. MCP Gateway OAuth | **NO-GO OAuth** | tokens individuales con scopes/revocación/auditoría + Host/Origin + límites (3.9); **no** hay Authorization Code + PKCE ni validación con SDK oficial sobre HTTP |
| H. Two-device experiment | **PREPARADO para el owner** | runbook `TWO_DEVICE_OWNER_RUNBOOK.md` + bench local (3.9: RTO 11.7 s, 36.5 KB, LLM 0.0) |
| I. Product & Distribution | **borradores listos, sin publicar** | `PRODUCT_READINESS_4_0.md` |

## B — Correcciones previas (cerradas)

1. **Entrypoint**: `backend/Dockerfile` ejecuta `entrypoint.sh` → gunicorn :8000 (ignoraba el comando MCP). Nuevo `backend/Dockerfile.staging` + `backend/entrypoint.staging.sh`: solo deps core, `setup --local`, hub en background (:8791) y MCP en foreground (:8790). Compose actualizado y validado (`docker compose config` OK).
2. **Identidad/tokens de staging**: `CONCIENCIA_HOME=/data` en volumen propio; token en `/data/mcp_gateway_token` (0600) generado en el arranque; sin `.env` ni volúmenes productivos.
3. **IP operativa sanitizada** en docs de staging (`<mc-server-ip>`).
4. **Restore**: `_remove_sidecars()` borra `-wal/-shm/-journal` antes y después del swap atómico; `_replace_with_retry()` reintenta `os.replace` con `PermissionError` (conexiones SQLite activas en Windows) y falla con mensaje claro. Lock de restore ya existente.

## C — Staging funcional (real, en `mc-server`)

- Directorio `/opt/conciencia-staging` con clon de la rama (`d60865d`), `docker-compose.staging.yml`, scripts de verificación.
- Contenedor `conciencia-staging` healthy; red `conciencia-staging_net`; volumen `conciencia-staging_staging_data`; SQLite `/data/data/conciencia.db`.
- Puertos **solo loopback**: `127.0.0.1:8790` (MCP) y `127.0.0.1:8791` (Hub); acceso por túnel SSH.
- **MCP**: sin token 401; con token `ping` 200; `tools/list` = 8; `workspace_list` isError=false.
- **Hub**: `/` 200 (10 secciones), `/api/hub/overview` 401 sin token / 200 con token, `/health` 200.
- **Recursos**: 116.5 MiB / 512 MiB, CPU 0.03 %.
- **Producción**: `mission-control-backend-1` 25 h uptime, `db` 4 meses, `frontend` 9 días, `nginx` 3 meses, `redis` 4 meses, `webmcp-demo` 3 meses, `pilotcreative` 2 meses → **sin reinicios**.
- **Persistencia**: `docker restart` → health OK, token y DB persistentes; bootstrap idempotente.
- **Rollback**: `docker compose down` (0 contenedores) → `up -d` → healthy en ~10 s, volumen intacto. Rollback total documentado (no ejecutado para no borrar el staging).
- Evidencia completa: `STAGING_PRIVATE_ACCEPTANCE_4_0.md`.

## D — Workspace Hub (implementado)

`backend/app/services/hub_server.py` (stdlib, read-only) + CLI `conciencia hub [--host 127.0.0.1 --port 8791]`.
- SPA sin build con navegación: Overview, Workspaces, Devices, Context Vault, Missions (planned/completed separadas), Deliverables, Connections, Scheduler, Backup & Recovery, Security & Activity.
- `GET /api/hub/overview` = `daily_brief` real + workspaces, devices, context packs, schedules, connections, backups, auditoría MCP, sync.
- Auth bearer (store de tokens MCP; 401 sin token), Host allowlist (403), concurrencia limitada, estados vacíos explícitos ("sin datos todavía"), identidad visual sobria acorde a Conciencia.
- **Frontend local con túnel SSH**: el Hub se sirve dentro del entorno privado (no se conecta Vercel a un loopback).
- Tests: `tests/test_update40.py` (3 passed): secciones del HTML, 401/200 + datos reales + estados vacíos, Host inválido 403.

## E/F/G — Qué falta exactamente

- **E (Connect)**: faltan endpoints de staging `POST /devices/code` y `POST /devices/enroll`, página de autorización en el Hub, y credencial de alcance mínimo por workspace. Hoy: identidad y revocación local + `sync preview` desde manifest.
- **F (Sync)**: faltan endpoints `push/pull`, cifrado por workspace del lado cliente (modelo de claves aún no definido), versionado y detección de conflictos en servidor. Lo implementado: export/import manifest v2 con checksum, preview, idempotencia y auditoría local.
- **G (OAuth)**: falta Authorization Code + PKCE, metadata de recurso protegido, separación formal de identidades (usuario/dispositivo/cliente/workspace/tool) y validación con SDK oficial sobre HTTP + segundo cliente real. Hoy: bearer por token individual, scopes por herramienta, revocación y auditoría.

## H — Experimento de dos dispositivos (preparado)

`TWO_DEVICE_OWNER_RUNBOOK.md` con los 10 pasos, comandos Windows sin Docker (dos `CONCIENCIA_HOME`), y qué métricas anotar. Bench local previo (3.9): transferencia 36 502 bytes, RTO 11.71 s, 51 tablas, 2 misiones/2 deliverables/2 reportes verificados, `local_devices=0` en B, costo LLM 0.0.

## I — Product & Distribution (borradores, nada publicado)

`PRODUCT_READINESS_4_0.md`: propuestas README EN/ES, quickstarts Win/Linux/macOS, guía principiante, cambios website/ai.conciencia, storyboard de demo 90 s, material GitHub/AI Lounge/Show HN, flujo PyPI pendiente. Sin cobros/paywalls/registro/telemetría.

## Pruebas

- `tests/test_update40.py` → **3 passed** (Hub).
- Suite dirigida previa: update39 (13), update38 (8), update38_mcp (5), update37 (6), workspace_manifest → **36 passed** (corrida tras los cambios de restore: update39 **13 passed**).
- Verificación real en staging: `deploy/staging/verify_staging.sh` y `persistence_test.sh` (outputs en `STAGING_PRIVATE_ACCEPTANCE_4_0.md`).
- **CI remota no ejecutable** desde aquí (API de GitHub con token de sesión = 401). SHA validado localmente: `d60865d` (+ este informe).

## Problemas pendientes (sin ocultar)

1. Sin TLS en staging (solo loopback + túnel SSH); publicado queda prohibido hasta revisión de seguridad.
2. OAuth/PKCE, enrollment remoto y sync remoto sin implementar.
3. Hub read-only, sin escritura ni login de usuario final (usa bearer token).
4. CI remota sin verificar por falta de acceso API.
5. Bench P6 es local y mínimo (no mide corpus grandes ni latencia de red).

## Recomendación global

- **GO**: staging privado operativo, correcciones B, Hub read-only con datos reales, preparación del experimento de dos dispositivos y borradores de producto.
- **NO-GO** para declarar "conectado" (enrollment + sync remoto + OAuth) ni publicar/mergear.
