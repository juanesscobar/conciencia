# RELEASE READINESS — Update 3.9

Base: `ab2b412` → rama `feat/intelligent-workspace-p0`. Sin merge, sin publicación, sin producción.

## GO / NO-GO por fase

| Fase | Veredicto | Motivo |
|------|-----------|--------|
| **P0 Security Closure** | **GO** | 9/9 puntos con código + tests de regresión (13 tests en `test_update39.py`); bug real de colisión de id de backup corregido; límites documentados (scrubbing heurístico, no se afirma "libre de secretos") |
| **P1 Private Staging** | **NO-GO (pendiente de aprobación)** | Compose + README con diff, riesgos y rollback listos; ejecutar en `mc-server` requiere tu aprobación explícita |
| **P2 Workspace Hub** | **NO-GO** | Sin staging no hay origen de datos real; UI no construida para no apuntar a producción |
| **P3 Conciencia Connect** | **GO parcial local / NO-GO remoto** | `status/devices/logout` y revocación local OK; `login`, `sync push/pull` requieren staging |
| **P4 Selective Sync** | **GO parcial local / NO-GO remoto** | Manifest v2 con preview/checksum/idempotencia/auditoría y exclusión de sensibles verificado; sync contra servidor bloqueado |
| **P5 MCP Gateway** | **GO local / NO-GO público** | Tokens individuales con alcance y revocación, auditoría, Host/Origin, límites; verificado por HTTP en tests. Sin handshake con clientes oficiales sobre HTTP ni OAuth interactivo |
| **P6 Digital Work Recovery** | **GO (experimento local)** | Bench con dos perfiles: RTO 11.71 s, 36 502 bytes transferidos, 0 dispositivos transferidos, LLM 0.0; RPO = último backup |
| **P7 Developer Experience** | **GO parcial** | `home` amplía backup/sync/devices; JSON y secciones previas preservados |
| **P8 Product & Distribution** | **NO-GO (no iniciado)** | Sin cambios en README/web/demo; sin paywalls/telemetría |

## Verificación ejecutada

- `tests/test_update39.py`: 13 tests (P0 1-9, MCP HTTP Host/Origin/concurrencia, tokens/auditoría).
- `tests/test_update38.py` (8), `tests/test_update38_mcp.py` (5), `tests/test_update37.py` (6) re-ejecutados tras reescribir `backup_service` y `mcp_http`.
- `scripts/bench_two_device.py` ejecutado end-to-end (resultados en `%TEMP%\conciencia_two_device_bench.json`).
- Guardia/test previos: no se tocaron G1–G4 ni auth.

## Pendientes que necesitan decisión del owner

1. Autorizar la ejecución de staging privado (`deploy/staging/README.md`).
2. Autorizar rama preview del frontend `conciencia-software` (sin merge) cuando exista staging.
3. Definir OAuth interactivo (authorization code + PKCE) para clientes web (ChatGPT/Claude web).
4. Merge/publicación: siguen requiriendo aprobación explícita.

## Limitaciones registradas (sin ocultar)

- Scrubbing de texto es heurístico; no hay garantía absoluta de ausencia de secretos en un portable.
- El bench P6 es una corrida local mínima; no mide corpus grandes ni latencia de red.
- El gateway HTTP aún no valida handshake con SDK oficial sobre HTTP ni con clientes de terceros.
- `P1`/`P2`/`P3-remoto` son bloqueos de autorización, no de código.
