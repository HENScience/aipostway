"""移除本地演示模型（mock 协议厂商、mock-% 模型及 Agent 引用）。

Revision ID: 0003_remove_mock
Revises: 0002_pgvector
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_remove_mock"
down_revision = "0002_pgvector"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    model_catalog = sa.table(
        "model_catalog",
        sa.column("id", sa.String),
        sa.column("provider_id", sa.String),
        sa.column("model_name", sa.String),
    )
    providers = sa.table(
        "providers",
        sa.column("id", sa.String),
        sa.column("protocol", sa.String),
        sa.column("base_url", sa.String),
    )
    provider_keys = sa.table(
        "provider_keys",
        sa.column("provider_id", sa.String),
    )
    agents = sa.table(
        "agents",
        sa.column("model_name", sa.String),
    )

    mock_names = [
        row[0] for row in bind.execute(
            sa.select(model_catalog.c.model_name).where(model_catalog.c.model_name.like("mock-%"))
        )
    ]
    mock_provider_ids = [
        row[0] for row in bind.execute(
            sa.select(providers.c.id).where(
                sa.or_(
                    providers.c.protocol == "mock",
                    providers.c.base_url.like("local://mock%"),
                )
            )
        )
    ]

    if mock_names:
        bind.execute(sa.update(agents).where(agents.c.model_name.in_(mock_names)).values(model_name=""))

    model_filter = model_catalog.c.model_name.like("mock-%")
    if mock_provider_ids:
        model_filter = sa.or_(model_filter, model_catalog.c.provider_id.in_(mock_provider_ids))
    bind.execute(sa.delete(model_catalog).where(model_filter))

    if mock_provider_ids:
        bind.execute(sa.delete(provider_keys).where(provider_keys.c.provider_id.in_(mock_provider_ids)))
        bind.execute(sa.delete(providers).where(providers.c.id.in_(mock_provider_ids)))


def downgrade() -> None:
    # 演示模型已废弃，不做回滚注入
    return
