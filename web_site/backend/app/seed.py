"""首次启动写入默认价格方案。"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Plan

DEFAULT_PLANS: list[dict] = [
    {
        "code": "community",
        "name": "开源社区版",
        "tagline": "Apache-2.0 开源，技术团队自助部署，快速体验 DataAgent 与通用 Agent。",
        "price": "¥0",
        "price_unit": "永久免费",
        "highlight": False,
        "badge": "Open Source",
        "features": [
            "完整源码与 Docker Compose 一键部署",
            "数据分析 DataAgent（文件 / 7 类数据库直连 / Hive 离线迁移）",
            "通用 Agent（多步推理、工具调用、沙箱、报告归档）",
            "模型统一网关：OpenAI 兼容 / Anthropic 多厂商接入",
            "MCP & Skill、知识库、任务审计、RBAC 权限",
            "社区 Issue 支持",
        ],
        "cta_label": "查看 GitHub",
        "cta_action": "github",
        "sort_order": 1,
    },
    {
        "code": "pro",
        "name": "专业版",
        "tagline": "面向成长型团队的开箱即用方案，含实施陪跑与专属技术支持。",
        "price": "¥19,800",
        "price_unit": "起 / 年",
        "highlight": True,
        "badge": "最受欢迎",
        "features": [
            "包含开源版全部能力，生产级部署与调优",
            "1 次远程部署实施 + 2 次业务场景共创工作坊",
            "数据源接入与语义层（字段中文词典）梳理指导",
            "专属技术支持群，工作日 8 小时内响应",
            "版本升级协助与安全补丁通知",
            "商业使用许可与合规咨询",
        ],
        "cta_label": "预约演示",
        "cta_action": "contact",
        "sort_order": 2,
    },
    {
        "code": "enterprise",
        "name": "企业版",
        "tagline": "面向多组织、强合规诉求的私有化交付与深度定制。",
        "price": "定制报价",
        "price_unit": "",
        "highlight": False,
        "badge": "Private Deployment",
        "features": [
            "完全私有化 / 信创环境部署与高可用架构",
            "多组织隔离、SSO / LDAP 对接、细粒度审计",
            "自定义方言、专属 MCP / Skill 与行业指标口径",
            "数据源专属适配（含 Hive 大规模离线迁移方案）",
            "7×24 专属服务与 SLA 保障",
            "源码级定制与二次开发授权",
        ],
        "cta_label": "联系销售",
        "cta_action": "contact",
        "sort_order": 3,
    },
]


async def seed_plans(session: AsyncSession) -> None:
    count = (await session.execute(select(func.count(Plan.id)))).scalar_one()
    if count:
        return
    session.add_all(Plan(**item) for item in DEFAULT_PLANS)
    await session.commit()
