# TWO-DEVICE OWNER RUNBOOK — Update 4.0 (H)

Objetivo: ejecutar la **primera prueba real entre tu notebook y tu PC Windows, sin Docker**, midiendo RTO, RPO, conflictos, bytes, integridad y costo LLM. Todo ocurre en perfiles locales (`CONCIENCIA_HOME`), sin endpoint público ni datos productivos.

## Preparación (una vez, en ambas máquinas)

```powershell
# en el checkout del repo (rama feat/intelligent-workspace-p0)
cd backend
python -m pip install -e ".[recovery]"
# cada "dispositivo" usa un home propio y aislado:
$env:CONCIENCIA_HOME = "$env:USERPROFILE\.conciencia-device-a"   # en el notebook
# en la PC usar: ...\.conciencia-device-b
conciencia setup --local
conciencia connect devices --name "Notebook Owner"
```

## Escenario (10 pasos del prompt)

1. **Registrar Device A** — `conciencia connect devices --name "Notebook Owner"` (imprime fingerprint local; no viaja en backups).
2. **Crear trabajo en A**
   ```powershell
   conciencia workspace add <carpeta-proyecto>     # proyecto real o de prueba
   conciencia workspace scan
   conciencia workspace audit --json               # misión determinista + deliverable + reporte (costo 0)
   conciencia workspace export --out manifest.json # metadatos (sin archivos ni secretos)
   conciencia backup create --portable --include-reports --encrypt   # pide passphrase sin eco
   conciencia home --json                          # estado + backup + sync
   ```
3. **Revisar y autorizar sync push** — en este build el "push" es transferir `manifest.json` + el bundle `.bundle.enc` + su metadata `.json` (p. ej. USB/OneDrive/carpeta compartida). Revisar `manifest.json` antes: `secrets_excluded: true`, sin archivos fuente.
4. **Instalar Conciencia en Device B** — mismo `pip install -e ".[recovery]"`, `$env:CONCIENCIA_HOME = "...\.conciencia-device-b"`, `conciencia setup --local`.
5. **Vincular Device B** — `conciencia connect devices --name "PC Owner"` (identidad local nueva; el backup de A no la sobrescribe).
6. **Sync preview en B**
   ```powershell
   copy manifest.json, backup-*.bundle.enc y backup-*.json a  $env:CONCIENCIA_HOME\backups\
   conciencia workspace import manifest.json          # preview: {new, existing} por sección, sin aplicar
   ```
7. **Recuperar contexto autorizado**
   ```powershell
   conciencia workspace import manifest.json --apply  # idempotente; misiones importadas -> draft
   conciencia backup verify <backup-id> --passphrase-stdin
   "TU-PASSPHRASE" | conciencia restore apply <backup-id> --passphrase-stdin
   ```
8. **Revocar Device A** — en el notebook: `conciencia connect logout` (revoca la identidad local; el acceso remoto queda sin efecto cuando exista Hub).
9. **Verificar** — en B: `conciencia home --json` (misiones, deliverables, backups, `devices_count`), `conciencia workspace doctor`.
10. **Consultar por MCP** — en B (o en A antes de revocar):
    ```powershell
    conciencia mcp serve            # STDIO: usalo desde Claude Code/Codex/OpenClaw
    # o gateway HTTP local:
    conciencia mcp token-create --label owner-pc --tools workspace_list,mission_list,daily_brief
    conciencia mcp serve-http       # http://127.0.0.1:8765/mcp con Bearer <token>
    ```

## Qué anotar (para el reporte de evidencia)

| Métrica | Cómo obtenerla |
|---------|----------------|
| Bytes transferidos | tamaño de `manifest.json` + `*.bundle.enc` + `*.json` |
| RTO | medir tiempo entre "copiar archivos a B" y `restore apply` completado |
| RPO | fecha del último backup/export usado |
| Conflictos | `workspace import` preview: `existing` por sección |
| Integridad | `backup verify` (`sha256`, `manifest_hmac`, `integrity`, `reports_hashes_match`) |
| Costo LLM | `workspace audit --json` → `run.cost_usd: 0.0`, `simulated: false` |
| Seguridad | `devices_count` en B no incluye el dispositivo de A; `local_devices` no viaja |

## Staging (opcional, para la parte conectada)

Con túnel SSH al staging privado (loopback):

```powershell
ssh -L 8790:127.0.0.1:8790 -L 8791:127.0.0.1:8791 mc-server
# luego abrir http://127.0.0.1:8791/ en el navegador e ingresar un token de staging
```

## Notas de seguridad

- Nunca pasar la passphrase como argumento: usar `--encrypt` (prompt oculto) o `--passphrase-stdin`.
- El backup portable **no** transfiere identidad de dispositivo, autorizaciones, reservas de presupuesto ni schedules activos.
- Misiones importadas nacen en `draft` (nunca auto-ejecutables); schedules quedan deshabilitados.
- No sincronizar por carpetas públicas: el bundle está cifrado, el manifest no contiene secretos pero sí metadatos.
