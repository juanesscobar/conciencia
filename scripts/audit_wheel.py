"""Audit a built wheel for secrets, private data, stray files and undeclared deps.

Usage:
    python scripts/audit_wheel.py backend/dist/conciencia_platform-0.6.1-py3-none-any.whl

Exit code 0 = clean (no findings), 1 = findings reported.
"""
from __future__ import annotations

import ast
import re
import sys
import tempfile
import zipfile
from pathlib import Path

SUSPICIOUS_NAME_PATTERNS = (
    r"(^|/)\.env$", r"\.env\.[^/]+$", r"\.(db|sqlite|sqlite3)$", r"\.bak",
    r"id_rsa", r"\.pem$", r"\.key$", r"\.p12$", r"tracking_sync_token",
    r"\.log$", r"credentials", r"secret",
)
SECRET_PATTERNS = (
    ("openai_style_key", re.compile(r"sk-[A-Za-z0-9_\-]{20,}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")),
    ("url_with_credentials", re.compile(r"(postgres(?:ql)?|mysql|redis|mongodb)://[^\s:/@]+:[^\s@]+@")),
)
# Values that are documentation/test placeholders, not real credentials.
ALLOWED_LINE_HINTS = (
    "example", "placeholder", "cambia-este-valor", "test-secret", "user:pass", "password@",
    "toto:", "missioncontrol:***", "def ", "#",
)


def _iter_py_imports(zf: zipfile.ZipFile) -> set[str]:
    imports: set[str] = set()
    for name in zf.namelist():
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(zf.read(name).decode("utf-8", "replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imports.add(node.module.split(".")[0])
    return imports


def _declared_deps(pyproject: Path) -> dict[str, set[str]]:
    import tomllib

    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))

    def norm(name: str) -> str:
        return re.split(r"[\[<>=!~; ]", name.strip())[0].lower().replace("-", "_")

    def with_requirement_extras(deps: list[str]) -> set[str]:
        out = {norm(x) for x in deps}
        for dep in deps:
            m = re.match(r"^[A-Za-z0-9_.\-]+\[([^\]]+)\]", dep.strip())
            if m:
                out.update(norm(part) for part in m.group(1).split(","))
        return out

    core = with_requirement_extras(data["project"].get("dependencies", []))
    extras = {}
    for extra, deps in data["project"].get("optional-dependencies", {}).items():
        extras[extra] = with_requirement_extras(deps)
    return {"core": core, **extras}


# import name -> distribution name (only where they differ)
IMPORT_TO_DIST = {
    "dotenv": "python_dotenv", "bs4": "beautifulsoup4", "yaml": "pyyaml",
    "PIL": "pillow", "jwt": "pyjwt", "dateutil": "python_dateutil",
    "markdown_it": "markdown_it_py", "typer": "typer", "rich": "rich",
    "sqlalchemy": "sqlalchemy", "pydantic": "pydantic", "httpx": "httpx",
    "lxml": "lxml", "passlib": "passlib", "bcrypt": "bcrypt",
    "jose": "python_jose", "fpdf": "fpdf2", "psycopg2": "psycopg2_binary",
    "multipart": "python_multipart", "jwt": "pyjwt",
}
LOCAL = {"app", "cli", "scripts"}
PLACEHOLDER_PASSWORDS = {"***", "changeme", "change-me", "example", "password", "<password>",
                         "missioncontrol"}  # missioncontrol = documented dev default (docker-compose.dev.yml)


def _guarded_imports(zf: zipfile.ZipFile) -> set[str]:
    """Return top-level modules imported only inside try/except blocks (optional deps)."""
    guarded: set[str] = set()
    for name in zf.namelist():
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(zf.read(name).decode("utf-8", "replace"))
        except SyntaxError:
            continue
        def walk(node, in_try: bool) -> None:
            for child in ast.iter_child_nodes(node):
                here = in_try or isinstance(node, ast.Try)
                if isinstance(child, ast.Import):
                    if here:
                        for a in child.names:
                            guarded.add(a.name.split(".")[0])
                elif isinstance(child, ast.ImportFrom) and child.level == 0 and child.module and here:
                    guarded.add(child.module.split(".")[0])
                walk(child, here)
        walk(tree, False)
    return guarded


def audit(wheel: Path, pyproject: Path) -> int:
    findings: list[str] = []
    zf = zipfile.ZipFile(wheel)
    names = zf.namelist()

    # 1) suspicious files
    for n in names:
        low = n.lower()
        for pat in SUSPICIOUS_NAME_PATTERNS:
            if re.search(pat, low):
                # tests/fixtures and module names such as config/secret_service are code, not data
                if n.endswith(".py"):
                    break
                findings.append(f"file name: {n}")
                break

    # 2) secret scan on text files
    for n in names:
        if not n.endswith((".py", ".md", ".txt", ".json", ".yaml", ".yml", ".cfg", ".ini", ".toml")):
            continue
        text = zf.read(n).decode("utf-8", "replace")
        for label, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                line_start = text.rfind("\n", 0, m.start()) + 1
                line = text[line_start: text.find("\n", m.start()) if "\n" in text[m.start():] else len(text)]
                if any(h in line.lower() for h in ALLOWED_LINE_HINTS):
                    continue
                if label == "url_with_credentials":
                    pw = m.group(0).rsplit(":", 1)[-1].split("@", 1)[0]
                    if pw.lower() in PLACEHOLDER_PASSWORDS or pw.startswith("<"):
                        continue
                findings.append(f"secret[{label}] in {n}: {m.group(0)[:12]}...")

    # 3) stray directories that should not ship
    for bad in ("tests/", "docs/", "frontend/", "nginx/", "alembic/"):
        hits = [n for n in names if n.startswith(bad) or f"/{bad}" in n]
        if hits:
            findings.append(f"unexpected directory '{bad}' ({len(hits)} files)")

    # 4) imports vs declared dependencies
    declared = _declared_deps(pyproject)
    core = declared["core"]
    all_declared = set().union(*declared.values()) if declared else set()
    imports = _iter_py_imports(zf)
    optional = _guarded_imports(zf)
    stdlib = set(sys.stdlib_module_names)
    third_party = {i for i in imports if i not in stdlib and i not in LOCAL}
    undeclared_core = sorted(
        i for i in (third_party - optional)
        if i not in core and IMPORT_TO_DIST.get(i, i.lower()) not in core
    )
    undeclared_any = sorted(
        i for i in undeclared_core
        if IMPORT_TO_DIST.get(i, i.lower()) not in all_declared
    )

    print(f"wheel: {wheel.name} ({wheel.stat().st_size} bytes, {len(names)} files)")
    print(f"declared core deps: {len(core)} | extras: { {k: len(v) for k, v in declared.items() if k != 'core'} }")
    print(f"optional imports (try/except guarded, OK without extras): {sorted(third_party & optional)}")
    print(f"third-party imports not in core deps: {undeclared_core}")
    print(f"... of which not declared in ANY extra: {undeclared_any}")
    if undeclared_any:
        findings.append(f"undeclared dependencies (no extra declares them): {undeclared_any}")
    if findings:
        print("\nFINDINGS:")
        for f in findings:
            print(" -", f)
        return 1
    print("\nclean: no findings")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        raise SystemExit(2)
    wheel = Path(sys.argv[1]).resolve()
    pyproject = Path(__file__).resolve().parents[1] / "backend" / "pyproject.toml"
    raise SystemExit(audit(wheel, pyproject))
