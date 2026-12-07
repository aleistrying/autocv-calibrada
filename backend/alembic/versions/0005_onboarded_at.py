"""preferences.onboarded_at: when the user finished or skipped the preferences onboarding (null = not yet)

Kept on the server so a second browser does not show the onboarding again. Rows that already have a
fit_focus went through the onboarding (only the wizard sets it), so they are marked done at their updated_at.

Revision ID: 0005
Revises: 0004_rank_mode
Create Date: 2026-12-07 01:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import backend.app.db

revision: str = '0005'
down_revision: str | None = '0004_rank_mode'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.add_column(sa.Column('onboarded_at', backend.app.db.UTCDateTime(), nullable=True))
    op.execute("UPDATE preferences SET onboarded_at = updated_at WHERE fit_focus IS NOT NULL")


def downgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.drop_column('onboarded_at')
