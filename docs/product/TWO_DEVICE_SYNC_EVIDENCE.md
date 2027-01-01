# TWO-DEVICE SYNC EVIDENCE — Update 3.8

Estado: **BLOQUEADO** para el caso remoto (dos dispositivos reales contra staging). Lo que sí está demostrado y es reproducible localmente:

## Demostrado localmente (tests / core)

- **Context Pack portátil**: `workspace export`/`workspace import` con `manifest_version 2`, checksum, sin secretos, con límites declarados (`meta.export_limits`, `meta.truncated`). Un segundo perfil importa el manifest y recupera context packs, agentes, workflows, harnesses, misiones y deliverables (idempotente por nombre/título, sin sobrescribir).
- **Seguridad de la importación**: misiones importadas pasan a `draft` con `budget={}` y `approval_policy={}`; schedules `enabled=False, paused=True`; no viajan autorizaciones ni reservas de presupuesto.
- **Sync preview determinista**: muestra exactamente qué se transferiría sin aplicar nada (preview vs apply separados).
- **Backup/restore portable**: DB + reportes en un bundle cifrado, restaurable en un entorno limpio con verificación de hashes; identidad de dispositivo no viaja.

Reproducción (entorno limpio, sin red):

```powershell
$env:CONCIENCIA_HOME = "$env:TEMP\conciencia-home-a"
conciencia setup --local
conciencia workspace audit --json          # misión determinista + deliverable + reporte
conciencia backup create --include-reports --portable --encrypt   # pide passphrase sin eco
# --- perfil B ---
$env:CONCIENCIA_HOME = "$env:TEMP\conciencia-home-b"
conciencia setup --local
conciencia restore apply <ref>            # pide passphrase; restaura DB + reportes verificados
conciencia home --json                    # muestra misión recuperada como estado seguro (draft/planned)
```

## No demostrado (y por qué)

- **Dos dispositivos vinculados por el Hub** con credenciales de alcance mínimo: necesita enrollment sobre HTTPS staging (P3 bloqueado).
- **Revocación efectiva del dispositivo 1** vista desde el dispositivo 2 en remoto: necesita el ambiente anterior.
- **Aislamiento entre cuentas**: se prueba a nivel de servicio (cada credencial por workspace/policy), pero la prueba real contra dos cuentas requiere el backend de staging.

No se adjunta evidencia sintética como si fuera real. `RELEASE_READINESS_UPDATE38.md` lista exactamente qué desbloquea cada gate.
