"""G1 governance hardening: mission_runs.idempotency_key (additive, nullable, unique).

Revision ID: cp002g1a
Revises: cp002econ01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "cp002g1a"
down_revision: Union[str, Sequence[str], None] = "cp002econ01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("mission_runs", sa.Column("idempotency_key", sa.String(length=160), nullable=True))
    op.create_index(
        "ix_mission_runs_idempotency_key", "mission_runs", ["idempotency_key"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_mission_runs_idempotency_key", table_name="mission_runs")
    op.drop_column("mission_runs", "idempotency_key")
