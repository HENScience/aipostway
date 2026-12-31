"""Agent 任务级选项（输入框指定的 MCP Server 引用）。

Revision ID: 0012_agent_task_options
Revises: 0011_data_source_meta
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0012_agent_task_options"
down_revision = "0011_data_source_meta"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_tasks")}
    if "options_json" not in cols:
        op.add_column(
            "agent_tasks",
            sa.Column("options_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        )


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_tasks")}
    if "options_json" in cols:
        op.drop_column("agent_tasks", "options_json")
