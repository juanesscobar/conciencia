# DEVICE ENROLLMENT E2E — Update 3.8 (P3)

Estado: **BLOQUEADO** en los pasos que exigen el dashboard de staging (pasos 2-5, 7-11 del prompt). Los pasos locales (identidad de dispositivo, código de un solo uso, política y sync preview) están implementados en el core y cubiertos por tests; no se simuló evidencia de staging.

## Mapeo de los 11 pasos del prompt

| # | Paso | Estado | Nota |
|---|------|--------|------|
| 1 | CLI inicia vinculación | local listo | `conciencia connect enroll`/`devices` (identidad local + fingerprint; sin red) |
| 2 | Usuario abre dashboard | **bloqueado** | requiere Hub en staging |
| 3 | Autentica con mecanismo existente o contraparte aislada | **bloqueado** | requiere backend staging + usuario sintético |
| 4 | Autoriza dispositivo con código temporal de un solo uso | local: emisión/consumo implementados en core; flujo web **bloqueado** | pruebas unitarias existentes (`test_connect_scheduler`) |
| 5 | CLI recibe credencial de alcance mínimo | **bloqueado** (requiere 4 sobre HTTPS) | no se generan credenciales reales en este entorno |
| 6 | Dispositivo aparece en Workspace Hub | **bloqueado** | requiere Hub |
| 7 | Usuario selecciona workspace | **bloqueado** | requiere Hub |
| 8 | Sync preview muestra exactamente qué se transfiere | local listo | `sync preview` determinista, sin efectos |
| 9 | Sync se ejecuta con consentimiento explícito | local listo en el core (apply sólo tras confirmación) | remoto bloqueado |
| 10 | Segundo dispositivo recupera contexto autorizado | local listo (import de manifest/context pack con límites y sin auto-ejecución) | remoto bloqueado |
| 11 | Revocación invalida acceso del primer dispositivo | local listo (`device_identity.revoke_device`) | extremo a extremo remoto bloqueado |

## Reglas de seguridad ya vigentes en el core (no negociables)

- Un código de un solo uso se invalida al consumirse; expiración y replay rechazados (tests de `connect_scheduler`).
- La credencial emitida tiene **alcance mínimo** por workspace/policy; no se crean credenciales de administrador.
- La revocación local marca `revoked_at` y las consultas excluyen dispositivos revocados.
- Datos importados **no se auto-ejecutan** (misiones `draft`; schedules deshabilitados).
- No se copia la identidad criptográfica del dispositivo entre máquinas (ver `BACKUP_SECURITY_ACCEPTANCE.md`).

## Qué se necesita para completar P3

1. Aprobación de staging (ver `STAGING_INFRASTRUCTURE_REPORT.md`).
2. Endpoint de enrollment en el backend de staging: `POST /devices/code` (auth humana, un solo uso, TTL corto) y `POST /devices/enroll` (canje del código ⇒ credencial de alcance mínimo).
3. Página de Hub con la confirmación de código.
4. Redirección/CLI polling para recibir la credencial.

Sin estos accesos, cualquier "E2E" sería una simulación: no se declara.
