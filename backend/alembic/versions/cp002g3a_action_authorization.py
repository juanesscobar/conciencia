"""G3 action authorization binding: action_authorizations table (additive).

Revision ID: cp002g3a
Revises: cp002g2a

Adds the action_authorizations table used to bind human approvals to an exact
canonical action (RFC 8785 payload digest, target, tool identity, budget
reservation/ceiling, policy snapshot). Purely additive: no existing column or
row is modified.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "cp002g3a"
down_revision: Union[str, Sequence[str], None] = "cp002g2a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "action_authorizations",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("action_type", sa.String(length=64), nullable=False),
        sa.Column("tool_identity", sa.String(length=160), nullable=False),
        sa.Column("target_resource", sa.String(length=255), nullable=False),
        sa.Column("action_payload", sa.JSON(), nullable=False),
        sa.Column("canonical_payload", sa.Text(), nullable=False),
        sa.Column("payload_digest", sa.String(length=64), nullable=False),
        sa.Column("mission_id", sa.Uuid(), sa.ForeignKey("missions.id"), nullable=True),
        sa.Column("mission_run_id", sa.Uuid(), nullable=True),
        sa.Column("workflow_id", sa.String(length=64), nullable=True),
        sa.Column("workflow_run_id", sa.String(length=64), nullable=True),
        sa.Column("step_index", sa.Integer(), nullable=True),
        sa.Column("requesting_actor_id", sa.String(length=64), nullable=True),
        sa.Column("requesting_actor_username", sa.String(length=120), nullable=True),
        sa.Column("approving_actor_id", sa.String(length=64), nullable=True),
        sa.Column("approving_actor_username", sa.String(length=120), nullable=True),
        sa.Column("approving_authority", sa.String(length=32), nullable=True),
        sa.Column("budget_reservation_id", sa.String(length=64), nullable=True),
        sa.Column("spending_ceiling_micros", sa.BigInteger(), nullable=True),
        sa.Column("policy_version", sa.String(length=80), nullable=True),
        sa.Column("policy_snapshot", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("proposed_at", sa.DateTime(), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("consumed_at", sa.DateTime(), nullable=True),
        sa.Column("consumed_by", sa.String(length=120), nullable=True),
        sa.Column("rejected_at", sa.DateTime(), nullable=True),
        sa.Column("rejected_by", sa.String(length=120), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_by", sa.String(length=120), nullable=True),
        sa.Column("revoke_reason", sa.String(length=255), nullable=True),
        sa.Column("expired_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("approval_idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("approval_request_hash", sa.String(length=64), nullable=True),
        sa.Column("execution_state", sa.String(length=24), nullable=False),
        sa.Column("dispatch_attempted_at", sa.DateTime(), nullable=True),
        sa.Column("provider_idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("lease_owner", sa.String(length=120), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(), nullable=True),
        sa.Column("fencing_token", sa.Integer(), nullable=True),
        sa.Column("dispatch_outcome", sa.JSON(), nullable=True),
        sa.Column("evidence_ref", sa.String(length=160), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_action_authz_status", "action_authorizations", ["status"], unique=False)
    op.create_index("ix_action_authz_workflow_run", "action_authorizations", ["workflow_run_id"], unique=False)
    op.create_index("ix_action_authz_mission", "action_authorizations", ["mission_id"], unique=False)
    op.create_index("ix_action_authz_digest", "action_authorizations", ["payload_digest"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_action_authz_digest", table_name="action_authorizations")
    op.drop_index("ix_action_authz_mission", table_name="action_authorizations")
    op.drop_index("ix_action_authz_workflow_run", table_name="action_authorizations")
    op.drop_index("ix_action_authz_status", table_name="action_authorizations")
    op.drop_table("action_authorizations")
