# UPDATE 3.9 — Connected Workspace, Secure Synchronization & Digital Work Continuity

Implementación: `feat/intelligent-workspace-p0` (desde `ab2b412`). Sin merge, sin publicación, sin despliegue en producción, sin DNS/nginx.

## P0 — Security Closure → CERRADO (código + 13 tests de regresión)

Detalle completo en `SECURITY_CLOSURE_REPORT.md`. Resumen:

1. **Host/Origin MCP HTTP** con allowlist + regex loopback (anti DNS rebinding / cross-origin) → 403.
2. **Límites**: cuerpo 200 KB (413), timeout 20 s (504), concurrencia máxima 8 (503).
3. **Safety backup cifrado** al restaurar bundles cifrados (misma passphrase).
4. **Compactación segura** del SQLite portable (`secure_delete` + `wal_checkpoint(TRUNCATE)` + `VACUUM`); test busca los bytes del secreto en el archivo.
5. **Hashes de reportes** verificados en cifrados (bundle) y no cifrados (directorio); mismatch ⇒ verify falso y restore rechazado.
6. **Integridad autenticada del manifest** (HMAC-SHA256; clave de passphrase o archivo local 0600).
7. **Validación estricta de nombres/rutas** (regex allowlist + validación de miembros tar).
8. **Restore seguro**: lock exclusivo (`O_EXCL`), aplicación sobre DB temporal + `os.replace`, sin residuos ni daño a la DB viva ante interrupción.
9. **Sin reactivación histórica**: `_disable_active_state` en todo restore (portable o no).

Bug real detectado y corregido: colisión de id de backup en el mismo segundo (el backup cifrado no tiene `.db`; `_unique_target` lo reutilizaba y sobrescribía el `.bundle.enc`). Ahora `_stem_taken()` contempla todas las variantes.

## P1 — Private Staging → PREPARADO, NO EJECUTADO (aprobación owner)

- `deploy/staging/docker-compose.staging.yml` + `deploy/staging/README.md` (diff exacto, riesgos, rollback < 30 s).
- Aislamiento: contenedor/red/volumen/DB SQLite propios, `CONCIENCIA_HOME=/data`, bind `127.0.0.1:8790`, `mem_limit 512m`, `cpus 0.5`, healthcheck, logs rotados.
- No se toca nginx compartido, DNS, firewall, DB ni `.env` de producción. Detalle: `PRIVATE_STAGING_ACCEPTANCE.md`.

## P2 — Workspace Hub → NO IMPLEMENTADO (bloqueado por P1)

Fuentes de datos listas y probadas; UI no construida para no apuntar a producción. Detalle: `WORKSPACE_HUB_ACCEPTANCE.md`.

## P3 — Conciencia Connect → PARCIAL LOCAL

`connect status/devices/logout` locales y revocación probados; `connect login`, `sync push/pull` remotos no disponibles sin staging. Detalle: `CONNECT_ENROLLMENT_EVIDENCE.md`.

## P4 — Selective Synchronization → LOCAL (manifest v2)

Metadatos, context packs, misiones, deliverables, harnesses, workflows, settings no sensibles; excluye archivos fuente, índices, credenciales, identidades de dispositivo, autorizaciones y reservas. Preview/checksum/idempotencia/auditoría verificados. Detalle: `TWO_DEVICE_SYNC_REPORT.md`.

## P5 — MCP Gateway → implementado localmente

Tokens individuales con alcance por herramienta (solo hash almacenado), revocación inmediata, auditoría por herramienta, Host/Origin + límites. STDIO preservado. No se declara handshake con clientes oficiales sobre HTTP. Detalle: `MCP_HTTP_INTEROPERABILITY_REPORT.md`.

## P6 — Digital Work Recovery → EJECUTADO (local, dos perfiles)

`scripts/bench_two_device.py`: transferencia 36 502 bytes; recuperación en Device B 11.71 s; 51 tablas; 2 misiones/2 deliverables/2 reportes verificados; `local_devices=0`; costo LLM 0.0. Detalle: `DIGITAL_WORK_RECOVERY_BENCHMARK.md`.

## P7 — Developer Experience → implementado parcialmente

`conciencia home` añade: estado de backup (count, último id, cifrado, portable), estado de sync (`never`/`last_sync_at`/`remote`), conteo de dispositivos; se preservan `--json` y la sección previa planned/completed/audits/deliverables. Cross-platform sin cambios (stdlib + typer/rich existentes).

## P8 — Product & Distribution Readiness → NO actualizado (fuera de este sprint)

Sin cambios en README/website/onboarding/demo; no se implementaron cobros, paywalls, registro obligatorio ni telemetría.

## Archivos tocados

- `backend/app/services/backup_service.py` (P0)
- `backend/app/services/mcp_http.py` (P0 + P5)
- `backend/app/services/workspace_intelligence.py`, `backend/cli.py` (P7 + CLI de tokens/auditoría)
- `backend/tests/test_update39.py` (**13 tests nuevos**)
- `scripts/bench_two_device.py` (bench P6)
- `deploy/staging/{docker-compose.staging.yml,README.md}`
- `docs/product/` — 9 entregables
