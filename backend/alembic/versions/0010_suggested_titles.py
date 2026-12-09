"""suggested_titles: roles a user might also fit, with their source and the user's accept/dismiss

One row per (user, title). Dismissed rows are kept so a dismissed title is never suggested again; accepted titles
join the user's target titles for scoring and for the daily per-user ingest queries.

Revision ID: 0010_suggested_titles
Revises: 0009_embedding_model_dim
Create Date: 2026-12-09 18:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from backend.app.db import UTCDateTime

revision: str = '0010_suggested_titles'
down_revision: str | None = '0009_embedding_model_dim'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'suggested_titles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('title_key', sa.String(length=120), nullable=False),
        sa.Column('source', sa.String(length=10), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('why', sa.String(length=300), nullable=False),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.Column('updated_at', UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'title_key', name='uq_suggested_titles_user_key'),
    )
    op.create_index(op.f('ix_suggested_titles_user_id'), 'suggested_titles', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_suggested_titles_user_id'), table_name='suggested_titles')
    op.drop_table('suggested_titles')
