# TWO-DEVICE SYNC REPORT — Update 3.9 (P4 + P6)

Estado: **flujo local de dos perfiles demostrado** (`scripts/bench_two_device.py`); la sincronización remota contra un Hub de staging quedó **bloqueada** (staging sin ejecutar, P1).

## P4 — Sincronización selectiva (implementado localmente vía manifest v2)

Qué se transfiere (`workspace export` → `manifest.json`, 7 901 bytes en el bench):

| Incluido | Cantidad (bench) |
|----------|------------------|
| Metadatos de proyectos/workspaces | 1 / 1 |
| Settings no sensibles | 3 |
| Agents / Workflows / Harnesses | 11 / 2 / 0 |
| Misiones | 2 |
| Deliverables | 2 |
| Context Packs | 0 |
| Schedules (metadata; desactivados al recuperar) | 0 |

**Excluido por diseño** (no aparece en el payload): archivos fuente, índices reconstruibles, credenciales/API keys, identidades privadas de dispositivos (`local_devices`), autorizaciones de ejecución, reservas de presupuesto. `manifest.secrets_excluded = true`; `meta.export_limits` + `meta.truncated` declaran los recortes.

Mecánica verificada:

- **Preview de cambios** por sección (`workspace import <file>` sin `--apply`): `{new, existing}`; en el bench: conflicts existentes = settings 3, agents 11 (creados por `setup --local`), sin sobrescritura.
- **Checksums**: `checksum(payload)` sha256 sobre el manifest; `import` valida checksum antes de aplicar.
- **Versiones**: `manifest_version 2`, `kind`, `generator`.
- **Idempotencia**: apply repetido no duplica por nombre/título.
- **Auditoría**: cada apply reporta `created` por sección.
- **Seguridad al recuperar**: misiones importadas → `draft` (nunca auto-ejecutables, `budget={}`, `approval_policy={}`); schedules → `enabled=False, paused=True`.
- **Conflictos**: los settings existentes en el destino no se sobrescriben (merge aditivo).

## P6 — Experimento de dos dispositivos (local)

Resultados completos en `DIGITAL_WORK_RECOVERY_BENCHMARK.md`: transferencia total 36 502 bytes; recuperación total en Device B 11.71 s; 51 tablas; misiones 2, deliverables 2, reportes 2 con hash verificado; `local_devices=0` en B (identidad no transferida); costo LLM 0.0.

## Qué queda bloqueado (remoto)

- `sync push` / `sync pull` contra un Hub en staging (endpoints autenticados con credencial de alcance mínimo por workspace).
- Aislamiento entre cuentas (requiere backend de staging con ≥2 cuentas sintéticas).
- Revocación efectiva de Device A observada desde Device B en remoto.
- Sync incremental por versiones/checksums de servidor (hoy el incremento es por manifest v2 completo + filtro de secciones).
