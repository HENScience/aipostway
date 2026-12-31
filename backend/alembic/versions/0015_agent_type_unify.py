"""Agent 不再区分通用/自定义，统一 type 取值。

Revision ID: 0015_agent_type_unify
Revises: 0014_agent_import_jobs
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0015_agent_type_unify"
down_revision = "0014_agent_import_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "agents" not in tables:
        return
    op.execute("UPDATE agents SET type = 'standard' WHERE type <> 'standard'")


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "agents" not in tables:
        return
    # 历史区分已无意义，回退为原先权限最宽的 custom
    op.execute("UPDATE agents SET type = 'custom' WHERE type = 'standard'")
