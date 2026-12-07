"""preferences.rank_mode ("rules" default | "ai") and the rerank_cache table (AI re-rank, beta, opt-in)

Revision ID: 0004_rank_mode
Revises: 0003
Create Date: 2026-12-07 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import backend.app.db

revision: str = '0004_rank_mode'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.add_column(sa.Column('rank_mode', sa.String(length=10), nullable=False, server_default='rules'))
    op.create_table(
        'rerank_cache',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('profile_hash', sa.String(length=64), nullable=False),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('prompt_version', sa.String(length=20), nullable=False),
        sa.Column('model', sa.String(length=100), nullable=False),
        sa.Column('score', sa.Integer(), nullable=True),
        sa.Column('reason', sa.String(length=300), nullable=True),
        sa.Column('quote', sa.String(length=300), nullable=True),
        sa.Column('created_at', backend.app.db.UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'profile_hash', 'content_hash', 'prompt_version', 'model',
                            name='uq_rerank_cache_key'),
    )
    op.create_index(op.f('ix_rerank_cache_user_id'), 'rerank_cache', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_rerank_cache_user_id'), table_name='rerank_cache')
    op.drop_table('rerank_cache')
    with op.batch_alter_table('preferences', schema=None) as batch_op:
        batch_op.drop_column('rank_mode')
