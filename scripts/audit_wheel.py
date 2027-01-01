"""Audit Conciencia distribution archives (wheel and sdist) before release.

Usage:
    python scripts/audit_wheel.py backend/dist/*.whl backend/dist/*.tar.gz

Checks: secrets/credentials, private data, stray files, forbidden directories,
licences/metadata presence, undeclared dependencies (wheel) and version
consistency between pyproject.toml, archive metadata and the CLI constant.

Exit code 0 = clean, 1 = findings.
"""
from __future__ import annotations

import ast
import re
import sys
import tarfile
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
# Documentation/test placeholders that are not credentials.
ALLOWED_LINE_HINTS = (
    "example", "placeholder", "cambia-este-valor", "test-secret", "user:pass", "password@",
    "toto:", "missioncontrol:***", "def ", "#",
)
# import name -> distribution name (only where they differ)
IMPORT_TO_DIST = {
    "dotenv": "python_dotenv", "bs4": "beautifulsoup4", "yaml": "pyyaml",
    "PIL": "pillow", "jwt": "pyjwt", "dateutil": "python_dateutil",
    "markdown_it": "markdown_it_py", "typer": "typer", "rich": "rich",
    "sqlalchemy": "sqlalchemy", "pydantic": "pydantic", "httpx": "httpx",
    "lxml": "lxml", "passlib": "passlib", "bcrypt": "bcrypt",
    "jose": "python_jose", "fpdf": "fpdf2", "psycopg2": "psycopg2_binary",
    "multipart": "python_multipart",
}
LOCAL = {"app", "cli", "scripts"}
PLACEHOLDER_PASSWORDS = {"***", "changeme", "change-me", "example", "password", "<password>",
                         "missioncontrol"}  # documented dev default (docker-compose.dev.yml)
TEXT_EXT = (".py", ".md", ".txt", ".json", ".yaml", ".yml", ".cfg", ".ini", ".toml", ".sh", ".ps1")


def _norm(name: str) -> str:
    return re.split(r"[\[<>=!~; ]", name.strip())[0].lower().replace("-", "_")


def _declared_deps(pyproject: Path) -> dict[str, set[str]]:
    import tomllib

    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))

    def with_requirement_extras(deps: list[str]) -> set[str]:
        out = {_norm(x) for x in deps}
        for dep in deps:
            m = re.match(r"^[A-Za-z0-9_.\-]+\[([^\]]+)\]", dep.strip())
            if m:
                out.update(_norm(part) for part in m.group(1).split(","))
        return out

    core = with_requirement_extras(data["project"].get("dependencies", []))
    extras = {ex: with_requirement_extras(d) for ex, d in data["project"].get("optional-dependencies", {}).items()}
    return {"core": core, **extras}


class Archive:
    """Uniform read access for wheel (.whl) and sdist (.tar.gz)."""

    def __init__(self, path: Path):
        self.path = path
        self.kind = "sdist" if path.name.endswith(".tar.gz") else "wheel"
        self._names: list[str] = []
        self._read = None
        self._strip = ""
        if self.kind == "wheel":
            zf = zipfile.ZipFile(path)
            self._names = zf.namelist()
            self._read = zf.read
        else:
            tf = tarfile.open(path, "r:gz")
            self._names = tf.getnames()
            self._read = lambda n: tf.extractfile(n).read()  # noqa: E731
            # strip the "<name>-<version>/" prefix
            self._strip = self._names[0].split("/")[0] + "/" if self._names else ""

    def rel(self, name: str) -> str:
        return name[len(self._strip):] if self._strip and name.startswith(self._strip) else name

    def names(self) -> list[str]:
        return [self.rel(n) for n in self._names if not n.endswith("/")]

    def read(self, name: str) -> bytes:
        return self._read(name)

    def text_files(self):
        for raw in self._names:
            rel = self.rel(raw)
            if raw.endswith("/"):
                continue
            if rel.endswith(TEXT_EXT):
                yield rel, self._read(raw).decode("utf-8", "replace")


def _imports_of(text: str) -> set[str]:
    out: set[str] = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return out
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            out.add(node.module.split(".")[0])
    return out


def _guarded_imports(text: str) -> set[str]:
    guarded: set[str] = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return guarded

    def walk(node, in_try: bool) -> None:
        for child in ast.iter_child_nodes(node):
            here = in_try or isinstance(node, ast.Try)
            if here:
                if isinstance(child, ast.Import):
                    for a in child.names:
                        guarded.add(a.name.split(".")[0])
                elif isinstance(child, ast.ImportFrom) and child.level == 0 and child.module:
                    guarded.add(child.module.split(".")[0])
            walk(child, here)

    walk(tree, False)
    return guarded


def audit(archive: Archive, pyproject: Path) -> tuple[int, list[str], dict]:
    findings: list[str] = []
    info: dict = {}
    names = archive.names()

    # 1) suspicious file names (data files only; .py module names are code)
    for n in names:
        low = n.lower()
        if low.endswith(".py"):
            continue
        for pat in SUSPICIOUS_NAME_PATTERNS:
            if re.search(pat, low):
                findings.append(f"file name: {n}")
                break

    # 2) secret scan
    for rel, text in archive.text_files():
        for label, pat in SECRET_PATTERNS:
            for m in pat.finditer(text):
                start = text.rfind("\n", 0, m.start()) + 1
                end = text.find("\n", m.start())
                line = text[start:end if end != -1 else len(text)]
                if any(h in line.lower() for h in ALLOWED_LINE_HINTS):
                    continue
                if label == "url_with_credentials":
                    pw = m.group(0).rsplit(":", 1)[-1].split("@", 1)[0]
                    if pw.lower() in PLACEHOLDER_PASSWORDS or pw.startswith("<"):
                        continue
                if label == "openai_style_key" and rel.startswith("tests/"):
                    # synthetic fixtures in tests/test_secrets_masking.py (they test the masking itself)
                    tok = m.group(0).lower()
                    if any(w in tok for w in ("secret", "test", "fake", "dummy", "example")) or (
                        len(tok) < 20 and any(ch.isdigit() for ch in tok)
                    ):
                        continue
                findings.append(f"secret[{label}] in {rel}: {m.group(0)[:12]}...")

    # 3) directory expectations
    if archive.kind == "wheel":
        for bad in ("tests/", "docs/", "frontend/", "nginx/", "alembic/", "scripts/"):
            hits = [n for n in names if n.startswith(bad) or f"/{bad}" in n]
            if hits:
                findings.append(f"unexpected directory in wheel '{bad}' ({len(hits)} files)")
    else:
        info["tests_in_sdist"] = sum(1 for n in names if n.startswith("tests/"))
        for bad in ("frontend/", "nginx/", "alembic/"):
            hits = [n for n in names if n.startswith(bad)]
            if hits:
                findings.append(f"unexpected directory in sdist '{bad}' ({len(hits)} files)")

    # 4) metadata consistency (PKG-INFO / METADATA version vs pyproject)
    import tomllib

    proj = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]
    want_name, want_version = proj["name"], proj["version"]
    meta_name = "PKG-INFO" if archive.kind == "sdist" else None
    if archive.kind == "wheel":
        meta_candidates = [n for n in archive._names if n.endswith(".dist-info/METADATA")]
        meta_name = meta_candidates[0] if meta_candidates else None
    if not meta_name:
        findings.append("archive metadata (METADATA/PKG-INFO) not found")
    else:
        raw_member = next((n for n in archive._names if archive.rel(n) == meta_name), meta_name)
        raw_meta = archive.read(raw_member).decode("utf-8", "replace")
        meta_name_found = re.search(r"^Name:\s*(.+)$", raw_meta, re.M)
        meta_ver = re.search(r"^Version:\s*(.+)$", raw_meta, re.M)
        got_name = meta_name_found.group(1).strip() if meta_name_found else "?"
        got_ver = meta_ver.group(1).strip() if meta_ver else "?"
        info["metadata"] = {"name": got_name, "version": got_ver}
        if got_name.lower() != want_name.lower():
            findings.append(f"metadata name mismatch: archive={got_name} pyproject={want_name}")
        if got_ver != want_version:
            findings.append(f"metadata version mismatch: archive={got_ver} pyproject={want_version}")
        if not re.search(r"^License-Expression:|^License:|^Classifier: License ::", raw_meta, re.M):
            findings.append("metadata: no license information")

    # 5) CLI constant coherence
    cli_text = None
    for rel, text in archive.text_files():
        if rel == "cli.py":
            cli_text = text
            break
    if cli_text is None:
        findings.append("cli.py missing from archive")
    else:
        m = re.search(r'^CLI_VERSION\s*=\s*"([^"]+)"', cli_text, re.M)
        if not m:
            findings.append("CLI_VERSION not found in cli.py")
        elif m.group(1) != want_version:
            findings.append(f"CLI_VERSION mismatch: cli.py={m.group(1)} pyproject={want_version}")

    # 6) undeclared dependencies (wheel: all modules; sdist: app + cli)
    declared = _declared_deps(pyproject)
    core = declared["core"]
    all_declared = set().union(*declared.values()) if declared else set()
    imports: set[str] = set()
    guarded: set[str] = set()
    for rel, text in archive.text_files():
        if rel.endswith(".py") and not rel.startswith("tests/"):
            imports |= _imports_of(text)
            guarded |= _guarded_imports(text)
    stdlib = set(sys.stdlib_module_names)
    third_party = {i for i in imports if i not in stdlib and i not in LOCAL}
    undeclared_core = sorted(
        i for i in (third_party - guarded)
        if i not in core and IMPORT_TO_DIST.get(i, i.lower()) not in core
    )
    undeclared_any = sorted(
        i for i in undeclared_core if IMPORT_TO_DIST.get(i, i.lower()) not in all_declared
    )
    info["kind"] = archive.kind
    info["files"] = len(names)
    info["size_bytes"] = archive.path.stat().st_size
    info["declared_core"] = len(core)
    info["optional_imports"] = sorted(third_party & guarded)
    info["third_party_not_core"] = undeclared_core
    info["undeclared_any"] = undeclared_any

    if undeclared_any:
        findings.append(f"undeclared dependencies (no extra declares them): {undeclared_any}")
    if not any(n.endswith(".py") for n in names):
        findings.append("archive contains no python modules")
    return (1 if findings else 0), findings, info


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    pyproject = Path(__file__).resolve().parents[1] / "backend" / "pyproject.toml"
    rc = 0
    for arg in argv[1:]:
        path = Path(arg).resolve()
        archive = Archive(path)
        status, findings, info = audit(archive, pyproject)
        print(f"\n=== {archive.kind}: {path.name} ({info.get('size_bytes')} bytes, {info.get('files')} files) ===")
        print(f"metadata: {info.get('metadata')}")
        print(f"optional imports: {info.get('optional_imports')}")
        print(f"third-party not in core: {info.get('third_party_not_core')}")
        print(f"... not declared in ANY extra: {info.get('undeclared_any')}")
        if findings:
            rc = 1
            print("FINDINGS:")
            for f in findings:
                print(" -", f)
        else:
            print("clean: no findings")
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
