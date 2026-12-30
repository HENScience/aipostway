"""模型目录记录上下文/输出长度来源。

Revision ID: 0008_model_length_sources
Revises: 0007_agent_knowledge_shares
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0008_model_length_sources"
down_revision = "0007_agent_knowledge_shares"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("model_catalog")}
    if "context_source" not in cols:
        op.add_column(
            "model_catalog",
            sa.Column("context_source", sa.String(length=16), nullable=False, server_default="default"),
        )
    if "output_source" not in cols:
        op.add_column(
            "model_catalog",
            sa.Column("output_source", sa.String(length=16), nullable=False, server_default="default"),
        )


def downgrade() -> None:
    cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("model_catalog")}
    if "output_source" in cols:
        op.drop_column("model_catalog", "output_source")
    if "context_source" in cols:
        op.drop_column("model_catalog", "context_source")
