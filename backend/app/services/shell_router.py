"""Deterministic intent router for `conciencia shell` (v0.7.0, Phase C).

No AI, no arbitrary command execution. Recognizes ES/EN/PT phrases and the
prefixes `/ > @ ! ?`. Always returns a typed contract; never raises.

Contract (dict):
    version, kind, prefix, intent, args, language, message, suggestions, command

kind values:
    "empty" | "prefix" | "intent" | "ambiguous" | "unsupported"
    | "requires_ai" | "requires_authorization"
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

CONTRACT_VERSION = 1

PREFIXES = {
    "/": "search.files",
    ">": "ask.mission",
    "@": "runtime.route",
    "!": "attention.list",
    "?": "help",
}
VALID_RUNTIMES = ("generic", "claude_code", "codex", "opencode", "openclaw", "mcp")
QUIT_WORDS = {"q", "quit", "exit", "salir", "sair"}

SUGGESTIONS = [
    "/ <texto>  buscar en el workspace",
    "> <objetivo>  proponer una mision",
    "@runtime <tarea>  preparar un runtime",
    "!  elementos que necesitan atencion",
    "?  ayuda",
]

_LANG_HINTS = {
    "pt": ("projetos", "arquivos", "buscar", "resumo", "diagnostico", "mudancas", "agentes", "missoes",
           "custos", "atencao", "ajuda"),
    "en": ("projects", "files", "search", "summary", "diagnose", "changes", "agents", "missions",
           "costs", "attention", "help", "list", "show"),
    "es": ("proyectos", "archivos", "buscar", "resumen", "diagnostico", "cambios", "agentes", "misiones",
           "costos", "atencion", "ayuda", "listar", "mostrar"),
}

_AUTH_RE = re.compile(
    r"\b(aprueba|aprobar|approve|aprove|ejecuta|executar|execute|deploy|despliega|borra|borrar|"
    r"delete|elimina|rm\b|merge|publica|publish|push)\b"
)
_AI_RE = re.compile(
    r"\b(explica|explicame|explica-me|explain|refactoriza|refactor|escribi|escribe|write|redacta|"
    r"traduci|traducir|resume con ia|genera|generate|mejora el codigo|analiza por que)\b"
)

_INTENT_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("help", re.compile(r"\b(ayuda|help|ajuda|comandos|commands)\b")),
    ("attention.list", re.compile(r"\b(atencion|attention|atencao|necesitan atencion|needs attention|"
                                  r"requieren atencion|requer atencao)\b")),
    ("changes.recent", re.compile(r"\b(cambios recientes|recent changes|cambios|recent commits|"
                                  r"ultimos commits|last commits|mudancas recentes|alteracoes recentes|git log)\b")),
    ("costs.summary", re.compile(r"\b(costos?|costs?|custos?|gastos?|economics|presupuesto)\b")),
    ("missions.pending", re.compile(r"\b(misiones pendientes|pending missions|missoes pendentes|"
                                    r"misiones|missions|missoes|approvals|aprobaciones)\b")),
    ("agents.status", re.compile(r"\b(agentes|agents|runtimes?|workforce|estado de agentes|agent status)\b")),
    ("projects.diagnose", re.compile(r"\b(diagnostica|diagnosticar|diagnose|doctor|diagnostico|"
                                     r"diagnostico del proyecto|check project)\b")),
    ("workspace.summary", re.compile(r"\b(resumen del workspace|workspace summary|resumo|resumen|summary|"
                                     r"resumir|panorama)\b")),
    ("files.recent", re.compile(r"\b(archivos recientes|recent files|ficheiros recentes|arquivos recentes|"
                                r"ultimos archivos|recentes|recent|recentes)\b")),
    ("projects.list", re.compile(r"\b(proyectos|projects|projetos)\b")),
    ("search.files", re.compile(r"^(buscar?|busca|search|find|procurar|encontrar|achar)\b(.*)$")),
]


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKD", (text or "").lower())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", value).strip()


def detect_language(text: str) -> str:
    tokens = set(normalize(text).split())
    scores = {lang: len(tokens & set(hints)) for lang, hints in _LANG_HINTS.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "unknown"


def _contract(kind: str, *, prefix: Optional[str] = None, intent: Optional[str] = None,
              args: Optional[dict] = None, message: str = "", suggestions: Optional[list] = None,
              command: Optional[str] = None, language: str = "unknown") -> dict:
    return {
        "version": CONTRACT_VERSION,
        "kind": kind,
        "prefix": prefix,
        "intent": intent,
        "args": args or {},
        "language": language,
        "message": message,
        "suggestions": suggestions if suggestions is not None else [],
        "command": command,
    }


def route_prefix_runtime(raw: str) -> dict:
    """`@runtime task` — always returns a `next` key; invalid tokens are NOT routed (IW-001/002)."""
    body = (raw or "")[1:].strip()
    if not body:
        payload = {
            "route": "agent_boundary",
            "status": "needs_input",
            "runtime": None,
            "task": "",
            "message": "Use @runtime task, for example: @codex inspect frontend",
            "next": "conciencia runtime",
            "suggestions": [f"@{r} <tarea>" for r in VALID_RUNTIMES[:4]],
        }
        return payload
    parts = body.split(maxsplit=1)
    runtime = parts[0].strip().lower()
    task = parts[1].strip() if len(parts) > 1 else ""
    if runtime not in VALID_RUNTIMES or not re.fullmatch(r"[a-z_]+", runtime):
        payload = {
            "route": "agent_boundary",
            "status": "invalid",
            "runtime": runtime,
            "task": task,
            "message": (
                f"'{runtime}' is not a known runtime. Valid runtimes: {', '.join(VALID_RUNTIMES)}. "
                "Nothing was executed."
            ),
            "next": "conciencia runtime",
            "suggestions": [f"@{r} <tarea>" for r in VALID_RUNTIMES[:4]],
        }
        return payload
    return {
        "route": "agent_boundary",
        "runtime": runtime,
        "task": task,
        "status": "proposed",
        "message": (
            "Agent routing is prepared through canonical mission/runtime services; "
            "no direct shell execution was started."
        ),
        "next": f'conciencia ask "{task}" --yes' if task else "conciencia runtime",
        "suggestions": [],
    }


def route_input(raw: str) -> dict:
    """Route one shell input line to a deterministic intent (or explain why not)."""
    try:
        return _route_input(raw)
    except Exception as exc:  # noqa: BLE001 - the shell must never crash
        return _contract("unsupported", message=f"Input could not be interpreted ({type(exc).__name__}).",
                         suggestions=SUGGESTIONS)


def _route_input(raw: str) -> dict:
    text = (raw or "").strip()
    if not text:
        return _contract("empty", message="Escribi una consulta o usa ? para ayuda.", suggestions=SUGGESTIONS)
    if text.lower() in QUIT_WORDS:
        return _contract("intent", intent="shell.quit", message="bye")

    prefix = text[0]
    if prefix in PREFIXES:
        body = text[1:].strip()
        if prefix == "?":
            return _contract("prefix", prefix="?", intent="help", message="Ayuda", suggestions=SUGGESTIONS)
        if prefix == "!":
            return _contract("prefix", prefix="!", intent="attention.list", message="Elementos que necesitan atencion",
                             command="conciencia approvals")
        if prefix == "/":
            if not body:
                return _contract("ambiguous", prefix="/", intent="search.files",
                                 message="Falta el texto a buscar. Ejemplo: / release checklist",
                                 suggestions=["/ <texto>"], )
            return _contract("prefix", prefix="/", intent="search.files", args={"query": body},
                             message=f"Buscar: {body}", command=f'conciencia workspace search "{body}"',
                             language=detect_language(body))
        if prefix == ">":
            if not body:
                return _contract("ambiguous", prefix=">", intent="ask.mission",
                                 message="Falta el objetivo. Ejemplo: > auditar el modulo sin cambiarlo",
                                 suggestions=["> <objetivo>"])
            return _contract("prefix", prefix=">", intent="ask.mission", args={"query": body},
                             message=f"Proponer mision: {body}", command=f'conciencia ask "{body}"',
                             language=detect_language(body))
        if prefix == "@":
            payload = route_prefix_runtime(text)
            status = payload["status"]
            if status == "invalid":
                return _contract("unsupported", prefix="@", intent="runtime.route",
                                 args={"runtime": payload.get("runtime")},
                                 message=payload["message"], suggestions=payload.get("suggestions", []))
            if status == "needs_input":
                return _contract("ambiguous", prefix="@", intent="runtime.route",
                                 message=payload["message"], suggestions=payload.get("suggestions", []))
            return _contract("prefix", prefix="@", intent="runtime.route",
                             args={"runtime": payload["runtime"], "task": payload.get("task", "")},
                             message=payload["message"], command=payload.get("next"),
                             suggestions=payload.get("suggestions", []))

    normalized = normalize(text)
    language = detect_language(text)

    if _AUTH_RE.search(normalized):
        return _contract("requires_authorization", language=language,
                         message="This asks for an action that requires explicit authorization (approval flow). "
                                 "Use `conciencia approvals` / `conciencia mission run`.",
                         suggestions=SUGGESTIONS[:4], command="conciencia approvals")

    for intent, pattern in _INTENT_PATTERNS:
        m = pattern.search(normalized)
        if not m:
            continue
        if intent == "search.files":
            query = (m.group(2) or "").strip()
            if not query:
                return _contract("ambiguous", intent="search.files", language=language,
                                 message="What should I search for? Example: buscar needle",
                                 suggestions=["buscar <texto>", "/ <texto>"])
            return _contract("intent", intent="search.files", args={"query": query}, language=language,
                             message=f"Buscar: {query}", command=f'conciencia workspace search "{query}"')
        return _contract("intent", intent=intent, language=language, message=f"Intent: {intent}",
                         command=_COMMANDS.get(intent))

    if _AI_RE.search(normalized):
        return _contract("requires_ai", language=language,
                         message="This request needs an external AI provider (optional). "
                                 "Configure a provider with `conciencia config set LLM_PROVIDER ...` or rephrase as a search.",
                         suggestions=["/ <texto>", "> <objetivo>"])

    return _contract("ambiguous", language=language,
                     message="No pude determinar la intencion. Proba con un prefijo o reformula.",
                     suggestions=SUGGESTIONS)


_COMMANDS = {
    "help": "conciencia actions",
    "projects.list": "conciencia project list",
    "files.recent": "conciencia workspace summary",
    "workspace.summary": "conciencia workspace summary",
    "projects.diagnose": "conciencia workspace doctor",
    "changes.recent": "conciencia work timeline",
    "agents.status": "conciencia runtime list",
    "missions.pending": "conciencia approvals",
    "costs.summary": "conciencia economics summary",
    "attention.list": "conciencia approvals",
}
