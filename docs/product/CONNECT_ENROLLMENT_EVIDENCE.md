# CONNECT ENROLLMENT EVIDENCE — Update 3.9 (P3)

Estado: **parcial local; el tramo remoto/HTTPS queda bloqueado por staging privado** (P1 sin ejecutar). No se simula evidencia de una vinculación que no ocurrió.

## Lo que existe y funciona localmente (verificado)

| Requisito | Estado local | Detalle |
|-----------|--------------|---------|
| Identidad de dispositivo local | ✅ | `device_identity.ensure_device/list_devices/revoke_device`; CLI `conciencia connect devices [--name]`, `connect status`, `connect logout` |
| Código temporal de un solo uso | ✅ core | emisión/consumo en el módulo connect con expiración y rechazo de replay (tests existentes `test_connect_scheduler`) |
| Revocación local | ✅ | `revoke_device()` marca `revoked_at`; las consultas excluyen revocados (test `test_update38.py` / `test_connect_scheduler`) |
| Políticas local-only por defecto | ✅ | `workspace_registry` policy por root (`local-only` por defecto); `connect status` lo expone |
| Sync preview local | ✅ | `conciencia sync preview --json` (metadata del manifest; nunca archivos ni secretos) |
| No secretos en manifests | ✅ | `export_manifest` excluye secretos por construcción (`secrets_excluded: true`) |

## Experiencia objetivo vs. estado real

```text
conciencia connect login      -> NO disponible (devuelve mensaje claro: cuentas remotas son diseño)
conciencia connect status     -> local OK (device, workspaces, remote=not_available)
conciencia connect devices    -> local OK (crea/lista identidad local)
conciencia sync preview       -> local OK (metadata que se subiría)
conciencia sync push          -> NO implementado sin endpoint de staging
conciencia sync pull          -> NO implementado sin endpoint de staging
conciencia connect logout     -> local OK (revoca identidad local; nada remoto)
```

## Por qué está bloqueado el tramo remoto

El enrollment real requiere, en orden: staging privado operativo (P1), endpoint de código temporal (`POST /devices/code`, auth humana, TTL corto, un solo uso), endpoint de canje (`POST /devices/enroll` → credencial de alcance mínimo por workspace/policy), y página del Hub donde el usuario autoriza. Ninguno existe aún en infraestructura.

## Evidencia del experimento de dos dispositivos (local, P6)

`scripts/bench_two_device.py` (ver `DIGITAL_WORK_RECOVERY_BENCHMARK.md`): Device A creó identidad (`devices=1`); tras exportar manifest + backup portable cifrado, Device B recuperó el trabajo con `local_devices = 0` — **la identidad de dispositivo no viaja**, cumpliendo el requisito de no transferir identidades privadas. Política de los roots en B: `local-only`.
