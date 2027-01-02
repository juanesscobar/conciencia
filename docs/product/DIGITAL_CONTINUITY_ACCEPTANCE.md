# DIGITAL CONTINUITY ACCEPTANCE — Update 4.3 (P5)

## Evidencia real del owner (Windows, sin Docker, sin virtualización, sin API keys)

Validación de **0.7.0b1** reportada por el owner:

| Hecho | Valor |
|-------|-------|
| Workspace Hub visual | operativo |
| CLI y Hub comparten datos | sí (mismo `build_overview` / SQLite local) |
| Misión determinista | completada, **costo LLM $0** |
| Context Pack | generado |
| Entregable (deliverable) | generado |
| Backup portable cifrado | **26 340 bytes** |
| Manifest v2 | **9 885 bytes** |

## Continuidad verificada automáticamente (local, dos perfiles)

De `scripts/bench_two_device.py` (Update 3.9, ejecutado):

| Métrica | Valor |
|---------|-------|
| Bytes transferidos (manifest + bundle cifrado + metadata) | 36 502 |
| RTO en Device B (setup + preview + import + verify + restore) | ~11.7 s |
| Tablas restauradas | 51 |
| Misiones / deliverables / reportes | 2 / 2 / 2 (hashes verificados) |
| `local_devices` en Device B | **0** (identidad no transferida) |
| Costo LLM del flujo determinista | **0.0** |
| Conflictos | settings 3, agents 11 (no se sobrescriben) |

## Backups cifrados — metadata y verificación (Update 4.3)

- `source_counts` (fuente) ≠ `portable_backup_counts` (contenido portable); `counts` = contenido del backup.
- `verify` comprueba: `sha256_matches`, `manifest_hmac` (o `legacy_manifest` en backups previos), `integrity`,
  `core_tables_present`, `portable_no_device_identity`, `reports_hashes_match`, `reports_included`.
- Restore: verifica primero, safety backup cifrado si el bundle es cifrado, lock exclusivo, swap atómico,
  desactiva schedules/autorizaciones/reservas/intents.
- Passphrase: prompt oculto con reintentos (3) o `--passphrase-stdin`.

## Conciencia Connect (P3) — estado honesto

**No implementado en este ciclo.** No hay cuentas de usuario, enrollment remoto, push/pull selectivos ni
recuperación entre dos dispositivos vía staging. Por lo tanto **no se declara “Connected” operativo**.
Lo local (identidad de dispositivo, revocación, `sync preview` por manifest, export/import v2) sigue disponible.

## Qué falta para aceptar “Connected”

1. Cuenta/identidad (reutilizando el contrato del Control Plane).
2. `POST /devices/code` + `POST /devices/enroll` en staging + página de autorización.
3. `sync push` / `sync pull` con cifrado por workspace y conflictos.
4. Prueba real entre notebook y PC (runbook `TWO_DEVICE_OWNER_RUNBOOK.md`) con evidencia.

## Limitaciones declaradas

- El scrubbing de texto del backup portable es heurístico (no garantiza ausencia absoluta de secretos).
- Backups legacy sin `manifest_hmac` se aceptan marcándolos como legacy (no hay firma que verificar).
- La aceptación de continuidad remota queda pendiente de P3.
