"""Local deterministic scheduler foundation (v0.7.0b1): no LLM, no network, fixed job kinds."""

from __future__ import annotations

from datetime import datetime, timedelta

from app.services import workspace_registry

KINDS = ("workspace.maintenance", "workspace.rescan", "workspace.diagnose", "workspace.audit")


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


def run_schedule(db, ref: str, *, now: datetime | None = None, period_key: str | None = None) -> dict:
    """Execute one schedule now: deterministic maintenance over authorized roots (incremental scan + diagnosis)."""
    from app.models.connect import ScheduleRun

    s = find_schedule(db, ref)
    if s is None:
        raise ValueError(f"schedule not found: {ref}")
    if s.paused:
        raise ValueError("schedule is paused; resume it first")
    _ensure_period_index(db)
    run = ScheduleRun(schedule_id=s.id, status="running", period_key=period_key, stats={})
    db.add(run)
    try:
        db.commit()
    except Exception as exc:  # noqa: BLE001 - unique period_key (transactional idempotency)
        db.rollback()
        if "period_key" in str(exc) or "UNIQUE" in str(exc).upper():
            raise ValueError("already_ran_period")
        raise
    db.refresh(run)
    started = now or datetime.utcnow()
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
        if s.kind == "workspace.audit":
            audit = _workspace_audit(db)
            stats["audit"] = audit
            stats["cost_llm_usd"] = 0.0
            stats["simulated"] = False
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


def _ensure_period_index(db) -> None:
    try:
        from sqlalchemy import text

        db.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ux_schedule_runs_period_key "
                        "ON schedule_runs(period_key) WHERE period_key IS NOT NULL"))
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


def _workspace_audit(db) -> dict:
    """Deterministic Workspace Audit: real inventory + diagnosis + recommendations + persistent deliverable (LLM cost 0)."""
    import hashlib as _hashlib
    import json as _json
    import os
    from datetime import datetime as _dt
    from pathlib import Path as _Path

    from app.models.deliverable import Deliverable, DeliverableStatus, DeliverableType
    from app.services import workspace_intelligence, workspace_registry

    inv = workspace_registry.project_inventory(db)
    ins = workspace_intelligence.workspace_insights(db)
    roots = workspace_registry.list_roots(db)
    diagnostics = [{"root": r["label"],
                    "state": workspace_registry.workspace_doctor(db, r["short_id"]).get("state")} for r in roots]
    report = {
        "kind": "workspace.audit",
        "generated_at": _dt.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inventory": {"totals": inv.get("totals"), "by_category": inv.get("by_category"),
                      "by_language": inv.get("by_language")},
        "diagnostics": diagnostics,
        "related_groups": ins["observed"]["related_groups"],
        "duplicates_total": ins["observed"].get("duplicates_total", 0),
        "recommendations": ins["recommendations"],
        "evidence": {"roots": len(roots), "artifacts": inv.get("totals", {}).get("files", 0)},
        "llm_cost_usd": 0.0, "simulated": False, "deterministic": True,
    }
    blob = _json.dumps(report, sort_keys=True, default=str)
    digest = _hashlib.sha256(blob.encode("utf-8")).hexdigest()
    out_dir = _Path(os.getenv("CONCIENCIA_HOME") or (_Path.home() / ".conciencia")) / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / ("workspace-audit-" + _dt.utcnow().strftime("%Y%m%d-%H%M%S") + ".json")
    out_file.write_text(blob, encoding="utf-8")
    d = Deliverable(title="Workspace Audit " + _dt.utcnow().strftime("%Y-%m-%d %H:%M"),
                    description="Deterministic workspace audit (inventory+diagnostics+recommendations). digest sha256:" + digest,
                    type=DeliverableType.REPORT, status=DeliverableStatus.FINAL,
                    url=str(out_file), external_id=digest[:16], author_type="system")
    db.add(d)
    db.commit()
    db.refresh(d)
    return {"digest": "sha256:" + digest, "deliverable_id": str(d.id), "report_path": str(out_file),
            "inventory_totals": inv.get("totals"), "diagnostics": diagnostics,
            "recommendations": len(ins["recommendations"])}


def history(db, limit: int = 10) -> list[dict]:
    from app.models.connect import ScheduleRun

    return [_run_dict(r) for r in db.query(ScheduleRun).order_by(ScheduleRun.started_at.desc()).limit(limit).all()]


def run_due(db, *, now: datetime | None = None) -> dict:
    """Run due schedules once (idempotent per period; no duplicates/concurrency; recovers interrupted runs)."""
    from app.models.connect import Schedule, ScheduleRun

    now = now or datetime.utcnow()
    _ensure_period_index(db)
    interrupted = 0
    for r in db.query(ScheduleRun).filter(ScheduleRun.status == "running").all():
        if r.started_at and (now - r.started_at) > timedelta(minutes=30):
            r.status = "interrupted"
            r.finished_at = now
            interrupted += 1
    db.commit()
    results = {"ran": [], "skipped": [], "interrupted_recovered": interrupted, "missed_policy": "missed periods are not replayed; one run covers the current period"}
    for s in db.query(Schedule).filter(Schedule.enabled.is_(True)).order_by(Schedule.created_at.asc()).all():
        ref = str(s.id)[:8]
        if s.paused:
            results["skipped"].append({"ref": ref, "reason": "paused"})
            continue
        if s.next_run_at and s.next_run_at > now:
            results["skipped"].append({"ref": ref, "reason": "not_due"})
            continue
        interval_s = max(5, int(s.interval_minutes or 60)) * 60
        period_key = f"{s.id}:{int(now.timestamp() // interval_s)}"
        if db.query(ScheduleRun).filter(ScheduleRun.period_key == period_key).first() is not None:
            results["skipped"].append({"ref": ref, "reason": "already_ran_period"})
            continue
        if db.query(ScheduleRun).filter(ScheduleRun.schedule_id == s.id, ScheduleRun.status == "running").first() is not None:
            results["skipped"].append({"ref": ref, "reason": "concurrent_run"})
            continue
        missed = 1 if (s.next_run_at and (now - s.next_run_at) > timedelta(seconds=2 * interval_s)) else 0
        try:
            run = run_schedule(db, ref, now=now, period_key=period_key)
        except ValueError as exc:
            if "already_ran_period" in str(exc):
                results["skipped"].append({"ref": ref, "reason": "already_ran_period"})
                continue
            raise
        results["ran"].append({"ref": ref, "status": run["status"], "missed_periods_skipped": missed})
    return results
