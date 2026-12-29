"""Agent 专属知识与报告公开分享令牌。

Revision ID: 0007_agent_knowledge_shares
Revises: 0006_model_max_output_tokens
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_agent_knowledge_shares"
down_revision = "0006_model_max_output_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "agent_knowledge" not in tables:
        op.create_table(
            "agent_knowledge",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("agent_id", sa.String(length=36), sa.ForeignKey("agents.id"), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("source_type", sa.String(length=24), nullable=False, server_default="manual"),
            sa.Column("source_file", sa.String(length=512), nullable=True),
            sa.Column("content", sa.Text(), nullable=False, server_default=""),
            sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("meta_json", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_by", sa.String(length=36), nullable=True),
            sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index("ix_agent_knowledge_agent_id", "agent_knowledge", ["agent_id"])
    if "report_shares" not in tables:
        op.create_table(
            "report_shares",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("agent_tasks.id"), nullable=False),
            sa.Column("token", sa.String(length=64), nullable=False, unique=True),
            sa.Column("created_by", sa.String(length=36), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        op.create_index("ix_report_shares_task_id", "report_shares", ["task_id"])
        op.create_index("ix_report_shares_token", "report_shares", ["token"])


def downgrade() -> None:
    op.drop_table("report_shares")
    op.drop_table("agent_knowledge")
