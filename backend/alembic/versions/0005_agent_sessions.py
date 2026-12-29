"""新增 Agent 会话与长短期记忆表，并回填历史会话。

Revision ID: 0005_agent_sessions
Revises: 0004_audit_session
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_agent_sessions"
down_revision = "0004_audit_session"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "agent_sessions" not in tables:
        op.create_table(
            "agent_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("org_id", sa.String(36), nullable=False),
            sa.Column("agent_id", sa.String(36), sa.ForeignKey("agents.id"), nullable=False),
            sa.Column("user_id", sa.String(36), nullable=False),
            sa.Column("title", sa.String(128), nullable=False, server_default="新建会话"),
            sa.Column("summary", sa.Text(), nullable=False, server_default=""),
            sa.Column("compressed_task_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("title_auto_named", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_by", sa.String(36), nullable=True),
            sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
        for name, cols in (
            ("ix_agent_sessions_org_id", ["org_id"]),
            ("ix_agent_sessions_agent_id", ["agent_id"]),
            ("ix_agent_sessions_user_id", ["user_id"]),
        ):
            op.create_index(name, "agent_sessions", cols)

    if "agent_tasks" in tables:
        cols = {c["name"] for c in inspector.get_columns("agent_tasks")}
        if "retry_of_task_id" not in cols:
            op.add_column("agent_tasks", sa.Column("retry_of_task_id", sa.String(36), nullable=True))

        # 回填已有会话维度的任务，保证升级后历史会话列表可见
        sessions = sa.table(
            "agent_sessions",
            sa.column("id", sa.String),
            sa.column("org_id", sa.String),
            sa.column("agent_id", sa.String),
            sa.column("user_id", sa.String),
            sa.column("title", sa.String),
            sa.column("summary", sa.Text),
            sa.column("compressed_task_count", sa.Integer),
            sa.column("title_auto_named", sa.Boolean),
            sa.column("last_active_at", sa.DateTime(timezone=True)),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("updated_at", sa.DateTime(timezone=True)),
            sa.column("created_by", sa.String),
        )
        tasks = sa.table(
            "agent_tasks",
            sa.column("session_id", sa.String),
            sa.column("org_id", sa.String),
            sa.column("agent_id", sa.String),
            sa.column("created_by", sa.String),
            sa.column("created_at", sa.DateTime(timezone=True)),
            sa.column("input_text", sa.Text),
        )
        import uuid
        from datetime import datetime, timezone

        rows = bind.execute(
            sa.select(
                tasks.c.session_id,
                tasks.c.org_id,
                tasks.c.agent_id,
                tasks.c.created_by,
                sa.func.max(tasks.c.created_at).label("last_at"),
            )
            .where(tasks.c.session_id.is_not(None))
            .group_by(tasks.c.session_id, tasks.c.org_id, tasks.c.agent_id, tasks.c.created_by)
        ).mappings().all()
        existing = {r[0] for r in bind.execute(sa.select(sessions.c.id)).all()}
        now = datetime.now(timezone.utc)
        for row in rows:
            sid = row["session_id"]
            if sid in existing:
                continue
            first_input = bind.execute(
                sa.select(tasks.c.input_text)
                .where(tasks.c.session_id == sid)
                .order_by(tasks.c.created_at)
                .limit(1)
            ).scalar()
            title = "新建会话"
            if first_input:
                title = " ".join(str(first_input).split())[:24]
            bind.execute(
                sa.insert(sessions).values(
                    id=sid,
                    org_id=row["org_id"],
                    agent_id=row["agent_id"],
                    user_id=row["created_by"] or "",
                    title=title,
                    summary="",
                    compressed_task_count=0,
                    title_auto_named=bool(first_input),
                    last_active_at=row["last_at"] or now,
                    created_at=row["last_at"] or now,
                    updated_at=now,
                    created_by=row["created_by"],
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "agent_tasks" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("agent_tasks")}
        if "retry_of_task_id" in cols:
            op.drop_column("agent_tasks", "retry_of_task_id")
    if "agent_sessions" in inspector.get_table_names():
        op.drop_table("agent_sessions")
