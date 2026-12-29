"""PostgreSQL 环境启用 pgvector（MySQL 环境自动跳过）。

Revision ID: 0002_pgvector
Revises: 0001_init
"""
from alembic import op

revision = "0002_pgvector"
down_revision = "0001_init"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE kb_chunks ADD COLUMN IF NOT EXISTS embedding_vec vector(1536)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_kb_chunks_embedding_vec ON kb_chunks "
        "USING hnsw (embedding_vec vector_cosine_ops)"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_kb_chunks_embedding_vec")
    op.execute("ALTER TABLE kb_chunks DROP COLUMN IF EXISTS embedding_vec")
