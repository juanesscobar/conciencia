# BETA TESTERS GUIDE — Conciencia Local + Workspace Hub (Update 4.2)

Gracias por probar. Esta guía cubre el flujo **local** completo (sin cuenta, sin API keys, sin Docker) y una
mirada al **Workspace Hub** local.

## 1. Requisitos

- Python 3.11+ (Windows, Linux o macOS).
- Git (para clonar el repo mientras PyPI no esté publicado).

## 2. Instalación (3 comandos)

```bash
git clone https://github.com/juanesscobar/mission-control.git
cd mission-control/backend
python -m pip install -e ".[recovery]"
```

```powershell
# Windows (PowerShell)
conciencia setup --local
conciencia demo
conciencia home
```

```bash
# Linux / macOS
conciencia setup --local && conciencia demo && conciencia home
```

`setup --local` crea el esquema, los agentes built-in y el provider simulado (0 costo, sin red).

## 3. Tu primer workspace

```powershell
conciencia workspace add "C:\ruta\a\tu\proyecto"   # autoriza una carpeta puntual (no todo el disco)
conciencia workspace scan                         # índice local (metadatos + excerpts acotados)
conciencia workspace doctor                       # diagnóstico por root: READY / DEGRADED / ...
conciencia workspace search "release checklist"   # búsqueda local (FTS5 + LIKE)
conciencia workspace audit                        # misión determinista: sin LLM, costo 0
```

## 4. Workspace Hub local (dashboard read-only)

```powershell
conciencia mcp token-create --label hub --kind hub   # copia el token que se muestra UNA vez
conciencia hub                                       # abrí http://127.0.0.1:8791/
```

- Pegá el token en la pantalla de login (queda solo en la pestaña; `Salir` lo borra).
- Vistas: **Home · Workspace · Context · Intelligence · Mission Control · Connect**.
- `Ctrl+K` abre la búsqueda universal; `Essential`/`Operator` cambia la densidad; `ES/EN/PT`; tema claro/oscuro.
- El Hub es **read-only** y corre en loopback. `remote: not_available` es honesto: la parte conectada todavía
  no está disponible.

## 5. Backup y recuperación

```powershell
conciencia backup create --portable --include-reports --encrypt    # pide passphrase sin eco
conciencia backup list
conciencia backup verify <id>                                      # pide passphrase si está cifrado
conciencia restore apply <id>                                      # verifica + safety backup + swap atómico
```

- `--portable`: sin identidad de dispositivo, sin settings secretos, texto redactado por patrón y archivo
  compactado. **No** es "libre de secretos" garantizado (el scrubbing es heurístico).
- La passphrase nunca se pasa por argumento: se pide en el prompt oculto o con `--passphrase-stdin`.
- Restaurar desactiva schedules, autorizaciones, reservas de presupuesto e intents (nunca reactiva estado activo).

## 6. MCP (para editores/agentes)

```powershell
conciencia mcp serve           # STDIO: usar desde Claude Code / Codex / OpenClaw
conciencia mcp serve-http      # HTTP local http://127.0.0.1:8765/mcp (bearer)
conciencia mcp token-create --label editor          # token MCP por herramienta (--tools workspace_list,...)
conciencia mcp audit                                # auditoría de llamadas (token, tool, status, ms)
```

Los tokens del Hub (`--kind hub`) y los de MCP (`--kind mcp`) son **separados** y se revocan por id.

## 7. Qué NO está todavía

- `conciencia connect login` / `sync push` / `sync pull` remotos (enrollment + sincronización).
- OAuth interactivo para clientes web (ChatGPT / Claude web).
- Instalación desde PyPI (no publicado aún).
- Dashboard en `ai.conciencia.software` (rama preview `preview/unified-dashboard`, no desplegada).

## 8. Cómo reportar

- Describe el comando exacto, el sistema operativo y la salida (sin tokens ni passphrases).
- Si algo falla en el Hub: `conciencia home --json`, consola del navegador y `conciencia mcp audit --json`.
- Nunca compartas tu `$CONCIENCIA_HOME` completo ni tus backups cifrados.
