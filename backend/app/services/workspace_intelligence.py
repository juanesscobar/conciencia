"""Deterministic Workspace Intelligence (update 3.5): related repos, duplicates, inactivity, discovery, daily brief."""

from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.services import workspace_registry


REPO_ALIASES = {
    "github.com/juanesscobar/mission-control": "github.com/juanesscobar/conciencia",
}


def normalize_remote(url: str) -> str:
    """Normalize git remote URL to host/owner/repo (lowercase, no .git, known renames mapped)."""
    u = (url or "").strip()
    if not u:
        return ""
    out = None
    m = re.match(r"^(?:https?|ssh|git)://(?:[^@/]+@)?([^/:]+)(?::\d+)?/(.+?)(?:\.git)?/?$", u)
    if m:
        out = f"{m.group(1).lower()}/{m.group(2).strip('/').lower()}"
    if out is None:
        m = re.match(r"^(?:[^@]+@)?([^:]+):(.+?)(?:\.git)?/?$", u)
        if m:
            out = f"{m.group(1).lower()}/{m.group(2).strip('/').lower()}"
    if out is None:
        out = u.lower().rstrip("/")
    return REPO_ALIASES.get(out, out)


def git_remote_urls(path: str | Path) -> list[str]:
    try:
        p = subprocess.run(["git", "-C", str(path), "remote", "-v"], capture_output=True, text=True, timeout=4)
    except Exception:  # noqa: BLE001
        return []
    urls: list[str] = []
    for line in (p.stdout or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] not in urls:
            urls.append(parts[1])
    return urls


def git_worktrees(path: str | Path) -> list[dict]:
    try:
        p = subprocess.run(["git", "-C", str(path), "worktree", "list", "--porcelain"],
                           capture_output=True, text=True, timeout=4)
    except Exception:  # noqa: BLE001
        return []
    rows, cur = [], {}
    for line in (p.stdout or "").splitlines():
        if not line.strip():
            if cur:
                rows.append(cur)
                cur = {}
            continue
        k, _, v = line.partition(" ")
        cur[k] = v.strip() or True
    if cur:
        rows.append(cur)
    return [{"path": r.get("worktree"), "branch": r.get("branch"), "head": r.get("HEAD")} for r in rows]


def venv_facts(path: str | Path) -> list[dict]:
    out = []
    for name in (".venv", "venv", "env"):
        cfg = Path(path) / name / "pyvenv.cfg"
        if cfg.is_file():
            info = {"path": str(Path(path) / name), "version": None}
            for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().lower().startswith("version"):
                    info["version"] = line.split("=", 1)[1].strip() if "=" in line else None
            out.append(info)
    return out


def workspace_insights(db: Session, *, inactive_days: int = 30) -> dict:
    """Deterministic workspace intelligence: observed facts, inferences, recommendations (no LLM)."""
    from sqlalchemy import func

    from app.models.workspace import WorkspaceArtifact, WorkspaceRoot

    roots = db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).all()
    now = datetime.utcnow()
    observed = {"roots": [], "related_groups": [], "duplicates": [], "inactive": [], "virtualenvs": [], "worktrees": []}
    inferred: list[str] = []
    recommendations: list[str] = []
    by_remote: dict[str, list[str]] = {}

    for r in roots:
        p = Path(r.path)
        facts = workspace_registry.git_facts(p) if p.is_dir() else {"is_repo": False}
        remotes = [normalize_remote(u) for u in (git_remote_urls(p) if p.is_dir() else [])]
        remotes = sorted({x for x in remotes if x})
        arts = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.root_id == r.id).all()
        max_mtime = max((a.mtime for a in arts if a.mtime), default=None)
        observed["roots"].append({"label": r.label, "path": r.path, "uid": r.uid, "policy": r.policy,
                                  "remotes": remotes, "git": facts if facts.get("is_repo") else None,
                                  "artifacts": len(arts),
                                  "mtime_max": max_mtime.isoformat() if max_mtime else None})
        for rem in remotes:
            by_remote.setdefault(rem, []).append(r.label)
        if max_mtime and (now - max_mtime) > timedelta(days=inactive_days):
            observed["inactive"].append({"label": r.label, "last_activity": max_mtime.isoformat()})
            recommendations.append(f"root '{r.label}' has no modifications for >{inactive_days}d (observed mtime)")
        observed["virtualenvs"].extend([{**v, "root": r.label} for v in venv_facts(p)])
        observed["worktrees"].extend([{**w, "root": r.label} for w in (git_worktrees(p) if facts.get("is_repo") else [])][:10])
        if p.is_dir() and not (p / ".conciencia" / "project.yaml").is_file():
            recommendations.append(f"root '{r.label}': optional .conciencia metadata missing (run: conciencia init)")

    observed["related_groups"] = [{"remote": k, "labels": v} for k, v in by_remote.items() if len(v) > 1]
    for g in observed["related_groups"]:
        inferred.append(f"workspaces {g['labels']} share git remote {g['remote']} (possible clones/related repos)")

    dup_rows = (db.query(WorkspaceArtifact.sha256, func.count(WorkspaceArtifact.id))
                .filter(WorkspaceArtifact.sha256.isnot(None))
                .group_by(WorkspaceArtifact.sha256)
                .having(func.count(WorkspaceArtifact.id) > 1).limit(20).all())
    for sha, count in dup_rows:
        items = db.query(WorkspaceArtifact).filter(WorkspaceArtifact.sha256 == sha).limit(5).all()
        observed["duplicates"].append({"sha256": sha[:16], "count": int(count),
                                       "paths": [i.rel_path for i in items]})
    dup_sub = (db.query(WorkspaceArtifact.sha256).filter(WorkspaceArtifact.sha256.isnot(None))
               .group_by(WorkspaceArtifact.sha256).having(func.count(WorkspaceArtifact.id) > 1).subquery())
    observed["duplicates_total"] = int(db.query(func.count()).select_from(dup_sub).scalar() or 0)
    if observed["duplicates_total"]:
        recommendations.append(f"{observed['duplicates_total']} duplicated file hashes detected (exact duplicates; no automatic deletion)")

    return {
        "observed": observed,
        "inferred": inferred,
        "recommendations": recommendations,
        "sources": ["workspace_roots", "workspace_artifacts", "git (read-only)", "filesystem"],
        "deterministic": True,
    }


def _purpose(stacks: list[str]) -> str:
    s = set(stacks)
    if "docker" in s and len(s) > 1:
        return "containerized stack" + (" + " + ", ".join(sorted(s - {"docker"})) if s - {"docker"} else "")
    if "python" in s:
        return "Python project"
    if "node" in s or "typescript" in s:
        return "Node.js/TypeScript project"
    if "go" in s:
        return "Go module"
    if "rust" in s:
        return "Rust crate"
    return "project (" + ", ".join(sorted(s)) + ")"


def discover_candidates(path: str | Path, *, max_candidates: int = 12) -> dict:
    """Opt-in discovery of candidate project folders under an explicit directory (read-only preview)."""
    base = workspace_registry.canonical_path(path)
    if not base.is_dir():
        raise ValueError(f"not a directory: {base}")
    home = workspace_registry.canonical_path(Path.home())
    if base == home or base == Path(base.anchor):
        raise ValueError("refusing automatic discovery directly under HOME or a filesystem root; pass a narrower directory")
    cands = []
    for entry in sorted(base.iterdir(), key=lambda x: x.name.lower()):
        try:
            if not entry.is_dir() or entry.is_symlink() or entry.name.startswith(".") or entry.name in workspace_registry.EXCLUDED_DIRS:
                continue
        except OSError:
            continue
        stack = workspace_registry.detect_stack(entry, max_depth=0)
        if not stack["stacks"]:
            continue
        files, size = 0, 0
        try:
            for f in entry.rglob("*"):
                if f.is_file() and not any(part in workspace_registry.EXCLUDED_DIRS or part.endswith(".egg-info") for part in f.parts):
                    files += 1
                    size += f.stat().st_size if f.exists() else 0
                if files >= 400:
                    break
        except OSError:
            pass
        cands.append({"path": str(entry), "name": entry.name, "stacks": stack["stacks"],
                      "markers": [m["marker"] for m in stack["markers"]][:6],
                      "files_estimate": files, "size_estimate_bytes": size, "purpose": _purpose(stack["stacks"])})
        if len(cands) >= max_candidates:
            break
    return {"base": str(base), "candidates": cands,
            "note": "read-only preview; index explicitly with: conciencia workspace add <path>"}


def _pack_count(db: Session) -> int:
    try:
        from app.models.context_pack import ContextPack

        return int(db.query(ContextPack).count())
    except Exception:  # noqa: BLE001
        return 0


def _recent_deliverables(db: Session, limit: int = 5) -> list[dict]:
    try:
        from app.models.deliverable import Deliverable

        rows = db.query(Deliverable).order_by(Deliverable.created_at.desc()).limit(limit).all()
    except Exception:  # noqa: BLE001
        return []
    return [{"id": str(d.id), "title": d.title, "type": getattr(d.type, "value", str(d.type)),
             "status": getattr(d.status, "value", str(d.status)), "external_id": d.external_id,
             "created_at": d.created_at.strftime("%Y-%m-%dT%H:%M:%SZ") if d.created_at else None}
            for d in rows]


def _recent_audits(db: Session, limit: int = 5) -> list[dict]:
    """Recent deterministic workspace-audit missions (separate from generic completed missions)."""
    try:
        from app.models.mission import Mission

        rows = db.query(Mission).filter(Mission.type == "workspace-audit").order_by(
            Mission.created_at.desc()).limit(limit).all()
    except Exception:  # noqa: BLE001
        return []
    return [{"ref": "M-" + str(m.id)[:8], "id": str(m.id), "name": m.name, "status": m.status,
             "created_at": m.created_at.strftime("%Y-%m-%dT%H:%M:%SZ") if m.created_at else None} for m in rows]


def _backup_summary() -> dict:
    """Latest local backup (id, age, encrypted/portable) — never exposes paths or hashes."""
    try:
        from app.services import backup_service

        rows = backup_service.list_backups()
    except Exception:  # noqa: BLE001
        rows = []
    if not rows:
        return {"count": 0, "latest": None}
    latest = rows[0]
    return {"count": len(rows), "latest": {"id": latest.get("id"), "created_at": latest.get("created_at"),
                                           "encrypted": bool(latest.get("encrypted")),
                                           "portable": bool(latest.get("portable"))}}


def _sync_summary() -> dict:
    """Last sync state written by sync push/pull (absent file = never synced)."""
    import json as _json
    import os as _os
    from pathlib import Path as _Path

    home = _Path(_os.getenv("CONCIENCIA_HOME") or (_Path.home() / ".conciencia"))
    path = home / "sync_state.json"
    if not path.is_file():
        return {"state": "never", "last_sync_at": None, "remote": None}
    try:
        data = _json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"state": "unknown", "last_sync_at": None, "remote": None}
    return {"state": data.get("state") or "idle", "last_sync_at": data.get("last_sync_at"),
            "remote": data.get("remote"), "pushed": data.get("pushed"), "pulled": data.get("pulled")}


def daily_brief(db: Session, cwd: Optional[str] = None) -> dict:
    """Daily workspace intelligence brief: deterministic, reusable by CLI, MCP and future Hub."""
    from app.services import device_identity, scheduler_service, workspace_service
    from app.services.capability_readiness import execution_overview

    home = workspace_service.workspace_home(db, cwd=cwd)
    ins = workspace_insights(db)
    recent = workspace_registry.recent_artifacts(db, limit=5)
    try:
        schedules = scheduler_service.list_schedules(db)
    except Exception:  # noqa: BLE001
        schedules = []
    try:
        devices = device_identity.list_devices(db)
    except Exception:  # noqa: BLE001
        devices = []
    roots = workspace_registry.list_roots(db)
    actions = [{"action": r, "source": "workspace_intelligence"} for r in (ins.get("recommendations") or [])[:5]]
    for s in schedules:
        if s.get("next_run_at"):
            actions.append({"action": f"scheduled maintenance: {s['kind']} ({s['ref']}) at {s['next_run_at']}",
                            "source": "scheduler"})
    diagnostics = []
    for r in roots[:10]:
        try:
            diagnostics.append({"root": r["label"], "state": workspace_registry.workspace_doctor(db, r["short_id"]).get("state")})
        except Exception:  # noqa: BLE001
            diagnostics.append({"root": r["label"], "state": "unknown"})
    return {
        "state": {"status": "ok" if roots else "not_initialized", "roots": len(roots),
                  "artifacts": sum(int(r.get("artifacts") or 0) for r in roots)},
        "current_project": home.get("current"),
        "related_projects": ins.get("observed", {}).get("related_groups", []),
        "recent_changes": recent.get("items", [])[:5],
        "context_packs": _pack_count(db),
        "pending": {"approvals": home.get("pending_approvals", 0), "active_missions": home.get("active_missions", 0)},
        "diagnostics": diagnostics,
        "missions_active": home.get("active_work", [])[:5],
        "missions_planned": home.get("missions_planned", [])[:5],
        "missions_completed": home.get("missions_completed", [])[:5],
        "recent_audits": _recent_audits(db),
        "recent_deliverables": _recent_deliverables(db),
        "backups": _backup_summary(),
        "sync": _sync_summary(),
        "devices_count": len(devices),
        "runtimes": (execution_overview(db) or {}).get("overall"),
        "connect": {"device": devices[0] if devices else None, "remote": "not_available",
                    "policies": [{"label": r["label"], "policy": r.get("policy")} for r in roots]},
        "upcoming_maintenance": [{"ref": s["ref"], "kind": s["kind"], "next_run_at": s["next_run_at"]} for s in schedules],
        "recommended_actions": actions,
        "sources": ["workspace_registry", "workspace_service", "workspace_intelligence",
                    "scheduler_service", "device_identity", "capability_readiness"],
        "deterministic": True,
    }
