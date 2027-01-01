# Conciencia Workspace Beta — Tester Guide / Guía para testers

**EN** — Conciencia Workspace beta (v0.7.0-dev): authorized folders, local index, offline search, project diagnosis,
read-only onboarding report and a read-only MCP server. No account, no API keys, no telemetry, no Docker needed.

## English

### What you need
- Windows, macOS or Linux · Python 3.11+ · git (optional, for git facts)
- A folder you explicitly authorize (never your home directory or whole disk)

### Install (from the repository branch or a wheel)
```powershell
# Windows PowerShell
git clone https://github.com/juanesscobar/mission-control.git conciencia-beta
cd conciencia-beta
git checkout feat/intelligent-workspace-p0
.\scripts\install.ps1 -VenvPath .venv-beta
```
```bash
# Linux / macOS
git clone https://github.com/juanesscobar/mission-control.git conciencia-beta
cd conciencia-beta
git checkout feat/intelligent-workspace-p0
sh scripts/install.sh --venv .venv-beta
```
Or with a wheel: `python -m venv .venv && .venv\Scripts\pip install conciencia_platform-*.whl`.

### First 5 commands
```powershell
.\.venv-beta\Scripts\conciencia.exe setup --local
.\.venv-beta\Scripts\conciencia.exe workspace add "C:\path\to\your-project"
.\.venv-beta\Scripts\conciencia.exe workspace scan
.\.venv-beta\Scripts\conciencia.exe workspace search "something you remember"
.\.venv-beta\Scripts\conciencia.exe workspace summary
```
- `workspace doctor` → per-root checks (path, git, stack, metadata, index, project).
- `workspace onboard "C:\path\to\client-repo" --out onboarding.md` → read-only report (nothing executed).
- `workspace remove <ref>` → revokes the root and purges its index + derived context packs.

### MCP server (read-only, stdio)
```json
{
  "mcpServers": {
    "conciencia": {
      "command": "conciencia",
      "args": ["mcp", "serve"],
      "env": { "CONCIENCIA_HOME": "C:/Users/<user>/.conciencia" }
    }
  }
}
```
10 read-only tools: `workspace_list`, `workspace_search`, `workspace_summary`, `workspace_doctor`,
`project_inventory`, `runtime_status`, `context_get`, `mission_list`, `mission_inspect`, `connection_status`.
No write/execute tools. Revoking a root denies access for every client.

### What to report back
- OS + Python version; timing of `setup --local`, `scan`, `search` (wall clock).
- Corpus size (number of files) and anything surprising in `doctor` / `summary`.
- MCP client used and whether handshake/tool listing worked.
- Any secret-like string that leaked into a search snippet or MCP response (please redact it).
- Crashes: exact command + exit code.

### Privacy notes
- Everything stays local in `$CONCIENCIA_HOME/data/conciencia.db` (default `~/.conciencia`).
- `.env`, keys, databases, logs and dependency dirs are never indexed.
- Secret-looking values are redacted from stored excerpts (pattern-based).
- `workspace remove` deletes index rows, FTS rows and derived context packs.

---

## Español

**Qué necesitás**: Windows/macOS/Linux · Python 3.11+ · git (opcional) · una carpeta que autorices explícitamente.
Sin cuenta, sin API keys, sin telemetría, sin Docker.

### Instalación
```powershell
git clone https://github.com/juanesscobar/mission-control.git conciencia-beta
cd conciencia-beta
git checkout feat/intelligent-workspace-p0
.\scripts\install.ps1 -VenvPath .venv-beta
```
```bash
sh scripts/install.sh --venv .venv-beta
```

### Primeros 5 comandos
```powershell
.\.venv-beta\Scripts\conciencia.exe setup --local
.\.venv-beta\Scripts\conciencia.exe workspace add "C:\ruta\a\tu-proyecto"
.\.venv-beta\Scripts\conciencia.exe workspace scan
.\.venv-beta\Scripts\conciencia.exe workspace search "algo que recordás"
.\.venv-beta\Scripts\conciencia.exe workspace summary
```
- `workspace doctor` → chequeos por root (path, git, stack, metadata, índice, proyecto).
- `workspace onboard "<repo-cliente>" --out onboarding.md` → reporte **solo lectura** (no ejecuta nada).
- `workspace remove <ref>` → revoca el root y borra índice + context packs derivados.

### Servidor MCP (solo lectura, stdio)
`conciencia mcp serve` — 10 herramientas de lectura (mismas que arriba); sin herramientas de escritura/ejecución.
Configuralo en Claude Code (`claude mcp add -s local conciencia -- conciencia mcp serve`), Codex, OpenCode u
OpenClaw. Si usás `CONCIENCIA_HOME` distinto, pasalo en `env`.

### Qué reportar
- SO + versión de Python; tiempos de `setup`, `scan`, `search`.
- Tamaño del corpus (cantidad de archivos) y resultados raros de `doctor` / `summary`.
- Cliente MCP usado y si funcionó el handshake / listado de herramientas.
- Cualquier valor con forma de secreto que aparezca en un snippet o respuesta MCP (redactalo).
- Crashes: comando exacto + código de salida.

### Privacidad
- Todo queda local en `$CONCIENCIA_HOME/data/conciencia.db` (por defecto `~/.conciencia`).
- `.env`, claves, bases, logs y carpetas de dependencias no se indexan.
- Los valores con forma de secreto se redactan en los excerpts almacenados.
- `workspace remove` borra las filas del índice, FTS y context packs derivados.
