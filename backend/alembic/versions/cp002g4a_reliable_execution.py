"""G4 reliable execution: execution_intents outbox + execution_attempts (additive).

Revision ID: cp002g4a
Revises: cp002g3a

Purely additive: creates the durable execution intent/outbox table and the
per-attempt fencing history table. No existing table or row is modified.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "cp002g4a"
down_revision: Union[str, Sequence[str], None] = "cp002g3a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "execution_intents",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("authorization_id", sa.String(length=64),
                  sa.ForeignKey("action_authorizations.id"), nullable=True),
        sa.Column("authorization_digest", sa.String(length=64), nullable=True),
        sa.Column("mission_id", sa.Uuid(), sa.ForeignKey("missions.id"), nullable=True),
        sa.Column("mission_run_id", sa.Uuid(), nullable=True),
        sa.Column("workflow_id", sa.String(length=64), nullable=True),
        sa.Column("workflow_run_id", sa.String(length=64), nullable=True),
        sa.Column("step_index", sa.Integer(), nullable=True),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("tool_identity", sa.String(length=160), nullable=False),
        sa.Column("target_resource", sa.String(length=255), nullable=False),
        sa.Column("action_payload", sa.JSON(), nullable=False),
        sa.Column("canonical_payload", sa.Text(), nullable=False),
        sa.Column("payload_digest", sa.String(length=64), nullable=False),
        sa.Column("budget_reservation_id", sa.String(length=64), nullable=True),
        sa.Column("provider_idempotency_key", sa.String(length=160), nullable=True, unique=True),
        sa.Column("provider_capability", sa.String(length=40), nullable=True),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("lease_owner", sa.String(length=120), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("result_payload", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("outcome", sa.JSON(), nullable=True),
        sa.Column("verification", sa.JSON(), nullable=True),
        sa.Column("verification_state", sa.String(length=24), nullable=True),
        sa.Column("evidence_ref", sa.String(length=160), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("dispatch_started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_exec_intent_state", "execution_intents", ["state"], unique=False)
    op.create_index("ix_exec_intent_authorization", "execution_intents", ["authorization_id"], unique=False)
    op.create_index("ix_exec_intent_workflow_run", "execution_intents", ["workflow_run_id"], unique=False)
    op.create_index("ix_exec_intent_mission", "execution_intents", ["mission_id"], unique=False)

    op.create_table(
        "execution_attempts",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("intent_id", sa.String(length=64),
                  sa.ForeignKey("execution_intents.id"), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("worker_id", sa.String(length=120), nullable=True),
        sa.Column("fencing_token", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("provider_idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("dispatch_started_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("outcome", sa.JSON(), nullable=True),
    )
    op.create_index("ix_exec_attempt_intent", "execution_attempts", ["intent_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_exec_attempt_intent", table_name="execution_attempts")
    op.drop_table("execution_attempts")
    op.drop_index("ix_exec_intent_mission", table_name="execution_intents")
    op.drop_index("ix_exec_intent_workflow_run", table_name="execution_intents")
    op.drop_index("ix_exec_intent_authorization", table_name="execution_intents")
    op.drop_index("ix_exec_intent_state", table_name="execution_intents")
    op.drop_table("execution_intents")
