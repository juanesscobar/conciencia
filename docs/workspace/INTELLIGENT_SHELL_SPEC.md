# Intelligent Shell — Specification (Phase C)

Module: `backend/app/services/shell_router.py` · command: `conciencia shell` (TTY), dispatch: `_shell_dispatch`.

## Contract (typed, versioned)

```json
{
  "version": 1,
  "kind": "empty | prefix | intent | ambiguous | unsupported | requires_ai | requires_authorization",
  "prefix": "/ | > | @ | ! | ? | null",
  "intent": "search.files | ask.mission | runtime.route | attention.list | help | projects.list | files.recent | workspace.summary | projects.diagnose | changes.recent | agents.status | missions.pending | costs.summary | shell.quit | null",
  "args": {"query": "…"} ,
  "language": "es | en | pt | unknown",
  "message": "human readable explanation",
  "suggestions": ["…"],
  "command": "canonical CLI command (informational)"
}
```

## Prefixes (compatibility preserved)

| Prefix | Behaviour |
|---|---|
| `/ <texto>` | `search.files` → `nav_cmd` (no body → `ambiguous` with examples) |
| `> <objetivo>` | `ask.mission` → `ask_cmd` proposal (never creates without confirmation) |
| `@runtime <tarea>` | `runtime.route` — validated runtime token; invalid token → `unsupported` (IW-002); always has `next` (IW-001); **nothing is executed** |
| `!` | `attention.list` → approvals/attention |
| `?` | `help` → `actions_cmd` |
| `q/quit/exit/salir/sair` | `shell.quit` |

## Deterministic intents (ES / EN / PT, accent-insensitive)

| Intent | Examples | Dispatch |
|---|---|---|
| `projects.list` | "lista de proyectos", "list my projects", "mostrar projetos" | `project_list` |
| `files.recent` | "archivos recientes", "recent files" | `workspace summary` |
| `search.files` | "buscar needle", "search needle", "procurar agulha" | `nav_cmd(query)` |
| `workspace.summary` | "resumen del workspace", "workspace summary", "resumo" | `workspace summary` |
| `projects.diagnose` | "diagnostica el proyecto", "diagnose the project" | `workspace doctor` |
| `changes.recent` | "cambios recientes", "recent commits", "mudancas recentes" | `work timeline` (printed command) |
| `agents.status` | "estado de agentes", "agent status", "runtimes" | `runtime list` |
| `missions.pending` | "misiones pendientes", "pending missions" | `mission list` / `approvals` |
| `costs.summary` | "costos", "costs", "custos" | `economics summary` (printed command) |
| `attention.list` | "que necesita atencion", "needs attention" | `approvals` |
| `help` | "ayuda", "help" | `actions` |

## Negative routing (explicit)

- `requires_authorization`: approve/run/deploy/delete/merge/publish/push → message points to `conciencia approvals`; never executed.
- `requires_ai`: explain/refactor/write/translate → explains an external AI provider is optional and not configured by default.
- `ambiguous`: unknown text → suggestions, shell stays open; never closes on invalid input (loop wraps every dispatch in try/except and ignores `typer.Exit`).
- `unsupported`: invalid prefix payload (e.g. `@}`).

## Safety rules

- The shell never turns natural language into shell commands; it only maps to canonical CLI functions.
- `try/except` around every input guarantees the loop survives EOF, Ctrl-C, invalid JSON-less text and errors in handlers.
- `language` detection is metadata only; matching is accent-insensitive across ES/EN/PT.
