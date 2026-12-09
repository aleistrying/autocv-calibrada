"""embedding_cache: vectors keyed by (embed_model, embed_dim, sha256 of the normalized text)

Every embedding the app asks for is looked up here first and written back after a miss, so a database can be
built once with a paid embedder (Titan) and copied to the demo server whole. Rows hold no text, only its hash.

Revision ID: 0010_embedding_cache
Revises: 0009_embedding_model_dim
Create Date: 2026-12-09 18:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from backend.app.db import EmbeddingVector, UTCDateTime

revision: str = '0010_embedding_cache'
down_revision: str | None = '0009_embedding_model_dim'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'embedding_cache',
        sa.Column('embed_model', sa.String(length=120), nullable=False),
        sa.Column('embed_dim', sa.Integer(), nullable=False),
        sa.Column('text_sha256', sa.String(length=64), nullable=False),
        sa.Column('embedding', EmbeddingVector(), nullable=False),
        sa.Column('created_at', UTCDateTime(), nullable=False),
        sa.PrimaryKeyConstraint('embed_model', 'embed_dim', 'text_sha256'),
    )


def downgrade() -> None:
    op.drop_table('embedding_cache')
