"""Agent 数据源连接与表模型字段中文词典。

Revision ID: 0010_agent_data_sources
Revises: 0009_agent_step_runtime
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0010_agent_data_sources"
down_revision = "0009_agent_step_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_data_sources",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("agent_id", sa.String(length=36), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("db_type", sa.String(length=24), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=True),
        sa.Column("port", sa.Integer(), nullable=True),
        sa.Column("database", sa.String(length=128), nullable=True),
        sa.Column("username", sa.String(length=128), nullable=True),
        sa.Column("encrypted_password", sa.Text(), nullable=True),
        sa.Column("masked_password", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("file_path", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_agent_data_sources_agent_id", "agent_data_sources", ["agent_id"])

    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_resources")}
    if "data_source_id" not in cols:
        op.add_column("agent_resources", sa.Column("data_source_id", sa.String(length=36), nullable=True))
        op.create_index("ix_agent_resources_data_source_id", "agent_resources", ["data_source_id"])


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_resources")}
    if "data_source_id" in cols:
        op.drop_index("ix_agent_resources_data_source_id", "agent_resources")
        op.drop_column("agent_resources", "data_source_id")
    op.drop_index("ix_agent_data_sources_agent_id", "agent_data_sources")
    op.drop_table("agent_data_sources")
