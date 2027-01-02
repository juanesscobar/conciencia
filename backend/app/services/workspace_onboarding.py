"""Read-only developer onboarding report for an unfamiliar project folder (Phase E).

Rules: never executes project code or scripts; never reads secret file contents
(only notes their presence); bounded reads (bounded manifests, skipping excluded
directories); every conclusion is labelled observed / inferred / unavailable.
"""

from __future__ import annotations

import json
import os
import shutil
import tomllib
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.services import workspace_registry

MAX_MANIFEST_BYTES = 128 * 1024
MAX_ENTRIES = 200
MANIFEST_FILES = (
    "pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.py", "setup.cfg",
    "package.json", "go.mod", "Cargo.toml", "composer.json", "pom.xml", "Gemfile",
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "Makefile", "tsconfig.json",
)
CONFIG_HINTS = (".env", ".env.example", ".nvmrc", ".python-version", "ruff.toml", ".ruff.toml",
                "pytest.ini", "tox.ini", "jest.config.js", "vite.config.ts", "vite.config.js")
CI_PATHS = (".github/workflows", ".gitlab-ci.yml", ".circleci", "azure-pipelines.yml")
TOOL_CHECKS = ("python", "python3", "node", "npm", "git", "docker", "uv", "pip")


def _read_bounded(path: Path) -> Optional[str]:
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _project_deps(path: Path) -> dict:
    """Extract declared dependency names from manifests (no install, no execution)."""
    out: dict = {"manifests": [], "dependencies": {}, "scripts": {}, "requires": {}}

    pj = path / "package.json"
    if pj.is_file():
        raw = _read_bounded(pj)
        if raw:
            try:
                data = json.loads(raw)
                out["manifests"].append("package.json")
                deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
                out["dependencies"]["node"] = sorted(deps.keys())[:80]
                out["scripts"]["node"] = {k: v for k, v in (data.get("scripts") or {}).items()
                                          if k in {"test", "build", "dev", "start", "lint"}}
                if data.get("engines", {}).get("node"):
                    out["requires"]["node"] = str(data["engines"]["node"])
            except (ValueError, TypeError):
                pass

    pyproject = path / "pyproject.toml"
    if pyproject.is_file():
        raw = _read_bounded(pyproject)
        if raw:
            try:
                data = tomllib.loads(raw)
                out["manifests"].append("pyproject.toml")
                deps = list((data.get("project") or {}).get("dependencies") or [])
                out["dependencies"]["python"] = [d.split()[0].split(">")[0].split("=")[0] for d in deps][:80]
                req = (data.get("project") or {}).get("requires-python")
                if req:
                    out["requires"]["python"] = req
            except Exception:  # noqa: BLE001 - malformed manifest is reported as a finding
                out.setdefault("warnings", []).append("pyproject.toml could not be parsed")

    req_txt = path / "requirements.txt"
    if req_txt.is_file():
        raw = _read_bounded(req_txt) or ""
        out["manifests"].append("requirements.txt")
        names = []
        for line in raw.splitlines():
            line = line.strip()
            if line and not line.startswith("#") and not line.startswith("-"):
                names.append(line.split("==")[0].split(">=")[0].split("[")[0].strip())
        out["dependencies"].setdefault("python", names[:80])

    gomod = path / "go.mod"
    if gomod.is_file():
        out["manifests"].append("go.mod")
        for line in (_read_bounded(gomod) or "").splitlines():
            if line.startswith("go "):
                out["requires"]["go"] = line.split()[1]
    cargo = path / "Cargo.toml"
    if cargo.is_file():
        out["manifests"].append("Cargo.toml")
    if (path / "Dockerfile").is_file():
        out["manifests"].append("Dockerfile")
    for name in ("docker-compose.yml", "docker-compose.yaml"):
        if (path / name).is_file():
            out["manifests"].append(name)
    if (path / "Makefile").is_file():
        out["manifests"].append("Makefile")
        for line in (_read_bounded(path / "Makefile") or "").splitlines():
            if line and not line.startswith("\t") and ":" in line and not line.startswith("#"):
                target = line.split(":", 1)[0].strip()
                if target in {"test", "build", "dev", "run", "lint"}:
                    out["scripts"]["make"] = {**out["scripts"].get("make", {}), target: f"make {target}"}
    return out


def _architecture(path: Path) -> dict:
    """Top-level directory map (bounded; no execution, no content reads)."""
    dirs: list[dict] = []
    files_at_root: list[str] = []
    try:
        entries = sorted(path.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return {"top_level_dirs": [], "root_files": [], "note": "directory not readable"}
    for entry in entries[:MAX_ENTRIES]:
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            if entry.name in workspace_registry.EXCLUDED_DIRS:
                continue
            count = 0
            try:
                for sub in entry.rglob("*"):
                    if sub.is_file() and not any(part in workspace_registry.EXCLUDED_DIRS for part in sub.parts):
                        count += 1
                    if count >= 5000:
                        break
            except OSError:
                pass
            dirs.append({"name": entry.name, "files": count})
        elif entry.is_file():
            files_at_root.append(entry.name)
            if len(files_at_root) >= 40:
                break
    return {"top_level_dirs": dirs[:25], "root_files": files_at_root}


def _configuration(path: Path) -> dict:
    present = [name for name in CONFIG_HINTS if (path / name).exists()]
    ci = [name for name in CI_PATHS if (path / name).exists()]
    return {
        "config_files": present,
        "ci": ci,
        "has_git": (path / ".git").exists(),
        "has_gitignore": (path / ".gitignore").is_file(),
    }


def _security_observations(path: Path) -> list[dict]:
    obs: list[dict] = []
    if (path / ".env").is_file():
        obs.append({"severity": "warn", "code": "env_present",
                    "message": ".env exists (content not read); ensure it is gitignored and never committed"})
    if not (path / ".gitignore").is_file():
        obs.append({"severity": "info", "code": "no_gitignore", "message": "no .gitignore found"})
    risky = []
    for name in (".env", "id_rsa", "id_ed25519", "server.pem"):
        if (path / name).exists():
            risky.append(name)
    if risky:
        obs.append({"severity": "info", "code": "sensitive_filenames",
                    "message": f"sensitive-looking files present (never indexed): {', '.join(risky)}"})
    return obs


def build_onboarding_report(db: Session, path: str | Path, *, label: Optional[str] = None) -> dict:
    """Build the onboarding report. Read-only with respect to the target folder."""
    target = workspace_registry.canonical_path(path)
    if not target.is_dir():
        raise ValueError(f"not a directory: {target}")

    stack = workspace_registry.detect_stack(target)
    git = workspace_registry.git_facts(target)
    deps = _project_deps(target)
    arch = _architecture(target)
    config = _configuration(target)
    security = _security_observations(target)

    tools = {name: bool(shutil.which(name)) for name in TOOL_CHECKS}
    test_build: list[str] = []
    for runner, scripts in (deps.get("scripts") or {}).items():
        for name in sorted(scripts):
            test_build.append(f"{runner}: {name} -> {scripts[name]}")

    unavailable = []
    if not git.get("is_repo"):
        unavailable.append("git facts unavailable (not a git repository)")
    if not deps["manifests"]:
        unavailable.append("no dependency manifest detected (stack unknown)")
    if not (target / ".conciencia" / "project.yaml").is_file():
        unavailable.append("no .conciencia metadata (optional; run `conciencia init`)")

    inferred = [f"stack inferred from marker files: {', '.join(stack['stacks'])}"] if stack["stacks"] else []

    next_actions = []
    if not deps["manifests"]:
        next_actions.append("confirm the folder contains a project manifest (pyproject.toml, package.json, ...)")
    if test_build:
        next_actions.append("review detected test/build commands; run them only after explicit approval")
    else:
        next_actions.append("no test/build commands detected in manifests; document them manually")
    next_actions.append("register and index: `conciencia workspace add <path>` then `conciencia workspace scan`")

    report = {
        "mode": "read-only",
        "target": {"path": str(target), "label": label or target.name},
        "stack": stack,
        "git": git,
        "dependency_manifests": {"present": deps["manifests"], "dependencies": deps["dependencies"],
                                 "requires": deps["requires"]},
        "architecture": arch,
        "configuration": config,
        "development_requirements": {"detected_tools": tools, "declared": deps["requires"]},
        "test_build_instructions": {"commands": test_build, "executed": False},
        "runtime_compatibility": {
            "conciencia_runtimes": "see `conciencia runtime --json` (static preflight; nothing executed)",
        },
        "security_observations": security,
        "context_pack": None,
        "next_actions": next_actions,
        "observed": {"stack": stack, "git": git, "manifests": deps["manifests"]},
        "inferred": inferred,
        "unavailable": unavailable,
        "warnings": deps.get("warnings", []),
    }
    return report


def persist_context_pack(db: Session, report: dict) -> dict:
    """Store the onboarding report as a ContextPack (local DB; additive)."""
    from app.models.context_pack import ContextPack

    target = report["target"]
    root = None
    try:
        for candidate in workspace_registry.list_roots(db):
            if candidate.get("path") == target.get("path"):
                root = candidate
                break
    except Exception:  # noqa: BLE001
        root = None
    content = {
        "kind": "onboarding",
        "root_id": root["id"] if root else None,
        "target": target,
        "stack": report["stack"],
        "git": report["git"],
        "dependency_manifests": report["dependency_manifests"],
        "architecture": report["architecture"],
        "configuration": report["configuration"],
        "development_requirements": report["development_requirements"],
        "test_build_instructions": report["test_build_instructions"],
        "security_observations": report["security_observations"],
        "next_actions": report["next_actions"],
        "observed": report["observed"],
        "inferred": report["inferred"],
        "unavailable": report["unavailable"],
    }
    pack = ContextPack(title=f"Onboarding: {target['label']}"[:200], source="conciencia",
                       target="onboarding", content=content)
    db.add(pack)
    db.commit()
    db.refresh(pack)
    return {"id": pack.id, "title": pack.title}


def render_onboarding_markdown(report: dict) -> str:
    lines = [f"# Onboarding report — {report['target']['label']} (read-only)", ""]
    lines.append(f"Path: `{report['target']['path']}`  ·  mode: {report['mode']}  ·  nothing was executed.")
    lines.append("")
    lines.append("## Stack")
    lines.append(f"- stacks (inferred from markers): {', '.join(report['stack']['stacks']) or 'unknown'}")
    lines.append(f"- markers: {', '.join(m['marker'] for m in report['stack']['markers']) or 'none'}")
    lines.append("")
    lines.append("## Git")
    g = report["git"]
    lines.append(f"- repo: {g.get('is_repo')} · branch: {g.get('branch')} · head: {g.get('head')} · dirty: {g.get('dirty_files')}")
    lines.append("")
    lines.append("## Dependency manifests")
    for m in report["dependency_manifests"]["present"] or ["none detected"]:
        lines.append(f"- {m}")
    req = report["dependency_manifests"].get("requires") or {}
    if req:
        lines.append(f"- declared requirements: {req}")
    lines.append("")
    lines.append("## Architecture (top level)")
    for d in report["architecture"]["top_level_dirs"]:
        lines.append(f"- {d['name']}/ ({d['files']} files)")
    if report["architecture"]["root_files"]:
        lines.append(f"- root files: {', '.join(report['architecture']['root_files'][:15])}")
    lines.append("")
    lines.append("## Configuration")
    lines.append(f"- config files: {', '.join(report['configuration']['config_files']) or 'none'}")
    lines.append(f"- CI: {', '.join(report['configuration']['ci']) or 'none detected'}")
    lines.append("")
    lines.append("## Test / build commands (detected, NOT executed)")
    for c in report["test_build_instructions"]["commands"]:
        lines.append(f"- {c}")
    if not report["test_build_instructions"]["commands"]:
        lines.append("- none detected in manifests")
    lines.append("")
    lines.append("## Security observations")
    for o in report["security_observations"] or [{"severity": "info", "message": "no observations"}]:
        lines.append(f"- [{o['severity']}] {o['message']}")
    lines.append("")
    if report["inferred"]:
        lines.append("## Inferred")
        lines += [f"- {x}" for x in report["inferred"]]
        lines.append("")
    if report["unavailable"]:
        lines.append("## Unavailable")
        lines += [f"- {x}" for x in report["unavailable"]]
        lines.append("")
    lines.append("## Next actions")
    lines += [f"- {a}" for a in report["next_actions"]]
    return "\n".join(lines) + "\n"
