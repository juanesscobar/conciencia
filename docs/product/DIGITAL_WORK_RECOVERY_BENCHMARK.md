# DIGITAL WORK RECOVERY BENCHMARK — Update 3.9 (P6)

Experimento ejecutado con **dos perfiles locales aislados** (`CONCIENCIA_HOME` distintos) mediante `scripts/bench_two_device.py`. Resultados en `%TEMP%\conciencia_two_device_bench.json`. Es un experimento **local**, no contra staging remoto (bloqueado por aprobación de infraestructura).

## Diseño

- **Device A** (perfil A): `setup --local`, workspace con 2 archivos, `workspace scan`, 2× `workspace audit` (misiones deterministas + deliverables + reportes), `connect devices --name "Device A"`, `workspace export --out manifest.json`, `backup create --portable --include-reports --passphrase-stdin` (passphrase por stdin, nunca argv).
- **Transferencia**: solo `manifest.json` + bundle cifrado + metadata del backup.
- **Pérdida total de Device A**: su `CONCIENCIA_HOME` se movió a `device-a-lost`.
- **Device B** (perfil B nuevo): `setup --local` (instalación limpia), copia del bundle/metadata a `backups/`, `workspace import` (preview), `workspace import --apply`, `backup verify`, `restore apply` (passphrase por stdin), `home --json`.

## Mediciones observadas (una corrida real, Windows 11, Python 3.12, disco local)

| Métrica | Valor |
|---------|-------|
| Workspace scan (A) | 2.09 s |
| Workspace audit (A, por corrida) | 3.44 s / 3.85 s |
| Export manifest (A) | 2.26 s |
| Backup portable cifrado con reportes (A) | 2.29 s |
| `manifest.json` | 7 901 bytes |
| Bundle cifrado del backup | 27 148 bytes |
| **Total transferido** (manifest + bundle + metadata) | **36 502 bytes** |
| Setup limpio de B | 3.30 s |
| Import preview (B) | 1.86 s |
| Import apply (B) | 1.98 s |
| Backup verify (B) | 2.14 s |
| Restore apply (B) | 2.43 s |
| **Recuperación total en B** (setup+preview+import+verify+restore) | **11.71 s** |
| Tablas en B tras restore | 51 |
| workspace_roots / artifacts | 1 / 2 |
| misiones / deliverables | 2 / 2 |
| agents / workflows | 11 / 2 |
| local_devices en B | **0** (identidad no se transfiere) |
| Reportes restaurados con hash verificado | 2 de 2 |
| Safety backup cifrado | sí |
| Conflictos en preview | settings 3, agents 11 (ya existían por `setup --local`; no se sobrescriben) |
| Costo LLM | **0.0 USD** (misiones deterministas, `simulated=false`) |
| RPO observado | hasta el último backup/manifest (segundos en este bench) |
| RTO observado | ~11.7 s (perfil local, corpus mínimo) |

## Datos preservados / no recuperables

- **Preservados**: proyectos/workspaces registrados, 2 misiones `completed` y sus 2 deliverables, 2 reportes JSON verificados por hash, agentes built-in (11) y workflows (2), 51 tablas.
- **No transferidos por diseño**: archivos fuente del proyecto (solo metadatos), índices reconstruibles, credenciales/API keys, identidad de dispositivo, autorizaciones de ejecución, reservas de presupuesto.
- **No demostrado en este bench**: revocación remota de Device A (no hay backend de staging), aislamiento entre cuentas (requiere staging), sync incremental contra servidor (P4 remoto bloqueado).

## Notas honestas

- Es una corrida única; los tiempos incluyen arranque de Python por comando (~1-2 s de overhead), no CPU pura.
- El import de manifest se aplicó **antes** del restore; el restore reemplazó la DB por la del backup (mismo contenido), por lo que las cifras finales son las del backup.
- No se usó ningún proveedor LLM; el costo total del flujo determinista fue 0.0.
