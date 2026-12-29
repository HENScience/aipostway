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
    bind = op.get_bind()
    for table in Base.metadata.sorted_tables:
        inspector = sa.inspect(bind)
        if table.name in inspector.get_table_names():
            continue
        cols = list(table.columns)
        constraints_src = list(table.constraints)
        indexes_src = list(table.indexes)
        columns = []
        for col in cols:
            cp = col.copy()
            # 由下方 table.indexes 统一创建索引，避免 create_table 与 create_index 重复建索引
            cp.index = False
            cp.unique = False
            columns.append(cp)
        constraints = [c.copy() for c in constraints_src]
        op.create_table(table.name, *columns, *constraints)
        existing = {i["name"] for i in sa.inspect(bind).get_indexes(table.name)}
        for idx in indexes_src:
            if idx.name and idx.name not in existing:
                op.create_index(idx.name, table.name, [c.name for c in idx.columns], unique=idx.unique)


def downgrade() -> None:
    for table in reversed(Base.metadata.sorted_tables):
        op.drop_table(table.name)
