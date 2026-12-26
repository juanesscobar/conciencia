"""G2 transactional budget enforcement: reservation scope/lifecycle/micro-units (additive).

Revision ID: cp002g2a
Revises: cp002g1a

Adds nullable scope/lifecycle/arithmetic columns to budget_reservations and makes
mission_id nullable so non-mission dispatch scopes (workflow/agent) can hold
reservations. Backfills legacy rows in-place (status committed -> settled,
micro-unit amounts, scope_key from mission_id).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "cp002g2a"
down_revision: Union[str, Sequence[str], None] = "cp002g1a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("budget_reservations", "mission_id", existing_type=sa.Uuid(), nullable=True)

    op.add_column("budget_reservations", sa.Column("scope_key", sa.String(length=120), nullable=True))
    op.add_column("budget_reservations", sa.Column("operation", sa.String(length=40), nullable=True))
    op.add_column("budget_reservations", sa.Column("actor_id", sa.String(length=100), nullable=True))
    op.add_column("budget_reservations", sa.Column("request_hash", sa.String(length=64), nullable=True))
    op.add_column("budget_reservations", sa.Column("estimated_micros", sa.BigInteger(), nullable=True))
    op.add_column("budget_reservations", sa.Column("actual_micros", sa.BigInteger(), nullable=True))
    op.add_column("budget_reservations", sa.Column("meta", sa.JSON(), nullable=True))
    op.add_column("budget_reservations", sa.Column("settled_at", sa.DateTime(), nullable=True))

    op.create_index("ix_budget_reservations_scope_key", "budget_reservations", ["scope_key"], unique=False)
    op.create_index("ix_budget_reservations_status", "budget_reservations", ["status"], unique=False)

    # Backfill legacy rows (if any). 1 USD = 1_000_000 micros.
    op.execute("UPDATE budget_reservations SET status = 'settled' WHERE status = 'committed'")
    op.execute(
        "UPDATE budget_reservations SET estimated_micros = CAST(ROUND(estimated_usd * 1000000) AS BIGINT) "
        "WHERE estimated_micros IS NULL AND estimated_usd IS NOT NULL"
    )
    op.execute(
        "UPDATE budget_reservations SET actual_micros = CAST(ROUND(actual_usd * 1000000) AS BIGINT) "
        "WHERE actual_micros IS NULL AND actual_usd IS NOT NULL"
    )
    op.execute(
        "UPDATE budget_reservations SET scope_key = 'mission:' || mission_id::text "
        "WHERE scope_key IS NULL AND mission_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("UPDATE budget_reservations SET status = 'committed' WHERE status = 'settled'")
    op.drop_index("ix_budget_reservations_status", table_name="budget_reservations")
    op.drop_index("ix_budget_reservations_scope_key", table_name="budget_reservations")
    op.drop_column("budget_reservations", "settled_at")
    op.drop_column("budget_reservations", "meta")
    op.drop_column("budget_reservations", "actual_micros")
    op.drop_column("budget_reservations", "estimated_micros")
    op.drop_column("budget_reservations", "request_hash")
    op.drop_column("budget_reservations", "actor_id")
    op.drop_column("budget_reservations", "operation")
    op.drop_column("budget_reservations", "scope_key")
    # NOTE: downgrade to NOT NULL mission_id fails if non-mission reservations exist;
    # delete/migrate them manually before downgrading (documented rollback caveat).
    op.alter_column("budget_reservations", "mission_id", existing_type=sa.Uuid(), nullable=False)
