"""Agent 知识条目区分报告模板与业务知识。

Revision ID: 0013_agent_knowledge_type
Revises: 0012_agent_task_options
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0013_agent_knowledge_type"
down_revision = "0012_agent_task_options"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_knowledge")}
    if "knowledge_type" not in cols:
        op.add_column(
            "agent_knowledge",
            sa.Column("knowledge_type", sa.String(24), nullable=False, server_default="business"),
        )
        # 历史 PDF/MD 文件导入按报告模板归类，手动录入保持业务知识
        op.execute(
            "UPDATE agent_knowledge SET knowledge_type = 'template' "
            "WHERE source_type IN ('pdf', 'md')"
        )


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_knowledge")}
    if "knowledge_type" in cols:
        op.drop_column("agent_knowledge", "knowledge_type")
