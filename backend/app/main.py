"""AIPostway FastAPI 应用装配、健康检查与优雅停机。"""
from __future__ import annotations

from contextlib import asynccontextmanager, suppress
import asyncio
from pathlib import Path

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
from fastapi.staticfiles import StaticFiles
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
from app.models_config.router import router as models_router
from app.share.router import router as share_router
from app.stats.router import router as stats_router

logger = get_logger("aipostway.main")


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
            await _seed_sample_data()
    await cache.delete("aipostway:cache:model_catalog")
    from app.agents.service import recover_stale_tasks

    async def _orphan_sweeper() -> None:
        """服务重启后兜底收束失联任务，避免数据库长期残留「执行中」。"""
        while True:
            await recover_stale_tasks()
            await asyncio.sleep(15)

    await recover_stale_tasks()
    sweeper = asyncio.create_task(_orphan_sweeper())
    logger.info("api_started", extra={"event": "startup", "env": s.env, "db_dialect": s.db_dialect})
    yield
    sweeper.cancel()
    with suppress(asyncio.CancelledError):
        await sweeper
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
        docs_url=None,
        redoc_url=None,
        openapi_url=None if s.env == "production" else "/openapi.json",
    )
    # 自托管 Swagger UI / ReDoc 静态资源，避免外网 CDN 不可达导致文档页空白
    app.mount(
        "/apidocs",
        StaticFiles(directory=str(Path(__file__).parent / "static" / "apidocs")),
        name="apidocs",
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

    @app.get("/docs", include_in_schema=False)
    async def swagger_docs():
        if s.env == "production":
            raise HTTPException(status_code=404, detail="Not Found")
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title=f"{s.app_name} API - Swagger UI",
            swagger_js_url="/apidocs/swagger-ui-bundle.js",
            swagger_css_url="/apidocs/swagger-ui.css",
            swagger_favicon_url="",
            swagger_ui_parameters={"persistAuthorization": True, "displayRequestDuration": True},
        )

    @app.get("/redoc", include_in_schema=False)
    async def redoc_docs():
        if s.env == "production":
            raise HTTPException(status_code=404, detail="Not Found")
        return get_redoc_html(
            openapi_url="/openapi.json",
            title=f"{s.app_name} API - ReDoc",
            redoc_js_url="/apidocs/redoc.standalone.js",
            redoc_favicon_url="",
            with_google_fonts=False,
        )

    for r in (
        auth_router, admin_router, models_router, gateway_router,
        agents_router, audit_router, stats_router, capabilities_router, knowledge_router, share_router,
    ):
        app.include_router(r, prefix=s.api_prefix)
    return app


app = create_app()
