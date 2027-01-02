# SECURITY CLOSURE REPORT — Update 3.9 (P0)

Base: `ab2b412` en `feat/intelligent-workspace-p0`. Todos los puntos tienen código + test de regresión en `backend/tests/test_update39.py` (13 tests) y `backend/tests/test_update38_mcp.py`.

| # | Punto | Estado | Implementación | Test |
|---|-------|--------|----------------|------|
| 1 | Origin/Host del MCP HTTP + DNS rebinding | CERRADO | `_host_ok()` contra allowlist de hosts (loopback + bind) y `_origin_ok()` (allowlist + regex loopback `localhost/127.0.0.1/[::1]`); rechazo 403 | `test_mcp_http_rejects_bad_host_and_origin` |
| 2 | Límites de requests, timeouts y concurrencia | CERRADO | `MAX_BODY_BYTES=200k` (413), `Handler.timeout=20s` + deadline (504), semáforo `MAX_CONCURRENCY=8` → 503 al saturar | `test_mcp_http_concurrency_limit_returns_503` |
| 3 | Safety backup cifrado al restaurar bundle cifrado | CERRADO | `restore_apply` crea safety backup con la misma passphrase si el bundle es cifrado; reporta `safety_backup_encrypted` | `test_restore_encrypted_makes_encrypted_safety_backup` |
| 4 | Compactación segura del SQLite portable | CERRADO | `PRAGMA secure_delete=ON` en deletes/redacción + `PRAGMA wal_checkpoint(TRUNCATE)` + `VACUUM`; `meta.stripped.compacted=true` | `test_portable_backup_is_compacted_and_has_no_secret_bytes` (busca los bytes del secreto en el archivo) |
| 5 | Hashes de reportes cifrados y no cifrados | CERRADO | `_check_declared_reports()` en verify (bundle o directorio); restore verifica antes de copiar; mismatch ⇒ verify falso y restore rechazado | `test_unencrypted_reports_hashes_verified_and_tamper_rejected` |
| 6 | Integridad autenticada del manifest del backup | CERRADO | `HMAC-SHA256` sobre metadata canónica (`manifest_hmac`); clave derivada de la passphrase (backups cifrados) o de `backup_manifest.key` 0600 local | `test_manifest_tamper_detected`, `test_manifest_tamper_detected_for_plain_backup` |
| 7 | Validación estricta de nombres/rutas en restore | CERRADO | allowlist regex `^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(json|csv|md|txt)$`, rechazo de `/`, `\`, `..`, NUL; validación de miembros tar (absolutos, `..`, no-reportes) | `test_unsafe_report_names_rejected` |
| 8 | Restore seguro ante concurrencia, fallos parciales e interrupciones | CERRADO | `restore.lock` con `O_EXCL` (reclamo de locks >15 min); se aplica sobre DB temporal + `os.replace` atómico; si falla antes del swap la DB viva queda intacta y no quedan `.restore.tmp` | `test_concurrent_restore_refused_by_lock`, `test_interrupted_restore_leaves_live_db_intact` |
| 9 | Prevención de reactivación de autorizaciones, intents, presupuestos y schedules históricos | CERRADO | `_disable_active_state()` se aplica en TODO restore (portable o no) sobre la DB temporal antes del swap | `test_restore_never_reactivates_historical_active_state[True/False]` |

## Bug real encontrado y corregido durante el cierre

`_unique_target()` solo comprobaba la existencia del `.db`. En backups cifrados el `.db` se elimina tras cifrar, así que un backup creado en el mismo segundo (p. ej. el safety backup durante un restore) **reutilizaba el mismo stem y sobrescribía el `.bundle.enc` original**, corrompiendo el paquete. Ahora `_stem_taken()` considera `.db`, `.bundle.enc`, `.json` y `-reports`.

## MCP HTTP — tokens individuales (P5 parcial, misma área)

- Store `$CONCIENCIA_HOME/mcp_tokens.json` (solo SHA-256 del token, nunca el valor); `create_token(label, tools)` con alcance por herramienta; `revoke_token(id|label)` invalida al instante; `authenticate()` resuelve token legacy (env/archivo) o individual.
- `tools/list` y `tools/call` filtrados por el alcance del token (error `-32602` fuera de alcance).
- Auditoría por herramienta en `$CONCIENCIA_HOME/mcp_audit.jsonl` (ts, token label/id, tool, status, duración; **nunca** el token).
- CLI: `conciencia mcp token-create|token-list|token-revoke|audit`.
- Test: `test_mcp_token_scope_revocation_and_audit`.

## Límites declarados (sin afirmaciones absolutas)

- El scrubbing de texto en portable es heurístico (patrones). **No se afirma que un backup sea "completamente libre de secretos"**; se afirma: sin `local_devices`, sin settings secretos, texto redactado por patrón, y archivo compactado (bytes borrados no recuperables).
- La metadata sigue siendo legible (no lleva secretos); su integridad sí está autenticada por HMAC.
- La protección Host/Origin asume que el proxy delante reenvía `Host` correctamente; si se publica detrás de un proxy, hay que fijar `allowed_hosts`/`allowed_origins` explícitos.
