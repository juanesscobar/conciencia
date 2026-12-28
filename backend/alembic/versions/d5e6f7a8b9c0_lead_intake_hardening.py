"""lead intake hardening — leads.idempotency_key/consent + rate-limit table (CAP-GTM-001 update 1.9/2.0)

Additive, nullable columns and one new table. Safe for existing lead rows.

Revision ID: d5e6f7a8b9c0
Revises: cp002g4a
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'd5e6f7a8b9c0'
down_revision: Union[str, Sequence[str], None] = 'cp002g4a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    lead_cols = {c['name'] for c in inspector.get_columns('leads')}
    if 'idempotency_key' not in lead_cols:
        op.add_column('leads', sa.Column('idempotency_key', sa.String(), nullable=True))
    if 'consent' not in lead_cols:
        op.add_column('leads', sa.Column('consent', sa.Boolean(), nullable=True))

    existing_indexes = {idx['name'] for idx in inspector.get_indexes('leads')}
    if 'ix_leads_idempotency_key' not in existing_indexes:
        op.create_index('ix_leads_idempotency_key', 'leads', ['idempotency_key'], unique=True)

    if not inspector.has_table('lead_intake_rate_limits'):
        op.create_table(
            'lead_intake_rate_limits',
            sa.Column('key', sa.String(), nullable=False),
            sa.Column('window_start', sa.DateTime(), nullable=False),
            sa.Column('count', sa.Integer(), nullable=False, server_default='0'),
            sa.PrimaryKeyConstraint('key', 'window_start'),
        )


def downgrade() -> None:
    # Data-preserving: only additive objects are removed. Any rollback of the
    # application must keep the authenticated intake (never revert to the
    # pre-hardening public endpoint); see migration runbook.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table('lead_intake_rate_limits'):
        op.drop_table('lead_intake_rate_limits')
    existing_indexes = {idx['name'] for idx in inspector.get_indexes('leads')}
    if 'ix_leads_idempotency_key' in existing_indexes:
        op.drop_index('ix_leads_idempotency_key', table_name='leads')
    lead_cols = {c['name'] for c in inspector.get_columns('leads')}
    if 'consent' in lead_cols:
        op.drop_column('leads', 'consent')
    if 'idempotency_key' in lead_cols:
        op.drop_column('leads', 'idempotency_key')
