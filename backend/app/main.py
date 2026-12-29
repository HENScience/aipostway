"""AIPostway FastAPI 应用装配、健康检查与优雅停机。"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.router import router as admin_router
from app.agents.router import router as agents_router
from app.auth.repository import AuthRepository
from app.auth.router import router as auth_router
from app.auth.service import AuthService
from app.audit.router import router as audit_router
from app.capabilities.router import router as capabilities_router
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db, init_local_schema
from app.core.logging import configure_logging, get_logger
from app.core.middleware import register_middlewares
from app.core.redis import cache
from app.gateway.router import router as gateway_router
from app.knowledge.router import router as knowledge_router
from app.models import Agent, ModelCatalog, Provider, ProviderKey
from app.models_config.router import router as models_router
from app.stats.router import router as stats_router

logger = get_logger("aipostway.main")


async def _seed_demo(session: AsyncSession) -> None:
    """开发环境注入演示厂商与内置 Agent，便于一键启动后直接体验。"""
    if (await session.execute(select(Provider).limit(1))).scalar_one_or_none():
        return
    provider = Provider(
        org_id="default-org",
        name="本地演示模型",
        base_url="local://mock",
        protocol="mock",
        status="active",
        config_json={"context_length": 8192},
    )
    session.add(provider)
    await session.flush()
    session.add(ProviderKey(provider_id=provider.id, encrypted_key="demo", masked_key="demo****key", weight=1))
    for name in ("mock-chat", "mock-analyst", "mock-report"):
        session.add(
            ModelCatalog(
                provider_id=provider.id,
                model_name=name,
                display_name=name,
                input_price_per_1k=0.001,
                output_price_per_1k=0.002,
                is_default=name == "mock-chat",
            )
        )
    session.add(
        Agent(
            org_id="default-org",
            type="general",
            name="通用分析 Agent",
            description="自主规划、多轮工具与思考，一句话生成分析报告",
            model_name="mock-chat",
            system_prompt="你是企业通用分析助手，输出结构化、可执行的分析结论。",
            tool_refs=["mcp:enterprise.data_query", "skill:report"],
        )
    )
    session.add(
        Agent(
            org_id="default-org",
            type="custom",
            name="销售数据分析助手",
            description="基于数据文件与只读库表分析销售与毛利",
            model_name="mock-analyst",
            system_prompt="你是企业销售分析专家，仅基于已授权数据给出结论。",
            tool_refs=["skill:data_analysis"],
        )
    )
    await session.commit()
    logger.info("demo_seed_created", extra={"event": "seed"})


SAMPLE_SALES_CSV = """业务线,季度,收入_万元,成本_万元,毛利率_%,客户数,工单量
云服务,Q1,1280,742,42.0,318,124
云服务,Q2,1465,812,44.6,352,131
企业软件,Q1,960,510,46.9,214,88
企业软件,Q2,1088,561,48.4,239,92
智能硬件,Q1,720,585,18.8,156,210
智能硬件,Q2,695,662,4.7,149,347
数据服务,Q1,540,268,50.4,97,45
数据服务,Q2,612,296,51.6,108,49
"""


async def _seed_sample_data() -> None:
    """为非生产环境注入一份真实 CSV 数据文件，供 Agent 演示真实工具分析。"""
    folder = Path(get_settings().storage_dir) / "samples"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "quarterly_sales.csv"
    if not target.exists():
        target.write_text(SAMPLE_SALES_CSV, encoding="utf-8")
        logger.info("sample_data_created", extra={"event": "seed_sample", "path": str(target)})


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configure_logging(s.debug)
    await init_local_schema()
    async with SessionLocal() as session:
        await AuthService(AuthRepository(session)).bootstrap_admin()
        if s.env != "production":
            await _seed_demo(session)
            await _seed_sample_data()
    logger.info("api_started", extra={"event": "startup", "env": s.env, "db_dialect": s.db_dialect})
    yield
    logger.info("api_shutting_down", extra={"event": "shutdown"})
    if hasattr(cache, "close"):
        await cache.close()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="AIPostway API",
        description="企业 AI 大模型网关与 Agent 平台",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if s.env == "production" else "/docs",
        redoc_url=None if s.env == "production" else "/redoc",
        openapi_url=None if s.env == "production" else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key", "X-Request-ID"],
    )
    register_middlewares(app)

    @app.get("/health", tags=["探针"])
    async def health():
        return {"status": "ok", "service": s.app_name}

    @app.get("/ready", tags=["探针"])
    async def ready(db: AsyncSession = Depends(get_db)):
        await db.execute(select(1))
        return {"status": "ready", "db": s.db_dialect, "redis": "memory" if s.redis_memory else "external"}

    for r in (
        auth_router, admin_router, models_router, gateway_router,
        agents_router, audit_router, stats_router, capabilities_router, knowledge_router,
    ):
        app.include_router(r, prefix=s.api_prefix)
    return app


app = create_app()
