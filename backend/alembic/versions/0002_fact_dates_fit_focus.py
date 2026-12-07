"""fact dates and the onboarding's fit focus

Additive and nullable, so existing rows stay valid and older code keeps working:
- facts.start_date / facts.end_date: when a job, degree or licence started and ended;
- preferences.fit_focus: the onboarding's "what should rank first?" choice (skills / mix / direction).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # batch_alter_table so SQLite (which can't drop columns in place) gets the same migration as PostgreSQL.
    with op.batch_alter_table('facts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('start_date', sa.Date(), nullable=True))
        batch_op.add_column(sa.Column('end_date', sa.Date(), nullable=True))
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.add_column(sa.Column('fit_focus', sa.String(length=10), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.drop_column('fit_focus')
    with op.batch_alter_table('facts', schema=None) as batch_op:
        batch_op.drop_column('end_date')
        batch_op.drop_column('start_date')
