"""lead intake hardening — additive columns + durable rate-limit table (CAP-GTM-001)

Isolated release branch from the production baseline (v2-refactor 1f4ebf8).
The production database is stamped at cp002econ01, so this revision builds on it.

Revision ID: e6f7a8b9c0d1
Revises: cp002econ01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e6f7a8b9c0d1'
down_revision: Union[str, Sequence[str], None] = 'cp002econ01'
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
    # Data-preserving: only additive objects are removed. Application rollback
    # must keep the authenticated intake (never revert to the public endpoint).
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
