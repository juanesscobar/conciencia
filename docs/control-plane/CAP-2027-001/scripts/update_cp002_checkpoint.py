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
assert row, "CP-002 row missing"
outcome = json.loads(row["outcome"] or "{}")
outcome.update({
    "code": "CAP-2027-001",
    "priority": "HIGH",
    "owner": "Juan Andres Escobar",
    "executor": "openclaw",
    "execution_mode": "SUPERVISED",
    "initial_phase": "READ_ONLY_AUDIT",
    "authorization": "read_only_discovery_planning_only",
    "phase": "phase_0_1_completed_awaiting_implementation_approval",
    "phase_updated_at": now,
    "results": [
        "root cause identified: prod Postgres 0 missions / 8 cost rows USD 0.0123 vs local SQLite 27 missions / 143 rows USD 0.9942 (environment divergence, not corruption)",
        "capability map produced (VERIFIED/PARTIAL/MISSING/UNVERIFIED)",
        "8 planning deliverables produced in docs/control-plane/CAP-2027-001/",
        "roadmap prioritized; stop at implementation approval gate",
    ],
    "deliverables": [
        "CONCIENCIA_CONTROL_PLANE_BASELINE_AUDIT.md",
        "DATA_INTEGRITY_AND_RECOVERY_PLAN.md",
        "ECONOMICS_INTEGRATION_BLUEPRINT.md",
        "OPENCLAW_MISSION_INTEGRATION_PLAN.md",
        "INTERNAL_PILOT_MISSION_SPECS.md",
        "CONTROL_PLANE_UX_PROPOSAL.md",
        "PRODUCT_POSITIONING_UPDATE.md",
        "PRIORITIZED_IMPLEMENTATION_ROADMAP.md",
    ],
    "commits": [],
    "next_actions": [
        "operator approval for P0 items (prod backup, staging, alembic baseline, cost attribution)",
        "then implement P0 -> P1 -> P2 -> P3 per roadmap",
    ],
})
budget = json.loads(row["budget"] or "{}")
budget.update({
    "status": "authorized",
    "external_incremental_authorized_usd": 0,
    "actual_spent_usd": 0,
    "currency": "USD",
    "cost_limit": 0,
    "budget_policy": "NO_ADDITIONAL_SPEND_WITHOUT_APPROVAL",
    "note": "Read-only audit and planning only. No paid service or production mutation.",
})
approval = json.loads(row["approval_policy"] or "{}")
approval.update({
    "require_approval": True,
    "approvers": ["Juan Andres Escobar"],
    "deployment": "requires_approval",
    "production_mutation": "requires_approval",
    "external_spend": "requires_approval",
    "status": "not_requested",
    "items": [],
})
ev = [
    str(DELIV / n) for n in outcome["deliverables"]
] + [
    r"C:\Users\juane\conciencia-workspace\.conciencia\evidence\cp-002-registration-2026-12-25.md",
    r"C:\Users\juane\conciencia-workspace\.conciencia\evidence\cp-002-baseline-audit-2026-12-25.md",
    r"C:\Users\juane\conciencia-workspace\.conciencia\missions\mission.cp-002.yaml",
    r"C:\Users\juane\conciencia-workspace\.conciencia\decisions\ADR-0014-cp-002-control-plane-audit.md",
]
con.execute(
    "update missions set status=?, started_at=?, outcome=?, budget=?, approval_policy=?, evidence_ids=? where id=?",
    ("waiting_approval", now, json.dumps(outcome, ensure_ascii=False), json.dumps(budget),
     json.dumps(approval), json.dumps(ev), MID),
)
# context pack
cp = con.execute("select content from context_packs where id=?", (CPK,)).fetchone()
content = json.loads(cp["content"])
content.update({
    "progress": "phase_0_1_completed_awaiting_implementation_approval",
    "results": outcome["results"],
    "deliverables": outcome["deliverables"],
    "next_actions": outcome["next_actions"],
    "sub_missions": [],
})
con.execute("update context_packs set content=? where id=?", (json.dumps(content, ensure_ascii=False), CPK))
con.commit()
check = con.execute("select id,status,started_at,outcome from missions where id=?", (MID,)).fetchone()
print("updated:", check["id"], check["status"], check["started_at"])
print("evidence_ids:", len(json.loads(con.execute("select evidence_ids from missions where id=?", (MID,)).fetchone()[0])))
con.close()
print("OK")
