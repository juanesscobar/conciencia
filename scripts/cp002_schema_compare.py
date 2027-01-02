"""CP-002 P0 — compare a live database schema against the SQLAlchemy models metadata.

Read-only. Usage:
    DATABASE_URL=postgresql://... python scripts/cp002_schema_compare.py [--json out.json]

Outputs a structured diff: missing/extra tables, column differences, index and FK differences.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import create_engine, inspect  # noqa: E402

from app.database import Base  # noqa: E402
import app.models  # noqa: F401,E402  (ensures all models are imported/registered)


def _import_all_models() -> None:
    """Import every module under app/models and app/modules/* that defines tables."""
    import importlib
    import pkgutil
    import app.models as models_pkg
    import app.modules as modules_pkg

    for mod in pkgutil.iter_modules(models_pkg.__path__, models_pkg.__name__ + "."):
        importlib.import_module(mod.name)
    for mod in pkgutil.iter_modules(modules_pkg.__path__, modules_pkg.__name__ + "."):
        if mod.ispkg:
            try:
                importlib.import_module(mod.name + ".models")
            except Exception:
                pass


_import_all_models()


def _norm_type(t) -> str:
    return str(t).lower().replace("character varying", "varchar")


def compare(database_url: str) -> dict:
    engine = create_engine(database_url)
    insp = inspect(engine)
    db_tables = set(insp.get_table_names()) - {"alembic_version"}
    model_tables = set(Base.metadata.tables.keys())
    out = {
        "database_url": database_url.rsplit("/", 1)[0] + "/<db>",  # no credentials leak
        "tables_in_db": len(db_tables),
        "tables_in_models": len(model_tables),
        "missing_tables": sorted(model_tables - db_tables),
        "extra_tables": sorted(db_tables - model_tables),
        "column_diffs": {},
        "index_diffs": {},
        "fk_diffs": {},
        "alembic_version_table": "alembic_version" in insp.get_table_names(),
    }
    for t in sorted(model_tables & db_tables):
        mcols = {c.name: c for c in Base.metadata.tables[t].columns}
        dbcols = {c["name"]: c for c in insp.get_columns(t)}
        miss = sorted(set(mcols) - set(dbcols))
        extra = sorted(set(dbcols) - set(mcols))
        typed = []
        for n in sorted(set(mcols) & set(dbcols)):
            m = mcols[n]
            d = dbcols[n]
            mt = _norm_type(m.type)
            dt = _norm_type(d["type"])
            if mt != dt or bool(m.nullable) != bool(d["nullable"]):
                typed.append({"column": n, "model_type": mt, "db_type": dt,
                              "model_nullable": bool(m.nullable), "db_nullable": bool(d["nullable"])})
        if miss or extra or typed:
            out["column_diffs"][t] = {"missing_columns": miss, "extra_columns": extra, "type_or_nullable": typed}

        midx = {(i.name, tuple(sorted(c.name if hasattr(c, "name") else c for c in i.columns))) for i in Base.metadata.tables[t].indexes}
        didx = {(i["name"], tuple(sorted(i["column_names"]))) for i in insp.get_indexes(t)}
        if midx != didx:
            out["index_diffs"][t] = {
                "missing_in_db": sorted(str(x) for x in (midx - didx)),
                "extra_in_db": sorted(str(x) for x in (didx - midx)),
            }

        mfk = {
            tuple(sorted(fk.parent.name for fk in c.elements)) + (c.referred_table.name + "." + ",".join(el.target_fullname.split(".")[-1] for el in c.elements),)
            for c in Base.metadata.tables[t].foreign_key_constraints
        }
        dfk = {tuple(sorted(fk["constrained_columns"])) + (f"{fk['referred_table']}.{','.join(fk['referred_columns'])}",) for fk in insp.get_foreign_keys(t)}
        if mfk != dfk:
            out["fk_diffs"][t] = {
                "missing_in_db": sorted(str(x) for x in (mfk - dfk)),
                "extra_in_db": sorted(str(x) for x in (dfk - mfk)),
            }
    engine.dispose()
    return out


def main() -> int:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        print("DATABASE_URL required", file=sys.stderr)
        return 2
    out = compare(url)
    text = json.dumps(out, indent=1, ensure_ascii=False)
    print(text)
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
