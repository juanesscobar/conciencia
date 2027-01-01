"""CIA — read-only commercial intelligence service (v10.1 MVP).

No writes, no CRM duplication. LeadHunter is the source for prospects; the Meta
snapshot is a read-only adapter over the v10 evidence file.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.modules.leadhunter.models import Lead

DEFAULT_META_SNAPSHOT = Path(
    r"C:\Users\juane\conciencia-ads\reports\strategic-operations\v10\meta_state_2026-12-11.json"
)


def _contact_filter():
    return or_(
        func.coalesce(Lead.email, "") != "",
        func.coalesce(Lead.phone, "") != "",
        func.coalesce(Lead.website, "") != "",
    )


def leadhunter_overview(db: Session) -> dict:
    total = db.query(func.count(Lead.id)).scalar() or 0
    with_contact = db.query(func.count(Lead.id)).filter(_contact_filter()).scalar() or 0
    unique_companies = db.query(func.count(func.distinct(func.lower(Lead.company)))).scalar() or 0

    statuses = Counter()
    for status, count in (
        db.query(Lead.status, func.count(Lead.id)).group_by(Lead.status).all()
    ):
        key = status.value if hasattr(status, "value") else str(status)
        statuses[key] = count

    industries = Counter()
    for industry, count in (
        db.query(Lead.industry, func.count(Lead.id))
        .filter(Lead.industry.isnot(None))
        .group_by(Lead.industry)
        .order_by(func.count(Lead.id).desc())
        .limit(10)
        .all()
    ):
        industries[industry] = count

    regions = Counter()
    for region, count in (
        db.query(Lead.region, func.count(Lead.id))
        .filter(Lead.region.isnot(None))
        .group_by(Lead.region)
        .order_by(func.count(Lead.id).desc())
        .limit(10)
        .all()
    ):
        regions[region] = count

    return {
        "source": "leadhunter",
        "source_table": "leads",
        "total": total,
        "with_contact": with_contact,
        "without_contact": max(total - with_contact, 0),
        "unique_companies": unique_companies,
        "contact_coverage_pct": round((with_contact / total * 100), 1) if total else 0.0,
        "by_status": dict(statuses),
        "top_industries": dict(industries),
        "top_regions": dict(regions),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def list_prospects(db: Session, *, limit: int = 50, offset: int = 0, status: Optional[str] = None) -> dict:
    query = db.query(Lead)
    if status:
        query = query.filter(Lead.status == status)
    total = query.count()
    rows = (
        query.order_by(Lead.score.desc(), Lead.company.asc())
        .offset(max(offset, 0))
        .limit(min(max(limit, 1), 200))
        .all()
    )
    return {
        "source": "leadhunter",
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [lead.to_dict() for lead in rows],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def _load_snapshot() -> tuple[Optional[dict], Optional[str]]:
    path = Path(os.getenv("CIA_META_SNAPSHOT", str(DEFAULT_META_SNAPSHOT)))
    if not path.exists():
        return None, f"Snapshot no encontrado: {path}"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, f"Snapshot inválido: {exc}"
    return payload, None


def _unwrap(value):
    # v10 snapshots store [status_code, body]. Accept plain bodies too.
    if isinstance(value, list) and len(value) == 2 and isinstance(value[0], int):
        return value[1]
    return value


def campaigns_overview() -> dict:
    payload, error = _load_snapshot()
    if error:
        return {
            "source": "meta_snapshot",
            "available": False,
            "error": error,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    account = _unwrap((payload or {}).get("account")) or {}
    campaigns = _unwrap((payload or {}).get("campaigns")) or {}
    rows = campaigns.get("data", []) if isinstance(campaigns, dict) else []
    items = []
    for row in rows:
        items.append({
            "id": row.get("id"),
            "name": row.get("name"),
            "status": row.get("status"),
            "effective_status": row.get("effective_status"),
            "objective": row.get("objective"),
            "daily_budget": row.get("daily_budget"),
            "lifetime_budget": row.get("lifetime_budget"),
            "budget_remaining": row.get("budget_remaining"),
            "bid_strategy": row.get("bid_strategy"),
        })

    return {
        "source": "meta_snapshot",
        "available": True,
        "account": {
            "id": account.get("id"),
            "name": account.get("name"),
            "account_status": account.get("account_status"),
            "balance": account.get("balance"),
            "amount_spent": account.get("amount_spent"),
            "currency": account.get("currency"),
            "spend_cap": account.get("spend_cap"),
        },
        "campaigns": items,
        "campaign_count": len(items),
        "paused_count": sum(1 for c in items if c.get("status") == "PAUSED"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def overview(db: Session) -> dict:
    leads = leadhunter_overview(db)
    campaigns = campaigns_overview()
    return {
        "domain": "CIA",
        "read_only": True,
        "leadhunter": leads,
        "meta": campaigns,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
