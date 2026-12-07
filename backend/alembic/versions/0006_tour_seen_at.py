"""preferences.tour_seen_at: when the user first saw the Radar's spotlight tour (null = not yet)

Kept on the server, like onboarded_at (0005), so the tour shows once per account and not once per browser.
Existing rows stay null: the browsers that already saw it still remember it in localStorage.

Revision ID: 0006_tour_seen
Revises: 0005
Create Date: 2026-12-07 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import backend.app.db

revision: str = '0006_tour_seen'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tour_seen_at', backend.app.db.UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.drop_column('tour_seen_at')
