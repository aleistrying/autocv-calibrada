"""preferences.degree_strictness: "strict" (a required degree above yours blocks) or "aim_high"

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06 21:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.add_column(sa.Column('degree_strictness', sa.String(length=20), nullable=False,
                                      server_default='strict'))


def downgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.drop_column('degree_strictness')
