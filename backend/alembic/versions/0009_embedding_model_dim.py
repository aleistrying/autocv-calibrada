"""posting_chunks and fact_embeddings: which embedding model and size made each vector

The vector columns stop being fixed at 384 dimensions (PostgreSQL: `vector(384)` -> `vector`), and every row records
`embed_model` and `embed_dim`. Existing rows get model "legacy" and size 384, so they are never compared with
vectors from a configured embedder until `python scripts/dev.py reembed` rewrites them: switching embedders is
an explicit command, never silent. SQLite keeps vectors as JSON, so only the two columns are added there.

Revision ID: 0009_embedding_model_dim
Revises: 0008_relocation
Create Date: 2026-12-09 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0009_embedding_model_dim'
down_revision: str | None = '0008_relocation'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ('posting_chunks', 'fact_embeddings')


def upgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.add_column(sa.Column('embed_model', sa.String(length=120), nullable=False,
                                          server_default='legacy'))
            batch_op.add_column(sa.Column('embed_dim', sa.Integer(), nullable=False, server_default='384'))
    if op.get_bind().dialect.name == 'postgresql':
        for table in TABLES:
            op.execute(f'ALTER TABLE {table} ALTER COLUMN embedding TYPE vector')


def downgrade() -> None:
    # Only 384-dim vectors fit the old column: rows of another size are dropped (they can be re-embedded).
    if op.get_bind().dialect.name == 'postgresql':
        for table in TABLES:
            op.execute(f'DELETE FROM {table} WHERE embed_dim <> 384')
            op.execute(f'ALTER TABLE {table} ALTER COLUMN embedding TYPE vector(384)')
    for table in TABLES:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column('embed_dim')
            batch_op.drop_column('embed_model')
