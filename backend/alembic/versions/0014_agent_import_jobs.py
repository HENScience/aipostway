"""Hive 离线导入任务表。

Revision ID: 0014_agent_import_jobs
Revises: 0013_agent_knowledge_type
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0014_agent_import_jobs"
down_revision = "0013_agent_knowledge_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "agent_import_jobs" in existing:
        return
    op.create_table(
        "agent_import_jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("agent_id", sa.String(36), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("source_id", sa.String(36), nullable=False),
        sa.Column("job_type", sa.String(24), nullable=False, server_default="hive_import"),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("imported_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("config_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("summary_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_agent_import_jobs_agent_id", "agent_import_jobs", ["agent_id"])
    op.create_index("ix_agent_import_jobs_source_id", "agent_import_jobs", ["source_id"])


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "agent_import_jobs" in existing:
        op.drop_table("agent_import_jobs")
