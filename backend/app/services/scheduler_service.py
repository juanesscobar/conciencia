"""Local deterministic scheduler foundation (v0.7.0b1): no LLM, no network, fixed job kinds."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.services import workspace_registry

KINDS = ("workspace.maintenance", "workspace.rescan", "workspace.diagnose")


def _iso(v):
    return v.isoformat() if v else None


def _sched_dict(s) -> dict:
    return {"id": str(s.id), "ref": str(s.id)[:8], "name": s.name, "kind": s.kind,
            "interval_minutes": s.interval_minutes, "enabled": bool(s.enabled), "paused": bool(s.paused),
            "root_ref": s.root_ref, "last_run_at": _iso(s.last_run_at), "next_run_at": _iso(s.next_run_at)}


def _run_dict(r) -> dict:
    return {"id": str(r.id), "schedule_id": str(r.schedule_id), "status": r.status,
            "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at), "stats": r.stats or {}}


def create_schedule(db, *, kind: str = "workspace.maintenance", interval_minutes: int = 60,
                    root_ref: str | None = None, name: str | None = None) -> dict:
    from app.models.connect import Schedule

    if kind not in KINDS:
        raise ValueError(f"unsupported schedule kind: {kind} (valid: {', '.join(KINDS)})")
    if int(interval_minutes) < 5:
        raise ValueError("interval_minutes must be >= 5")
    if root_ref:
        if workspace_registry.find_root(db, root_ref) is None:
            raise ValueError(f"workspace root not found: {root_ref}")
    s = Schedule(name=(name or f"{kind} every {interval_minutes}m")[:160], kind=kind,
                 interval_minutes=int(interval_minutes), root_ref=root_ref, enabled=True, paused=False,
                 next_run_at=datetime.utcnow())
    db.add(s)
    db.commit()
    db.refresh(s)
    return _sched_dict(s)


def list_schedules(db) -> list[dict]:
    from app.models.connect import Schedule

    return [_sched_dict(s) for s in db.query(Schedule).order_by(Schedule.created_at.asc()).all()]


def find_schedule(db, ref: str):
    from app.models.connect import Schedule

    ref = (ref or "").strip()
    for s in db.query(Schedule).all():
        if str(s.id).startswith(ref) or s.name.lower() == ref.lower():
            return s
    return None


def pause_schedule(db, ref: str) -> dict:
    s = find_schedule(db, ref)
    if s is None:
        raise ValueError(f"schedule not found: {ref}")
    s.paused = True
    db.commit()
    return _sched_dict(s)


def resume_schedule(db, ref: str) -> dict:
    s = find_schedule(db, ref)
    if s is None:
        raise ValueError(f"schedule not found: {ref}")
    s.paused = False
    s.next_run_at = datetime.utcnow()
    db.commit()
    return _sched_dict(s)


def remove_schedule(db, ref: str) -> dict:
    s = find_schedule(db, ref)
    if s is None:
        raise ValueError(f"schedule not found: {ref}")
    out = _sched_dict(s)
    db.delete(s)
    db.commit()
    out["removed"] = True
    return out


def run_schedule(db, ref: str) -> dict:
    """Execute one schedule now: deterministic maintenance over authorized roots (incremental scan + diagnosis)."""
    from app.models.connect import ScheduleRun

    s = find_schedule(db, ref)
    if s is None:
        raise ValueError(f"schedule not found: {ref}")
    if s.paused:
        raise ValueError("schedule is paused; resume it first")
    run = ScheduleRun(schedule_id=s.id, status="running", stats={})
    db.add(run)
    db.commit()
    db.refresh(run)
    started = datetime.utcnow()
    try:
        if s.root_ref:
            root = workspace_registry.find_root(db, s.root_ref)
            roots = [root] if root is not None else []
        else:
            from app.models.workspace import WorkspaceRoot

            roots = db.query(WorkspaceRoot).filter(WorkspaceRoot.active.is_(True)).all()
        stats = {"kind": s.kind, "roots": [], "deterministic": True, "external_calls": 0}
        for root in roots:
            entry = {"label": root.label}
            if s.kind in ("workspace.maintenance", "workspace.rescan"):
                scan = workspace_registry.scan_root(db, root)
                entry["scan"] = {k: scan.get(k) for k in ("files", "reused", "new", "updated", "removed", "truncated", "duration_ms")}
                entry["modified_detected"] = int(scan.get("new", 0)) + int(scan.get("updated", 0)) + int(scan.get("removed", 0))
            if s.kind in ("workspace.maintenance", "workspace.diagnose"):
                doc = workspace_registry.workspace_doctor(db, str(root.id)[:8])
                entry["doctor_state"] = doc.get("state")
            stats["roots"].append(entry)
        summary = workspace_registry.workspace_summary(db)
        stats["summary"] = {"roots": summary["observed"]["counts"]["roots"], "artifacts": summary["observed"]["counts"]["artifacts"],
                            "missions_total": summary["observed"]["missions"]["total"], "unavailable": len(summary["unavailable"])}
        run.status = "completed"
        run.stats = stats
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.stats = {"error": f"{type(exc).__name__}: {exc}"}
    run.finished_at = datetime.utcnow()
    s.last_run_at = run.finished_at
    s.next_run_at = run.finished_at + timedelta(minutes=int(s.interval_minutes or 60))
    db.commit()
    db.refresh(run)
    return _run_dict(run)


def history(db, limit: int = 10) -> list[dict]:
    from app.models.connect import ScheduleRun

    return [_run_dict(r) for r in db.query(ScheduleRun).order_by(ScheduleRun.started_at.desc()).limit(limit).all()]
