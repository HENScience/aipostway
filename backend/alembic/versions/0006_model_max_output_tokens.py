"""模型目录新增最大输出长度 max_output_tokens。

Revision ID: 0006_model_max_output_tokens
Revises: 0005_agent_sessions
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0006_model_max_output_tokens"
down_revision = "0005_agent_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "model_catalog" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("model_catalog")}
    if "max_output_tokens" not in cols:
        op.add_column(
            "model_catalog",
            sa.Column("max_output_tokens", sa.Integer(), nullable=False, server_default="8192"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "model_catalog" not in inspector.get_table_names():
        return
    cols = {c["name"] for c in inspector.get_columns("model_catalog")}
    if "max_output_tokens" in cols:
        op.drop_column("model_catalog", "max_output_tokens")
