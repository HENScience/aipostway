"""初始表结构：覆盖组织权限、模型配置、网关计量、Agent、审计、MCP/Skill、知识库。

Revision ID: 0001_init
Revises:
Create Date: 2026-12-29
"""
from alembic import op
import sqlalchemy as sa

from app.core.database import Base
import app.models  # noqa: F401

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in Base.metadata.sorted_tables:
        columns = [c.copy() for c in table.columns]
        constraints = [c.copy() for c in table.constraints]
        op.create_table(table.name, *columns, *constraints)
        for idx in table.indexes:
            op.create_index(idx.name, table.name, [c.name for c in idx.columns], unique=idx.unique)


def downgrade() -> None:
    for table in reversed(Base.metadata.sorted_tables):
        op.drop_table(table.name)
