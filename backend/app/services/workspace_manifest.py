"""Portable Workspace Manifest v1 (Conciencia Connect — H0 slice).

Local export/import with preview. Secrets are excluded by construction:
secret-looking setting keys/fields are never serialized. Nothing here creates
accounts, network calls or cloud sync.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

MANIFEST_KIND = "conciencia.workspace.manifest"
MANIFEST_VERSION = 2

SECRET_WORDS = (
    "password", "passwd", "secret", "token", "api_key", "apikey", "api-key",
    "private_key", "credential", "authorization", "bearer",
)


def is_secret_key(key: str) -> bool:
    low = str(key or "").lower()
    return any(word in low for word in SECRET_WORDS)


def sanitize(value: Any) -> Any:
    """Recursively drop secret-looking keys (export/import never carry them)."""
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items() if not is_secret_key(str(k))}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    return value


def sanitize_text(value):
    """Redact secret-looking substrings in textual values (not only field names)."""
    if isinstance(value, str):
        try:
            from app.services.workspace_registry import redact_secrets

            return redact_secrets(value)
        except Exception:  # noqa: BLE001
            return value
    if isinstance(value, dict):
        return {k: sanitize_text(v) for k, v in value.items() if not is_secret_key(str(k))}
    if isinstance(value, list):
        return [sanitize_text(v) for v in value]
    return value


def _canonical(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)


def checksum(payload: dict) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------

def build_manifest(db: Session) -> dict:
    """Build a portable manifest from local DB state. Excludes secrets by construction."""
    from app.models.agent import Agent
    from app.models.context_pack import ContextPack
    from app.models.project import Project
    from app.models.setting import Setting
    from app.models.workflow import Workflow
    from app.models.workspace import WorkspaceRoot

    workspaces = [
        {
            "label": root.label, "kind": root.kind, "path": root.path,
            "active": bool(root.active), "exclude_globs": list(root.exclude_globs or []),
            "uid": root.uid, "policy": root.policy or "local-only",
        }
        for root in db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).order_by(
            WorkspaceRoot.created_at.asc()).all()
    ]

    projects = [
        {
            "name": p.name, "description": p.description,
            "status": getattr(p.status, "value", str(p.status)),
            "priority": getattr(p.priority, "value", str(p.priority)),
            "category": getattr(p.category, "value", str(p.category)),
            "github_repo": p.github_repo, "tech_stack": list(p.tech_stack or []),
        }
        for p in db.query(Project).order_by(Project.created_at.asc()).all()
    ]

    settings = {}
    for row in db.query(Setting).all():
        if not row.key or is_secret_key(row.key):
            continue
        settings[row.key] = row.value
    settings = sanitize(settings)

    context_packs = []
    for pack in db.query(ContextPack).order_by(ContextPack.created_at.asc()).limit(200).all():
        context_packs.append({
            "title": pack.title, "source": pack.source, "target": pack.target,
            "project_id": pack.project_id, "content": sanitize(pack.content or {}),
        })

    agents = [
        {
            "name": a.name, "role": getattr(a.role, "value", str(a.role)),
            "runtime": getattr(a.runtime, "value", str(a.runtime)),
            "provider": getattr(a.provider, "value", str(a.provider)),
            "model": a.model, "autonomy_level": getattr(a.autonomy_level, "value", str(a.autonomy_level)),
            "capabilities": list(a.capabilities or []),
        }
        for a in db.query(Agent).order_by(Agent.name.asc()).all()
    ]

    workflows = [
        {"name": w.name, "status": getattr(w.status, "value", str(w.status)), "definition": sanitize(w.definition or [])}
        for w in db.query(Workflow).order_by(Workflow.name.asc()).all()
    ]

    from app.models.connect import Schedule
    from app.models.deliverable import Deliverable
    from app.models.mission import Mission

    missions = [
        {"name": sanitize_text(mi.name), "objective": sanitize_text(mi.objective), "type": mi.type,
         "status": mi.status, "outcome": sanitize_text(mi.outcome or {})}
        for mi in db.query(Mission).order_by(Mission.created_at.desc()).limit(100).all()
    ]
    deliverables = [
        {"title": sanitize_text(d.title), "description": sanitize_text(d.description),
         "type": getattr(d.type, "value", str(d.type)), "status": getattr(d.status, "value", str(d.status)),
         "external_id": d.external_id, "url": d.url}
        for d in db.query(Deliverable).order_by(Deliverable.created_at.desc()).limit(100).all()
    ]
    schedules = [
        {"name": sc.name, "kind": sc.kind, "interval_minutes": sc.interval_minutes, "root_ref": sc.root_ref}
        for sc in db.query(Schedule).order_by(Schedule.created_at.asc()).all()
    ]
    from app.models.harness import Harness
    from app.models.workflow import Workflow as _Wf

    harnesses = [
        {"name": h.name, "version": h.version, "description": sanitize_text(h.description),
         "spec": sanitize(spec) if False else sanitize(h.spec or {}), "status": h.status}
        for h in db.query(Harness).order_by(Harness.name.asc()).limit(100).all()
    ]
    _totals = {"missions": db.query(Mission).count(), "deliverables": db.query(Deliverable).count(),
               "context_packs": db.query(ContextPack).count() if "ContextPack" in dir() else None}
    payload = {
        "workspaces": workspaces,
        "projects": sanitize_text(projects),
        "settings": settings,
        "context_packs": context_packs,
        "agents": agents,
        "workflows": workflows,
        "missions": missions,
        "deliverables": deliverables,
        "schedules": schedules,
        "harnesses": harnesses,
        "meta": {"export_limits": {"missions": 100, "deliverables": 100, "context_packs": 200, "harnesses": 100},
                 "truncated": {"missions": _totals["missions"] > 100, "deliverables": _totals["deliverables"] > 100},
                 "caches_excluded": ["workspace_artifacts", "workspace_fts"],
                 "irreplaceable_sections": ["workspaces", "projects", "context_packs", "missions",
                                            "deliverables", "settings", "agents", "workflows", "schedules"],
                 "secrets_excluded": True},
    }
    return {
        "manifest_version": MANIFEST_VERSION,
        "kind": MANIFEST_KIND,
        "generated_at": _now(),
        "generator": "conciencia",
        "secrets_excluded": True,
        "payload": payload,
        "checksum": checksum(payload),
    }


SECTION_KEYS = ("workspaces", "projects", "settings", "context_packs", "agents", "workflows",
                "missions", "deliverables", "schedules")


def filter_sections(manifest: dict, sections: Optional[list[str]]) -> dict:
    """Return a manifest restricted to the requested payload sections (checksum recomputed)."""
    if not sections:
        return manifest
    wanted = {sec.strip() for sec in sections if sec and sec.strip()}
    unknown = sorted(wanted - set(SECTION_KEYS))
    if unknown:
        raise ValueError(f"unknown manifest section(s): {', '.join(unknown)}")
    payload = {k: v for k, v in manifest["payload"].items() if k in wanted or k == "meta"}
    out = dict(manifest)
    out["payload"] = payload
    out["checksum"] = checksum(payload)
    return out


def export_manifest(db: Session, *, path: Optional[str] = None, sections: Optional[list[str]] = None) -> dict:
    manifest = filter_sections(build_manifest(db), sections)
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, indent=2, ensure_ascii=False, default=str)
    return manifest


# ---------------------------------------------------------------------------
# import preview / apply
# ---------------------------------------------------------------------------

def validate_manifest(manifest: dict) -> dict:
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    if manifest.get("kind") != MANIFEST_KIND:
        raise ValueError(f"unsupported manifest kind: {manifest.get('kind')!r}")
    version = manifest.get("manifest_version")
    if version not in (1, MANIFEST_VERSION):
        raise ValueError(f"unsupported manifest version: {version!r}")
    payload = manifest.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("manifest payload is missing")
    if manifest.get("checksum") != checksum(payload):
        raise ValueError("manifest checksum mismatch (file modified or corrupted)")
    return payload


def preview_import(db: Session, manifest: dict) -> dict:
    """Compute what an import would do without modifying anything."""
    from app.models.context_pack import ContextPack
    from app.models.project import Project
    from app.models.setting import Setting

    payload = validate_manifest(manifest)
    plan = {
        "workspaces": {"new": [], "existing": [], "missing_path": []},
        "projects": {"new": [], "existing": []},
        "settings": {"new": [], "existing": []},
        "context_packs": {"new": [], "existing": []},
        "agents_skipped": len(payload.get("agents") or []),
        "workflows_skipped": len(payload.get("workflows") or []),
        "missions_exported_not_imported": len(payload.get("missions") or []),
        "deliverables_exported_not_imported": len(payload.get("deliverables") or []),
        "schedules_available": len(payload.get("schedules") or []),
        "manifest_version": manifest.get("manifest_version"),
        "secrets_excluded": bool(manifest.get("secrets_excluded")),
        "requires_confirmation": True,
        "applied": False,
    }
    existing_paths = {}
    from app.models.workspace import WorkspaceRoot

    for root in db.query(WorkspaceRoot).all():
        existing_paths[root.path] = root
    from pathlib import Path as _Path

    for ws in payload.get("workspaces") or []:
        path = ws.get("path")
        if path in existing_paths:
            plan["workspaces"]["existing"].append(ws.get("label"))
        elif path and _Path(path).is_dir():
            plan["workspaces"]["new"].append(ws.get("label"))
        else:
            plan["workspaces"]["missing_path"].append(ws.get("label"))

    known_projects = {p.name.lower(): p for p in db.query(Project).all()}
    for proj in payload.get("projects") or []:
        name = str(proj.get("name") or "").strip()
        if not name:
            continue
        if name.lower() in known_projects:
            plan["projects"]["existing"].append(name)
        else:
            plan["projects"]["new"].append(name)

    known_settings = {row.key for row in db.query(Setting).all()}
    for key in (payload.get("settings") or {}):
        if is_secret_key(key):
            continue
        (plan["settings"]["existing"] if key in known_settings else plan["settings"]["new"]).append(key)

    known_packs = {(p.title, p.source) for p in db.query(ContextPack).all()}
    for pack in payload.get("context_packs") or []:
        title = pack.get("title")
        source = pack.get("source")
        if (title, source) in known_packs:
            plan["context_packs"]["existing"].append(title)
        else:
            plan["context_packs"]["new"].append(title)

    from app.models.agent import Agent as _Ag
    from app.models.connect import Schedule as _Sc
    from app.models.deliverable import Deliverable as _Dl
    from app.models.harness import Harness as _Ha
    from app.models.mission import Mission as _Mi
    from app.models.workflow import Workflow as _Wf

    for sec, model, fld in (("agents", _Ag, "name"), ("workflows", _Wf, "name"), ("harnesses", _Ha, "name"),
                            ("missions", _Mi, "name"), ("deliverables", _Dl, "title"), ("schedules", _Sc, "name")):
        existing_names = {str(getattr(o, fld) or "").lower() for o in db.query(model).all()}
        items = payload.get(sec) or []
        key = "name" if fld == "name" else "title"
        plan[sec] = {
            "new": [str(i.get(key)) for i in items if str(i.get(key) or "").lower() not in existing_names],
            "existing": [str(i.get(key)) for i in items if str(i.get(key) or "").lower() in existing_names],
        }
    return plan


def _apply_remap(path: str | None, remap: Optional[dict]) -> str | None:
    if not path or not remap:
        return path
    for old in sorted(remap, key=len, reverse=True):
        if path == old:
            return remap[old]
        if path.startswith(old.rstrip("\\/") + "\\") or path.startswith(old.rstrip("/") + "/"):
            return remap[old].rstrip("\\/") + path[len(old):]
    return path


def import_manifest(db: Session, manifest: dict, *, apply: bool = False,
                    remap: Optional[dict] = None, sections: Optional[list[str]] = None) -> dict:
    """Import a manifest. Without ``apply=True`` returns the preview only (no changes)."""
    from app.models.context_pack import ContextPack
    from app.models.project import Project
    from app.models.setting import Setting
    from app.services import workspace_registry

    manifest = filter_sections(manifest, sections)
    plan = preview_import(db, manifest)
    if remap:
        payload_check = manifest["payload"]
        plan["remap"] = remap
        plan["remapped_workspaces"] = [
            {"from": w.get("path"), "to": _apply_remap(w.get("path"), remap)}
            for w in (payload_check.get("workspaces") or [])
        ]
    if not apply:
        return plan
    payload = manifest["payload"]

    known_projects = {p.name.lower(): p for p in db.query(Project).all()}
    created_projects = 0
    for proj in payload.get("projects") or []:
        name = str(proj.get("name") or "").strip()
        if not name or name.lower() in known_projects:
            continue
        project = Project(name=name[:255], description=proj.get("description"))
        if proj.get("github_repo"):
            project.github_repo = proj["github_repo"]
        if proj.get("tech_stack"):
            project.tech_stack = list(proj["tech_stack"])
        db.add(project)
        known_projects[name.lower()] = project
        created_projects += 1

    db.flush()  # make imported projects visible to workspace_registry._ensure_project (autoflush=False)
    created_roots = 0
    for ws in payload.get("workspaces") or []:
        if not ws.get("path"):
            continue
        target_path = _apply_remap(ws["path"], remap) if remap else ws["path"]
        try:
            res = workspace_registry.add_root(
                db, target_path, label=ws.get("label"), kind=ws.get("kind") or "folder",
                exclude_globs=ws.get("exclude_globs") or [],
            )
            if not res.get("existing"):
                created_roots += 1
            if ws.get("uid"):
                from app.models.workspace import WorkspaceRoot as _WR

                row = db.query(_WR).filter(_WR.path == target_path, _WR.active.is_(True)).first()
                if row is not None and not row.uid:
                    row.uid = ws["uid"]
                    db.commit()
        except (ValueError, OSError):
            continue  # missing/invalid path already reported in preview

    created_settings = 0
    for key, value in (payload.get("settings") or {}).items():
        if is_secret_key(key):
            continue
        if db.query(Setting).filter(Setting.key == key).first() is not None:
            continue  # never overwrite an existing local setting
        db.add(Setting(key=key, value=value))
        created_settings += 1

    created_packs = 0
    known_packs = {(p.title, p.source) for p in db.query(ContextPack).all()}
    for pack in payload.get("context_packs") or []:
        title = pack.get("title")
        source = pack.get("source") or "conciencia"
        if not title or (title, source) in known_packs:
            continue
        db.add(ContextPack(title=title[:200], source=source, target=pack.get("target"),
                           project_id=pack.get("project_id"), content=sanitize(pack.get("content") or {})))
        known_packs.add((title, source))
        created_packs += 1

    from app.models.agent import Agent, AgentRole, AgentStatus, AgentType, AgentRuntime, AgentProvider, AutonomyLevel
    from app.models.connect import Schedule
    from app.models.deliverable import Deliverable, DeliverableStatus, DeliverableType
    from app.models.harness import Harness
    from app.models.mission import Mission
    from app.models.workflow import Workflow

    created_agents = created_workflows = created_harnesses = created_missions = created_deliverables = created_schedules = 0
    known_agents = {a.name.lower() for a in db.query(Agent).all()}
    for ag in payload.get("agents") or []:
        name = str(ag.get("name") or "").strip()
        if not name or name.lower() in known_agents:
            continue
        try:
            role = getattr(AgentRole, str(ag.get("role") or "dev").upper(), None)
            if role is None:
                continue
            db.add(Agent(name=name[:255], role=role, type=AgentType.SYSTEM, status=AgentStatus.IDLE,
                         personality=ag.get("personality") or "",
                         capabilities=list(ag.get("capabilities") or []),
                         autonomy_level=getattr(AutonomyLevel, str(ag.get("autonomy_level") or "PREVIEW").upper(), AutonomyLevel.PREVIEW),
                         runtime=getattr(AgentRuntime, str(ag.get("runtime") or "GENERIC").upper(), AgentRuntime.GENERIC),
                         provider=getattr(AgentProvider, str(ag.get("provider") or "DEEPSEEK").upper(), AgentProvider.DEEPSEEK),
                         model=ag.get("model")))
            known_agents.add(name.lower())
            created_agents += 1
        except Exception:  # noqa: BLE001
            continue

    known_wf = {w.name.lower() for w in db.query(Workflow).all()}
    for wf in payload.get("workflows") or []:
        name = str(wf.get("name") or "").strip()
        if not name or name.lower() in known_wf:
            continue
        try:
            db.add(Workflow(name=name[:255], definition=wf.get("definition") or [], status="paused"))
            known_wf.add(name.lower())
            created_workflows += 1
        except Exception:  # noqa: BLE001
            continue

    known_h = {h.name.lower() for h in db.query(Harness).all()}
    for h in payload.get("harnesses") or []:
        name = str(h.get("name") or "").strip()
        if not name or name.lower() in known_h:
            continue
        try:
            db.add(Harness(name=name[:100], version=str(h.get("version") or "1.0.0"),
                           description=h.get("description"), spec=h.get("spec") or {}, status="draft"))
            known_h.add(name.lower())
            created_harnesses += 1
        except Exception:  # noqa: BLE001
            continue

    SAFE_STATUS = {"completed", "failed", "cancelled", "draft"}
    known_m = {(mi.name or "").lower() for mi in db.query(Mission).all()}
    for mi in payload.get("missions") or []:
        name = str(mi.get("name") or "").strip()
        if not name or name.lower() in known_m:
            continue
        try:
            orig = str(mi.get("status") or "draft").lower()
            status = orig if orig in SAFE_STATUS else "draft"
            db.add(Mission(name=name[:200], objective=mi.get("objective") or "",
                           type=mi.get("type") or "research", status=status,
                           outcome=mi.get("outcome") or {}, budget={}, approval_policy={}))
            known_m.add(name.lower())
            created_missions += 1
        except Exception:  # noqa: BLE001
            continue

    known_d = {(d.title or "").lower() for d in db.query(Deliverable).all()}
    for dl in payload.get("deliverables") or []:
        title = str(dl.get("title") or "").strip()
        if not title or title.lower() in known_d:
            continue
        try:
            try:
                dtype = DeliverableType(str(dl.get("type") or "report").lower())
            except Exception:  # noqa: BLE001
                dtype = DeliverableType.REPORT
            db.add(Deliverable(title=title[:255], description=dl.get("description"), type=dtype,
                               status=DeliverableStatus.DRAFT, url=dl.get("url"),
                               external_id=dl.get("external_id"), author_type="system"))
            known_d.add(title.lower())
            created_deliverables += 1
        except Exception:  # noqa: BLE001
            continue

    known_s = {sc.name.lower() for sc in db.query(Schedule).all()}
    for sc in payload.get("schedules") or []:
        name = str(sc.get("name") or "").strip()
        kind = str(sc.get("kind") or "")
        if not name or kind not in ("workspace.maintenance", "workspace.rescan", "workspace.diagnose", "workspace.audit"):
            continue
        if name.lower() in known_s:
            continue
        try:
            db.add(Schedule(name=name[:160], kind=kind, interval_minutes=int(sc.get("interval_minutes") or 60),
                            enabled=False, paused=True, root_ref=None))
            known_s.add(name.lower())
            created_schedules += 1
        except Exception:  # noqa: BLE001
            continue

    db.commit()
    plan["applied"] = True
    plan["created"] = {"projects": created_projects, "workspaces": created_roots,
                       "settings": created_settings, "context_packs": created_packs,
                       "agents": created_agents, "workflows": created_workflows,
                       "harnesses": created_harnesses, "missions": created_missions,
                       "deliverables": created_deliverables, "schedules": created_schedules}
    return plan
