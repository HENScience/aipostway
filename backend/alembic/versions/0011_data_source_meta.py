"""Agent 数据源扩展元信息（本地文件数据源、多数据库类型）。

Revision ID: 0011_data_source_meta
Revises: 0010_agent_data_sources
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0011_data_source_meta"
down_revision = "0010_agent_data_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_data_sources")}
    if "meta_json" not in cols:
        op.add_column(
            "agent_data_sources",
            sa.Column("meta_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        )


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("agent_data_sources")}
    if "meta_json" in cols:
        op.drop_column("agent_data_sources", "meta_json")
