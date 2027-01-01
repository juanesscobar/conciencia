# BACKUP SECURITY ACCEPTANCE — Update 3.8 (P0)

Estado: **implementado y verificado con tests** en `feat/intelligent-workspace-p0` (worktree local). Sin merge, sin publicación.

## Hallazgos cerrados

| # | Hallazgo | Estado | Evidencia |
|---|----------|--------|-----------|
| 1 | DB SQLite y reportes cifrados **conjuntamente** | CERRADO | `backup_service.create_backup(include_reports=True, passphrase=...)` arma un `tar.gz` en memoria (db.sqlite + reports/*.json) y lo cifra con Fernet; el `.db` plano se borra tras cifrar |
| 2 | `cryptography` declarada | CERRADO | `pyproject.toml` extra `recovery = ["cryptography>=42.0"]`; `all` lo incluye. `_fernet()` falla con mensaje accionable si falta |
| 3 | Passphrase sin eco, sin argv/historial | CERRADO | CLI: `--encrypt` pide passphrase con `hide_input` + confirmación; `--passphrase-stdin` para scripts; se **eliminó** el flag `--passphrase` de `backup create` (test: flag desconocido ⇒ exit ≠ 0) |
| 4 | Sin copias temporales en claro si falla el cifrado | CERRADO | `try/except` borra `.db`, `.bundle.enc` y `.tmp`; test con fallo inyectado en `_fernet` deja el directorio de backups **vacío** |
| 5 | Restauración efectiva de reportes + verificación de hashes | CERRADO | `restore_apply` escribe reportes solo si su sha256 coincide con el declarado en la metadata; test borra el reporte local, restaura y compara sha256 |
| 6 | Auditoría de datos sensibles en todas las tablas/texto | CERRADO (best-effort) | `_scrub_text()` recorre **todas** las columnas TEXT de todas las tablas y redacta valores con forma de secreto (usa `redact_secrets`); `meta.stripped.text_values_redacted` reporta cuántos valores cambió |
| 7 | Identidad criptográfica del dispositivo no se transfiere | CERRADO | modo `--portable`: borra `local_devices` y settings con claves sensibles |
| 8 | Schedules/autorizaciones/ejecuciones activas desactivadas al restaurar portable | CERRADO | `_disable_active_state()`: `schedules.enabled=0, paused=1`, `action_authorizations→revoked`, `budget_reservations→released`, `execution_intents→cancelled`; se aplica al crear el portable y **otra vez** al restaurar; `post_restore` lo reporta |
| 9 | Pruebas: passphrase incorrecta, archivo manipulado, interrupción, entorno limpio | CERRADO | `tests/test_update38.py` (8 tests) + `tests/test_update37.py` (10 tests) |

## Límites declarados (no son garantías)

- El scrubbing de texto es **heurístico** (patrones de secreto, no clasificación semántica). Un secreto sin forma reconocible puede sobrevivir en una columna TEXT. Por eso el backup portable **no se declara libre de secretos**: se declara *sin identidad de dispositivo, sin settings secretos y con texto redactado por patrón*.
- El cifrado del bundle no autentica metadatos externos (`backup-*.json`): la metadata no contiene secretos, pero un atacante local con escritura en el directorio puede alterarla (el `sha256` del bundle sí se verifica; un bundle alterado ⇒ verify falso y restore rechazado).
- `--include-reports` copia `$CONCIENCIA_HOME/reports/*.json` (declara `count` y hashes; lista truncada a 200 entradas).

## Tests ejecutados

```
python -m pytest tests/test_update38.py tests/test_update38_mcp.py tests/test_update37.py \
  tests/test_workspace_manifest.py tests/test_shell_router.py tests/test_workspace_p0.py \
  tests/test_connect_scheduler.py -q
=> 81 passed, 333 warnings in 24.89s
```

Casos P0 cubiertos por `tests/test_update38.py`: bundle cifrado restaura DB+reportes verificados; passphrase incorrecta; bundle manipulado (verify falso, restore rechazado, DB viva intacta); fallo de cifrado sin residuos; redacción de texto secreto en tablas; restore portable desactiva estado activo; passphrase por stdin y ausencia del flag argv.
