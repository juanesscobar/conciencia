import json, sqlite3
from datetime import datetime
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
outcome = json.loads(row["outcome"] or "{}")
outcome.update({
    "phase": "p0a_production_schema_rollout_complete_p0b_preview_awaiting_approval",
    "phase_updated_at": now,
    "p0a_status": "completed_validated",
    "p0a_results": [
        "preflight pinned 8b235c8; deployed app 1f4ebf8/image 29913824 compatible (additive nullable columns only)",
        "prod schema drift matched staging baseline (445 columns/82 indexes/71 constraints); fresh restore counts identical",
        "fresh backup mc-pre-p0a-20261225-2128.dump sha256 163e20bcb18e750f69836b4dfa0b7b33208dab90fa8149759369b941dfc089fc (486612 bytes), restore verified in separate DB",
        "maintenance window 2026-12-25T21:28:48Z-21:30:57Z (129s), backend stopped to freeze writes",
        "stamp cp002baseline then upgrade cp002baseline:cp002econ01; alembic_version=cp002econ01; cost_records columns 9->19 (+10), +5 indexes, +2 FKs",
        "before==after counts (missions 0, cost_records 8, leads 2422, tracking 443, tasks 20, agent_executions 9, commercial 11, projects 6, users 2, agents 11) and sum(cost_usd)=0.012293",
        "new columns all NULL; FK orphan checks 0; FKs validated 2",
        "API regression 9/9 OK in prod container; CLI mission list [] / status 0 missions 11 agents 2422 leads; dashboard 200 + asset 200, unauth API 403; no backend errors",
        "P0-B historical import preview prepared read-only and NOT applied",
    ],
    "p0a_telemetry": {
        "maintenance_window_utc": {"start": "2026-12-25T21:28:48Z", "end": "2026-12-25T21:30:57Z", "seconds": 129},
        "pinned_commit": "8b235c8ad376d4b4f2f20dafc0583c4b9f71c7c6",
        "deployed_app": "1f4ebf8 / sha256:29913824...",
        "backup_sha256": "163e20bcb18e750f69836b4dfa0b7b33208dab90fa8149759369b941dfc089fc",
        "api_checks_passed": 9, "api_checks_total": 9,
        "external_incremental_usd": 0, "actual_spent_usd": 0,
        "token_usage": "not_available_from_runtime", "model": "deepseek/deepseek-v4-flash",
    },
    "p0b_preview": {
        "status": "not_applied_awaiting_approval",
        "classification": {"historical": 25, "test_or_synthetic_excluded": 3},
        "mappings_needing_approval": [
            "project 797e172d... 'Conciencia' -> 03dcf126... 'Conciencia Software' (9 missions)",
            "requester 1ea0507d... admin/ceo -> e0b56850... admin/admin or 6a05feba... irontoto (9 missions)",
        ],
        "excluded": {"missions": 3, "mission_runs": 2, "demo_cost_rows": 94},
        "cost_provenance": "143 rows imported provenance, env local, kind actual, unreconciled, batch cp002-p0-20261225",
        "unallocated": {"rows": 143, "usd": 0.994238, "coverage": 0.0},
        "expected_after": {"missions": 25, "mission_runs": 10, "workflow_runs": 17, "cost_records": 151, "cost_total_usd": 1.006531},
    },
    "p0a_artifacts": [
        "docs/control-plane/CAP-2027-001/P0A_PRODUCTION_ROLLOUT_REPORT.md",
        "docs/control-plane/CAP-2027-001/P0A_EVIDENCE/before-after.json",
        "docs/control-plane/CAP-2027-001/P0A_EVIDENCE/verify-output.json",
        "docs/control-plane/CAP-2027-001/P0B_IMPORT_PREVIEW.md",
        "docs/control-plane/CAP-2027-001/P0B_EVIDENCE/import-preview.json",
    ],
    "p0a_decisions": ["ADR-0016-cp-002-p0a-production-schema-rollout"],
    "next_actions": [
        "owner decision on P0-B project/requester mappings and import window",
        "if approved, run P0-B idempotent import to prod with dry-run preview then apply",
        "separate approval for from-base migration replay fix if wanted",
    ],
})
con.execute("update missions set status=?, outcome=? where id=?", ("waiting_approval", json.dumps(outcome, ensure_ascii=False), MID))

cp = con.execute("select content from context_packs where id=?", (CPK,)).fetchone()
content = json.loads(cp["content"])
content.update({
    "progress": "p0a_production_schema_rollout_complete_p0b_preview_awaiting_approval",
    "p0a_results": outcome["p0a_results"],
    "p0a_artifacts": outcome["p0a_artifacts"],
    "p0b_preview": outcome["p0b_preview"],
    "next_actions": outcome["next_actions"],
})
con.execute("update context_packs set content=? where id=?", (json.dumps(content, ensure_ascii=False), CPK))

ev = json.loads(row["evidence_ids"] or "[]")
for p in outcome["p0a_artifacts"]:
    full = str(DELIV / p.split("docs/control-plane/CAP-2027-001/")[-1])
    if full not in ev:
        ev.append(full)
for p in [r"C:\Users\juane\conciencia-workspace\.conciencia\evidence\cp-002-p0a-production-2026-12-25.md",
          r"C:\Users\juane\conciencia-workspace\.conciencia\decisions\ADR-0016-cp-002-p0a-production-schema-rollout.md"]:
    if p not in ev:
        ev.append(p)
con.execute("update missions set evidence_ids=? where id=?", (json.dumps(ev), MID))
con.commit()
print("updated", MID, "status", con.execute("select status from missions where id=?", (MID,)).fetchone()[0], "evidence", len(ev))
con.close()
