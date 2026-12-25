import json, shutil, sqlite3, uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(r"C:\Users\juane\.openclaw\workspace\mission-control")
DB = ROOT / "backend" / "missioncontrol.db"
BACKUP = ROOT / "backend" / "missioncontrol.db.bak-cp002-20261225"
PROJECT_ID = "797e172d64c440baa4443e5d3c0498db"
ADMIN_ID = "1ea0507d995a4d6fa655040fe09b8214"
CODE = "CP-002"
SLUG = "cp-002"
REF = "CAP-2027-001"

mission_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f"conciencia:mission:{SLUG}")
ctx_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f"conciencia:context-pack:{CODE}")
now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S.%f")

shutil.copy2(DB, BACKUP)
print("backup ->", BACKUP, BACKUP.stat().st_size)

con = sqlite3.connect(DB)
cur = con.cursor()
before = cur.execute("select count(*) from missions").fetchone()[0]

existing = cur.execute(
    "select id, name from missions where name like ? or description like ?",
    (f"%{REF}%", f"%{REF}%"),
).fetchall()
print("existing ref rows:", existing)
if existing:
    raise SystemExit("reference already present; aborting insert")

name = f"{CODE} — Conciencia AI Control Plane: Operational Consolidation & Product Evolution"
description = (
    f"Provisional registration (2026-12-25) of mission {CODE} (logical reference {REF}) per operator prompt "
    "master-prompt-conciencia-ai-control-plane.md. Execution mode SUPERVISED; initial phase READ_ONLY_AUDIT; "
    "budget policy NO_ADDITIONAL_SPEND_WITHOUT_APPROVAL. Implementation stops at the approval gate."
)
objective = (
    "Operational Consolidation & Product Evolution V1.0 for Conciencia AI Control Plane: read-only audit of the "
    "Control Plane (repos, DBs, deployments, missions, costs, approvals, OpenClaw integration), capability mapping, "
    "and evidence-backed planning across economics, execution integration, internal pilots, UX, positioning and "
    "startup metrics. Deliver 8 planning documents and a prioritized roadmap; no production mutation without approval."
)
budget = {
    "status": "not_requested",
    "external_incremental_authorized_usd": 0,
    "actual_spent_usd": 0,
    "currency": "USD",
    "budget_policy": "NO_ADDITIONAL_SPEND_WITHOUT_APPROVAL",
}
approval_policy = {
    "require_approval": True,
    "approvers": ["Juan Andres Escobar"],
    "deployment": "requires_approval",
    "production_mutation": "requires_approval",
    "external_spend": "requires_approval",
    "status": "not_requested",
    "items": [],
}
outcome = {
    "code": REF,
    "priority": "HIGH",
    "owner": "Juan Andres Escobar",
    "executor": "openclaw",
    "execution_mode": "SUPERVISED",
    "initial_phase": "READ_ONLY_AUDIT",
    "authorization": "read_only_discovery_planning_only",
    "results": [],
    "commits": [],
    "next_actions": ["deliver 8 planning documents", "approval gate"],
}
pack_content = {
    "code": f"{CODE}.00",
    "mission": name,
    "reference": REF,
    "objective": objective,
    "scope": [
        "Phase 0 read-only operational audit",
        "Phase 1 existing capability map",
        "Phases 2-7 planning (integration, economics, pilots, UX, positioning, metrics)",
    ],
    "owners": {"owner": "Juan Andres Escobar", "executor": "openclaw"},
    "links": {
        "prompt": "mission-control/master-prompt-conciencia-ai-control-plane.md",
        "workspace_contract": "conciencia-workspace:.conciencia/missions/mission.cp-002.yaml",
    },
    "sub_missions": [],
    "progress": "phase_0_in_progress",
}

cur.execute(
    "insert into context_packs (id, title, project_id, source, target, content, created_at) values (?,?,?,?,?,?,?)",
    (ctx_uuid.hex, f"{CODE} — Mission context", None, "openclaw", "json", json.dumps(pack_content, ensure_ascii=False), now),
)
cur.execute(
    """insert into missions
    (id, name, description, objective, type, status, project_id, requester_id, context_pack_id,
     workflow_id, agent_ids, runtime, budget, approval_policy, success_criteria, evidence_ids, outcome,
     created_at, started_at, completed_at, team_id, harness_id)
    values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
    (
        mission_uuid.hex, name, description, objective, "technical-audit", "planned",
        PROJECT_ID, ADMIN_ID, ctx_uuid.hex, None, "[]", "openclaw",
        json.dumps(budget), json.dumps(approval_policy), "[]", "[]", json.dumps(outcome),
        now, None, None, None, None,
    ),
)
con.commit()
after = cur.execute("select count(*) from missions").fetchone()[0]
row = cur.execute("select id, name, status, context_pack_id from missions where id=?", (mission_uuid.hex,)).fetchone()
pack = cur.execute("select id, title from context_packs where id=?", (ctx_uuid.hex,)).fetchone()
con.close()
print("missions before/after:", before, after, "delta", after - before)
print("mission_uuid:", mission_uuid)
print("context_pack_id:", ctx_uuid.hex)
print("row:", row)
print("pack:", pack)
assert after == before + 1 and row and pack
print("OK")
