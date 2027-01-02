"""CP-002 P0: economics foundation — cost attribution and provenance columns.

Revision ID: cp002econ01
Revises: cp002baseline

Additive only: nullable columns on cost_records. No existing row is attributed,
estimated or reconciled retroactively; every new column stays NULL until evidence
exists. Duplicate detection uses dedupe_hash (non-unique index so duplicates can
be flagged rather than silently dropped).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "cp002econ01"
down_revision: Union[str, Sequence[str], None] = "cp002baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cost_records", sa.Column("mission_id", sa.Uuid(), nullable=True))
    op.add_column("cost_records", sa.Column("project_id", sa.Uuid(), nullable=True))
    op.add_column("cost_records", sa.Column("source", sa.String(length=60), nullable=True))
    op.add_column("cost_records", sa.Column("environment", sa.String(length=30), nullable=True))
    op.add_column("cost_records", sa.Column("provenance", sa.String(length=30), nullable=True))
    op.add_column("cost_records", sa.Column("billing_period", sa.String(length=20), nullable=True))
    op.add_column("cost_records", sa.Column("cost_kind", sa.String(length=20), nullable=True))
    op.add_column("cost_records", sa.Column("reconciliation_status", sa.String(length=30), nullable=True))
    op.add_column("cost_records", sa.Column("dedupe_hash", sa.String(length=64), nullable=True))
    op.add_column("cost_records", sa.Column("import_batch", sa.String(length=60), nullable=True))

    op.create_foreign_key(
        "fk_cost_records_mission_id", "cost_records", "missions", ["mission_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_cost_records_project_id", "cost_records", "projects", ["project_id"], ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_cost_records_mission_id", "cost_records", ["mission_id"], unique=False)
    op.create_index("ix_cost_records_project_id", "cost_records", ["project_id"], unique=False)
    op.create_index("ix_cost_records_billing_period", "cost_records", ["billing_period"], unique=False)
    op.create_index("ix_cost_records_dedupe_hash", "cost_records", ["dedupe_hash"], unique=False)
    op.create_index("ix_cost_records_import_batch", "cost_records", ["import_batch"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_cost_records_import_batch", table_name="cost_records")
    op.drop_index("ix_cost_records_dedupe_hash", table_name="cost_records")
    op.drop_index("ix_cost_records_billing_period", table_name="cost_records")
    op.drop_index("ix_cost_records_project_id", table_name="cost_records")
    op.drop_index("ix_cost_records_mission_id", table_name="cost_records")
    op.drop_constraint("fk_cost_records_project_id", "cost_records", type_="foreignkey")
    op.drop_constraint("fk_cost_records_mission_id", "cost_records", type_="foreignkey")
    op.drop_column("cost_records", "import_batch")
    op.drop_column("cost_records", "dedupe_hash")
    op.drop_column("cost_records", "reconciliation_status")
    op.drop_column("cost_records", "cost_kind")
    op.drop_column("cost_records", "billing_period")
    op.drop_column("cost_records", "provenance")
    op.drop_column("cost_records", "environment")
    op.drop_column("cost_records", "source")
    op.drop_column("cost_records", "project_id")
    op.drop_column("cost_records", "mission_id")
