# PRIVATE STAGING ACCEPTANCE — Update 4.0 (evidencia real)

Fecha: 2027-01-02 (UTC). Host: `mc-server` (IP omitida a propósito, ver sanitización). Commit desplegado: **`d60865d`** (rama `feat/intelligent-workspace-p0`).

## Ejecución autorizada

El owner ratificó (Update 4.0 §A) la ejecución del staging privado: `/opt/conciencia-staging`, contenedor/red/volumen/SQLite propios, `127.0.0.1:8790` (MCP) y `127.0.0.1:8791` (Hub), 512 MB / 0.5 CPU, sin DNS/nginx/firewall, sin costos.

## Correcciones previas aplicadas (B)

1. **Compose ↔ entrypoint**: el compose anterior usaba `backend/Dockerfile` que ejecuta `entrypoint.sh` → gunicorn en :8000 e ignora el comando MCP. Corregido con imagen liviana propia `backend/Dockerfile.staging` + `backend/entrypoint.staging.sh` (solo deps core, bootstrap `conciencia setup --local`, hub en segundo plano y MCP en primer plano).
2. **Identidad/tokens solo de staging**: `CONCIENCIA_HOME=/data` dentro del volumen `conciencia-staging_staging_data`; el token se genera en `/data/mcp_gateway_token` (0600) al primer arranque; no se monta `.env` ni credenciales productivas.
3. **IP operativa sanitizada** en documentación de staging (reemplazada por placeholder).
4. **Restore endurecido**: elimina sidecars `-wal`/`-shm`/`-journal` antes y después del swap, y hace `os.replace` con reintentos si otra conexión SQLite mantiene la DB abierta (Windows).

## Evidencia real (outputs de verificación en el host)

### Despliegue
```
Container conciencia-staging  Started
docker ps: conciencia-staging Up (healthy) 127.0.0.1:8790-8791->8790-8791/tcp
logs: [staging] bootstrap (idempotent) ... / [OK] token del gateway: /data/mcp_gateway_token
```

### Aislamiento y estado
- Red: `conciencia-staging_net` (propia) · Volumen: `conciencia-staging_staging_data` (propio) · DB: SQLite en `/data/data/conciencia.db` (684 032 bytes tras bootstrap).
- Puerto publicado: `127.0.0.1:8790` y `127.0.0.1:8791` **solo loopback** (`ss -ltnp` muestra `127.0.0.1:8790`).
- Producción: contenedores `mission-control-*` y `pilotcreative-*` con uptimes sin cambios (backend 25 h, frontend 9 días, db 4 meses, nginx 3 meses, redis 4 meses, webmcp 3 meses). **Cero reinicios**.

### Healthchecks
```
{"ok": true, "service": "conciencia-mcp-http", "protocol": "2025-06-18", "tools": 8}
{"ok":true,"service":"conciencia-hub"}
```

### MCP HTTP autenticado
| Prueba | Resultado |
|--------|-----------|
| `POST /mcp` sin token | **401** |
| `POST /mcp` + `Authorization: Bearer <token>` (`ping`) | **200** `{"result": {}}` |
| `tools/list` | **8** herramientas read-only |
| `tools/call workspace_list` | **isError=false** |

### Workspace Hub
| Prueba | Resultado |
|--------|-----------|
| `GET /` | **200** (HTML con las 10 secciones) |
| `GET /api/hub/overview` sin token | **401** |
| `GET /api/hub/overview` con token | **200**, JSON con `state.roots`, `workspaces`, `devices`, `missions_planned`, `missions_completed`, `recent_deliverables`, `connections`, `schedules`, `backups`, `audit`, `sync` |
| `GET /health` | **200** `{"ok":true,"service":"conciencia-hub"}` |

### Consumo real de recursos
```
conciencia-staging mem=116.5MiB / 512MiB cpu=0.03%
```
(bootstrap inicial ~64 MiB; tras levantar hub + MCP ~117 MiB, muy por debajo del límite).

### Persistencia
- `docker restart conciencia-staging` → health ok, **token persistido** (mismo valor), DB en volumen intacta.
- Bootstrap idempotente (re-ejecuta `setup --local` sin duplicar datos).

### Rollback probado
- `docker compose down` → 0 contenedores `conciencia-staging`; `docker compose up -d` → healthy de nuevo en ~10 s; volumen preservado (`volume_present: 1`).
- Rollback completo documentado (down -v + `rm -rf /opt/conciencia-staging`) no ejecutado para no borrar el staging activo.

## Pendientes / limitaciones

- Staging sirve HTTP en loopback (sin TLS): el acceso es por túnel SSH (`ssh -L 8790:127.0.0.1:8790 -L 8791:127.0.0.1:8791 mc-server`). No hay endpoint público.
- No se ejecutó CI remota (API de GitHub con token de sesión devuelve 401); la validación fue la suite local dirigida. SHA validado localmente: `d60865d`.
- El Hub es read-only y consume el `daily_brief` real del staging; no tiene formularios de escritura (fuera de alcance).
