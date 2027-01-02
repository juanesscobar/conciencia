"""CP-002 P0: merge the two divergent alembic heads (no schema change).

Revision ID: cp002merge01
Revises: b8c9d0e1f2a3, c3d4e5f6a7b9
"""
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "cp002merge01"
down_revision: Union[str, Sequence[str], None] = ("b8c9d0e1f2a3", "c3d4e5f6a7b9")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """No DDL: only joins the two branches into a single head."""
    pass


def downgrade() -> None:
    """No DDL: splitting back into the two original heads."""
    pass
