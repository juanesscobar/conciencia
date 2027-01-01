"""CP-002 P0 — economics foundation tests (cost attribution + duplicate detection)."""
from datetime import datetime

from app.models.cost_record import CostRecord
from app.services.cost_attribution import (
    backfill_dedupe_hash,
    compute_dedupe_hash,
    duplicate_groups,
    unallocated_summary,
)


def _row(**kw):
    base = dict(
        id=None,
        timestamp=datetime(2026, 8, 22, 21, 49, 27, 104305),
        provider="deepseek",
        model="deepseek-v4-flash",
        prompt_tokens=100,
        completion_tokens=20,
        total_tokens=120,
        cost_usd=0.001327,
    )
    base.update(kw)
    return CostRecord(**base)


def test_dedupe_hash_is_deterministic_and_model_case_insensitive():
    a = compute_dedupe_hash(
        timestamp=datetime(2026, 8, 22, 21, 49, 27, 104305), provider="DeepSeek",
        model="DeepSeek-V4-Flash", prompt_tokens=100, completion_tokens=20, cost_usd=0.001327,
    )
    b = compute_dedupe_hash(
        timestamp=datetime(2026, 8, 22, 21, 49, 27, 104305), provider="deepseek",
        model="deepseek-v4-flash", prompt_tokens=100, completion_tokens=20, cost_usd=0.001327,
    )
    assert a == b and len(a) == 64
    c = compute_dedupe_hash(
        timestamp=datetime(2026, 8, 22, 21, 49, 27, 104305), provider="deepseek",
        model="deepseek-v4-flash", prompt_tokens=101, completion_tokens=20, cost_usd=0.001327,
    )
    assert a != c


def test_new_attribution_fields_are_nullable_and_default_null(db):
    row = _row(id="c0ffee00000000000000000000000001")
    db.add(row)
    db.commit()
    got = db.query(CostRecord).filter(CostRecord.id == row.id).first()
    assert got.mission_id is None and got.project_id is None
    assert got.source is None and got.environment is None and got.provenance is None
    assert got.billing_period is None and got.cost_kind is None
    assert got.reconciliation_status is None and got.dedupe_hash is None and got.import_batch is None


def test_backfill_dedupe_hash_and_duplicate_detection(db):
    db.add(_row(id="c0ffee00000000000000000000000001"))
    db.add(_row(id="c0ffee00000000000000000000000002"))  # identical natural tuple
    db.add(_row(id="c0ffee00000000000000000000000003", cost_usd=0.5))
    db.commit()
    assert backfill_dedupe_hash(db, batch="test-batch")["updated"] == 3
    groups = duplicate_groups(db)
    assert len(groups) == 1 and groups[0]["count"] == 2
    # idempotent: no rows left without hash
    assert backfill_dedupe_hash(db)["updated"] == 0


def test_unallocated_summary_is_honest(db):
    db.add(_row(id="c0ffee00000000000000000000000001"))
    db.commit()
    s = unallocated_summary(db)
    assert s["total_records"] == 1 and s["unallocated_records"] == 1
    assert s["unallocated_usd"] == 0.001327
    assert s["records_with_cost_kind"] == 0
