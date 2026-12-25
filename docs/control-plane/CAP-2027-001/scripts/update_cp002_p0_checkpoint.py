import json, sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r"C:\Users\juane\.openclaw\workspace\mission-control")
DB = ROOT / "backend" / "missioncontrol.db"
MID = "796933af7e2258d593d367ae5be8e354"
CPK = "06e5f2f214af5572aa0e0d999e540c21"
DELIV = ROOT / "docs" / "control-plane" / "CAP-2027-001"
now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")

con = sqlite3.connect(DB)
con.row_factory = sqlite3.Row
row = con.execute("select * from missions where id=?", (MID,)).fetchone()
assert row, "CP-002 row missing"
outcome = json.loads(row["outcome"] or "{}")
outcome.update({
    "phase": "p0_staging_validated_awaiting_production_approval",
    "phase_updated_at": now,
    "p0_status": "staging_validated",
    "p0_scope": "local + isolated staging only; production untouched",
    "p0_results": [
        "isolated staging restored from read-only prod dump (sha256 45f06f5b..., 486612 bytes); restore verified identical to prod",
        "alembic: prod had no alembic_version and two heads; added cp002merge01 + cp002baseline + cp002econ01; staging stamp->upgrade->downgrade->upgrade verified; from-base replay broken at 99662dfb6315 documented",
        "economics foundation: additive nullable attribution/provenance columns on cost_records + cost_attribution service + 4 tests",
        "idempotent import: 25 historical missions, 10 mission_runs, 17 workflow_runs, 143 cost rows imported; 3 test missions excluded; 94 demo cost rows excluded; 0 duplicates; 10 unresolved FKs reported",
        "before->after staging: missions 0->25, runs 0->10, workflow_runs 0->17, cost_records 8->151, total 0.012293->1.006531, unallocated 8->151",
        "API regression 6/6, CLI mission list 25, tests 16 passed",
    ],
    "p0_telemetry": {
        "duration_note": "single working session on 2026-12-25",
        "tasks_completed": ["backup+staging", "schema compare", "alembic baseline", "economics migration",
                            "idempotent import", "dedupe backfill", "api/cli regression", "reconciliation report"],
        "tests_passed": 16,
        "api_checks_passed": 6,
        "approval_events": ["P0 approved for local+isolated staging only, 2026-12-25"],
        "model": "deepseek/deepseek-v4-flash",
        "token_usage": "not_available_from_runtime",
        "cost_amount_mode": "cost_reported_by_runtime",
        "actual_spent_usd": 0,
        "external_incremental_usd": 0,
    },
    "p0_decisions": ["ADR-0015-cp-002-p0-staging-baseline"],
    "p0_artifacts": [
        "docs/control-plane/CAP-2027-001/P0_STAGING_VALIDATION_REPORT.md",
        "docs/control-plane/CAP-2027-001/P0_EVIDENCE/schema-diff-prod.json",
        "docs/control-plane/CAP-2027-001/P0_EVIDENCE/import-apply-1.json",
        "docs/control-plane/CAP-2027-001/P0_EVIDENCE/import-apply-2.json",
        "docs/control-plane/CAP-2027-001/P0_EVIDENCE/dedupe-check.json",
        "docs/control-plane/CAP-2027-001/P0_EVIDENCE/api-regression.json",
        "scripts/cp002_schema_compare.py",
        "scripts/cp002_staging_import.py",
        "scripts/cp002_api_regression.py",
        "backend/alembic/versions/cp002_merge_heads.py",
        "backend/alembic/versions/cp002_baseline.py",
        "backend/alembic/versions/cp002_economics_cost_attribution.py",
        "backend/app/services/cost_attribution.py",
        "backend/tests/test_cp002_economics.py",
    ],
    "p0_unresolved": [
        "from-<base> migration replay broken at 99662dfb6315 (duplicate agentstatus enum)",
        "pre-existing schema drift: 5 leads indexes missing, task_dependencies extra constraint, agents.provider/runtime nullable",
        "9 missions project FK and 9 requester FK unresolved (stored NULL, original ids in outcome._import)",
        "cost attribution coverage 0% (151/151 unallocated) by design",
    ],
    "p0_production_rollout": [
        "fresh verified prod backup + restore drill",
        "freeze window; repeat read-only schema comparison on prod",
        "alembic stamp cp002baseline then upgrade head",
        "verify columns and unchanged counts/sums",
        "optional: import dry-run and owner-approved --apply",
        "API/CLI smoke + dashboard coverage; unfreeze",
    ],
    "p0_rollback": "alembic downgrade cp002baseline (verified on staging) or restore pre-migration pg_dump; imports removable by import_batch='cp002-p0-20261225' after backup",
    "next_actions": [
        "explicit operator approval for production rollout sequence",
        "resolve unresolved FK mapping decision",
        "fix from-base migration replay (separate approval)",
    ],
})
con.execute("update missions set status=?, outcome=? where id=?", ("waiting_approval", json.dumps(outcome, ensure_ascii=False), MID))

# context pack
cp = con.execute("select content from context_packs where id=?", (CPK,)).fetchone()
content = json.loads(cp["content"])
content.update({
    "progress": "p0_staging_validated_awaiting_production_approval",
    "p0_results": outcome["p0_results"],
    "p0_artifacts": outcome["p0_artifacts"],
    "p0_unresolved": outcome["p0_unresolved"],
    "next_actions": outcome["next_actions"],
})
con.execute("update context_packs set content=? where id=?", (json.dumps(content, ensure_ascii=False), CPK))

# evidence ids: add P0 evidence files
ev = json.loads(row["evidence_ids"] or "[]")
for name in ["P0_STAGING_VALIDATION_REPORT.md"]:
    p = str(DELIV / name)
    if p not in ev:
        ev.append(p)
for f in (DELIV / "P0_EVIDENCE").glob("*.json"):
    if str(f) not in ev:
        ev.append(str(f))
for p in [r"C:\Users\juane\conciencia-workspace\.conciencia\evidence\cp-002-p0-staging-2026-12-25.md",
          r"C:\Users\juane\conciencia-workspace\.conciencia\decisions\ADR-0015-cp-002-p0-staging-baseline.md"]:
    if p not in ev:
        ev.append(p)
con.execute("update missions set evidence_ids=? where id=?", (json.dumps(ev), MID))
con.commit()
print("updated", MID, "evidence", len(ev), "status", con.execute("select status from missions where id=?", (MID,)).fetchone()[0])
con.close()
print("OK")
