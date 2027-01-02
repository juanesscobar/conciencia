"""Seed/upsert de los agentes built-in (dev, ops, qa, pm, rd, comms, fin, admin, ...).

Idempotente: actualiza por role. Uso: python scripts/seed_agents.py
La definicion canonica vive en app/services/builtin_agents.py (reutilizada por
`conciencia setup --local`).
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import SessionLocal, Base, engine
from app.db_sync import sync_schema
from app.services.builtin_agents import seed_builtin_agents


def main() -> int:
    Base.metadata.create_all(bind=engine)
    sync_schema(engine, Base)
    db = SessionLocal()
    try:
        result = seed_builtin_agents(db)
    finally:
        db.close()
    for role in result["updated"]:
        print("update:", role)
    for role in result["created"]:
        print("create:", role)
    print(f"OK: {result['total']} agentes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
