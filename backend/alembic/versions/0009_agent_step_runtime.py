"""Agent 执行轨迹增加实时状态、轮次、工具名与动态标题。

Revision ID: 0009_agent_step_runtime
Revises: 0008_model_length_sources
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0009_agent_step_runtime"
down_revision = "0008_model_length_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_steps")}
    if "status" not in cols:
        op.add_column("agent_steps", sa.Column("status", sa.String(length=16), nullable=False, server_default="done"))
    if "round" not in cols:
        op.add_column("agent_steps", sa.Column("round", sa.Integer(), nullable=False, server_default="0"))
    if "tool_name" not in cols:
        op.add_column("agent_steps", sa.Column("tool_name", sa.String(length=64), nullable=False, server_default=""))
    if "title" not in cols:
        op.add_column("agent_steps", sa.Column("title", sa.String(length=160), nullable=False, server_default=""))


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_steps")}
    for name in ("title", "tool_name", "round", "status"):
        if name in cols:
            op.drop_column("agent_steps", name)
