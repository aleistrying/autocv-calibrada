"""preferences.open_to_relocate and preferences.relocate_to: a user who would move for a job

open_to_relocate (bool, default false) with an empty relocate_to means "anywhere in Canada": other cities pass the
location gate, lower in the list. relocate_to (JSON list of "City, PR", province codes or "Canada", default [])
means "only to these places": a job there passes like one of the user's cities. Existing rows get the defaults,
so nobody's matches change until they choose.

Revision ID: 0008_relocation
Revises: 0007_tour_seen
Create Date: 2026-12-07 18:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0008_relocation'
down_revision: str | None = '0007_tour_seen'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.add_column(sa.Column('open_to_relocate', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('relocate_to', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.drop_column('relocate_to')
        batch_op.drop_column('open_to_relocate')
