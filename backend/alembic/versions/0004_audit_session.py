"""清理 mock- 调用日志并为 Agent 任务增加 session_id 会话维度。

Revision ID: 0004_audit_session
Revises: 0003_remove_mock
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_audit_session"
down_revision = "0003_remove_mock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()

    # 1. 清理历史演示模型调用日志（仅 mock- 前缀记录）
    call_log = sa.table("gateway_call_log", sa.column("model_name", sa.String))
    bind.execute(sa.delete(call_log).where(call_log.c.model_name.like("mock-%")))

    # 2. 审计会话维度：agent_tasks.session_id
    inspector = sa.inspect(bind)
    if "agent_tasks" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("agent_tasks")}
    if "session_id" not in columns:
        op.add_column("agent_tasks", sa.Column("session_id", sa.String(64), nullable=True))
    indexes = {i["name"] for i in inspector.get_indexes("agent_tasks")}
    if "ix_agent_tasks_session_id" not in indexes:
        op.create_index("ix_agent_tasks_session_id", "agent_tasks", ["session_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "agent_tasks" in inspector.get_table_names():
        indexes = {i["name"] for i in inspector.get_indexes("agent_tasks")}
        if "ix_agent_tasks_session_id" in indexes:
            op.drop_index("ix_agent_tasks_session_id", table_name="agent_tasks")
        columns = {c["name"] for c in inspector.get_columns("agent_tasks")}
        if "session_id" in columns:
            op.drop_column("agent_tasks", "session_id")
