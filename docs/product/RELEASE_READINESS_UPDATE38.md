# RELEASE READINESS — Update 3.8

Fecha: 2027-01-01 · Rama: `feat/intelligent-workspace-p0` · Sin merge, sin publicación, sin despliegue.

## Resumen ejecutivo

- **P0 Backup Security Closure**: CERRADO (código + tests).
- **P1 Infra discovery**: auditoría read-only HECHA; **staging NO creado** (requiere aprobación de DNS/nginx/recursos).
- **P2 Workspace Hub**: capa de datos lista; UI **bloqueada** por staging.
- **P3 Connect enrollment E2E**: **bloqueado** (pasos web/HTTPS).
- **P4 MCP Gateway**: implementado localmente (Streamable HTTP + bearer + allowlist read-only), testeado por HTTP; **no desplegado**.
- **P5 Daily UX & Mission Continuity**: implementado y testeado.
- **P6 Acceptance Gates**: parcial — gates locales demostrados; gates de staging y dos dispositivos **no**.

## Gates

| Gate | Estado | Evidencia |
|------|--------|-----------|
| Entorno staging operativo | **NO** — bloqueado (aprobación owner) | `STAGING_INFRASTRUCTURE_REPORT.md` |
| Dos dispositivos sintéticos vinculados | **NO** — requiere staging | `DEVICE_ENROLLMENT_E2E.md` |
| Context Pack sincronizado y recuperado | Local sí (manifest v2 + restore) / remoto no | `TWO_DEVICE_SYNC_EVIDENCE.md` |
| Misión recuperada como estado seguro | Sí (import ⇒ `draft`, schedules off) | `tests/test_update37.py` |
| Acceso MCP autenticado | Sí local (HTTP 401 sin token / 200 con token) | `tests/test_update38_mcp.py` |
| Revocación efectiva | Local sí; extremo a extremo no | `device_identity.revoke_device` |
| Ausencia de acceso cruzado entre cuentas | No demostrado (requiere staging) | — |
| Backup cifrado integral verificado | Sí | `BACKUP_SECURITY_ACCEPTANCE.md`, `tests/test_update38.py` |
| Producción intacta | Sí: ningún comando de escritura en `mc-server`; solo lecturas | `STAGING_INFRASTRUCTURE_REPORT.md` |
| G1–G4 preservados | Sí: sin cambios en gates/aprobaciones | — |

## Cambios de código en esta iteración

- `backend/app/services/backup_service.py`: bundle Fernet (DB+reportes), scrubbing de texto en todas las tablas, desactivación de estado activo en portable y al restaurar, restauración verificada de reportes, sin residuos en fallo de cifrado.
- `backend/cli.py`: passphrase sin eco (`--encrypt` / `--passphrase-stdin`, se elimina `--passphrase`), `home` con planeadas/completadas/auditorías/deliverables, `workspace audit` con nombre único + costo + ruta de reporte + evidence, nuevo `mcp serve-http`.
- `backend/app/services/mcp_server.py`: herramientas read-only `daily_brief`, `device_status`.
- `backend/app/services/mcp_http.py` (**nuevo**): gateway MCP Streamable HTTP read-only con bearer token.
- `backend/app/services/workspace_service.py`, `workspace_intelligence.py`: separación planned/completed, refs estables, desambiguación de nombres duplicados, audits y deliverables recientes.
- `backend/pyproject.toml`: extra `recovery = ["cryptography>=42.0"]`.
- Tests nuevos: `backend/tests/test_update38.py` (8), `backend/tests/test_update38_mcp.py` (5).

## Suite dirigida

```
81 passed, 333 warnings in 24.89s
```

(`test_update38`, `test_update38_mcp`, `test_update37`, `test_workspace_manifest`, `test_shell_router`, `test_workspace_p0`, `test_connect_scheduler`)

## Recomendación

- **GO** para el slice local: backups cifrados/portables verificados, gateway MCP HTTP local read-only autenticado, UX diaria separada y auditoría determinista.
- **NO-GO** para declarar staging operativo, Hub en preview, enrollment E2E, dos dispositivos sincronizados ni MCP público: requieren tu aprobación de infraestructura (ver checklist en `STAGING_INFRASTRUCTURE_REPORT.md`) y un endpoint HTTPS.
- Merge y publicación siguen requiriendo aprobación explícita.
