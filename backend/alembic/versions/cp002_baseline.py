"""CP-002 P0: verified migration baseline matching the deployed schema (no DDL).

Revision ID: cp002baseline
Revises: cp002merge01

The deployed PostgreSQL database had no ``alembic_version`` table. This revision
is an intentional no-op marker: it exists so staging (and later production) can
be stamped to the baseline ONLY AFTER the deployed schema fingerprint has been
compared against the models metadata (scripts/cp002_schema_compare.py).

Do not stamp a database to this revision without the schema comparison evidence.
The P0 economics attribution migration (cp002econ01) builds on top of it.
"""
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "cp002baseline"
down_revision: Union[str, Sequence[str], None] = "cp002merge01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
