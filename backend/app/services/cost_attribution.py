"""CP-002 P0 — cost attribution & duplicate detection helpers (economics foundation).

Additive helper for the new nullable columns of ``cost_records``:
- attribution: ``mission_id`` / ``project_id`` — only set with evidence, never invented.
- provenance: ``source`` / ``environment`` / ``provenance`` / ``billing_period`` / ``cost_kind``.
- duplicate detection: deterministic ``dedupe_hash`` over the natural tuple
  (timestamp, provider, model, prompt_tokens, completion_tokens, cost_usd).

``backfill_dedupe_hash`` derives the hash from existing data only; it does not
invent attribution, estimates or reconciliation status.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.models.cost_record import CostRecord


def _ts_key(ts: Optional[datetime]) -> str:
    if ts is None:
        return ""
    if ts.tzinfo is not None:
        ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
    return ts.isoformat(timespec="microseconds")


def compute_dedupe_hash(
    *,
    timestamp: Optional[datetime],
    provider: Optional[str],
    model: Optional[str],
    prompt_tokens: Optional[int],
    completion_tokens: Optional[int],
    cost_usd: Optional[float],
) -> str:
    """Deterministic sha256 over the natural identifying tuple of a cost record."""
    parts = [
        _ts_key(timestamp),
        (provider or "").strip().lower(),
        (model or "").strip().lower(),
        str(int(prompt_tokens or 0)),
        str(int(completion_tokens or 0)),
        f"{float(cost_usd or 0.0):.8f}",
    ]
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def dedupe_hash_for(record: CostRecord) -> str:
    return compute_dedupe_hash(
        timestamp=record.timestamp,
        provider=record.provider,
        model=record.model,
        prompt_tokens=record.prompt_tokens,
        completion_tokens=record.completion_tokens,
        cost_usd=record.cost_usd,
    )


def backfill_dedupe_hash(db: Session, *, batch: Optional[str] = None) -> dict:
    """Fill dedupe_hash for rows that do not have one. Returns counts only."""
    rows = db.query(CostRecord).filter(CostRecord.dedupe_hash.is_(None)).all()
    updated = 0
    for row in rows:
        row.dedupe_hash = dedupe_hash_for(row)
        if batch:
            row.import_batch = row.import_batch or batch
        updated += 1
    db.commit()
    return {"examined": len(rows), "updated": updated}


def duplicate_groups(db: Session) -> list[dict]:
    """Groups of cost records sharing a dedupe_hash (len > 1). Read-only."""
    rows = (
        db.query(CostRecord)
        .filter(CostRecord.dedupe_hash.is_not(None))
        .all()
    )
    groups: dict[str, list[CostRecord]] = {}
    for row in rows:
        groups.setdefault(row.dedupe_hash, []).append(row)
    out = []
    for h, items in groups.items():
        if len(items) > 1:
            out.append({
                "dedupe_hash": h,
                "count": len(items),
                "ids": [r.id for r in items],
                "total_usd": round(sum(float(r.cost_usd or 0.0) for r in items), 6),
            })
    out.sort(key=lambda g: (-g["count"], g["dedupe_hash"]))
    return out


def unallocated_summary(db: Session) -> dict:
    """Honest economics coverage: how many cost rows have no mission/project attribution."""
    rows = db.query(CostRecord).all()
    unallocated = [r for r in rows if r.mission_id is None and r.project_id is None]
    kitted = [r for r in rows if r.cost_kind is not None]
    return {
        "total_records": len(rows),
        "total_usd": round(sum(float(r.cost_usd or 0.0) for r in rows), 6),
        "unallocated_records": len(unallocated),
        "unallocated_usd": round(sum(float(r.cost_usd or 0.0) for r in unallocated), 6),
        "records_with_cost_kind": len(kitted),
        "attribution_coverage": round(len(rows) - len(unallocated), 0) / len(rows) if rows else 0.0,
    }
