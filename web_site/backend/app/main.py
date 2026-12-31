"""AIPostway 产品网站后端入口。"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.routers import admin, public
from app.seed import seed_plans

logger = logging.getLogger("aipostway.site")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

FIELD_LABELS = {
    "name": "姓名",
    "email": "邮箱",
    "company": "公司名称",
    "role": "角色",
    "phone": "手机号",
    "plan": "意向方案",
    "message": "需求描述",
    "path": "页面路径",
}


async def _init_database() -> None:
    last_error: Exception | None = None
    for attempt in range(20):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with SessionLocal() as session:
                await seed_plans(session)
            logger.info("database ready")
            return
        except OperationalError as exc:  # MySQL 启动慢于 API 时自动重试
            last_error = exc
            logger.warning("database not ready (attempt %s), retrying...", attempt + 1)
            await asyncio.sleep(2)
    raise RuntimeError("database init failed") from last_error


@asynccontextmanager
async def lifespan(_: FastAPI):
    await _init_database()
    yield
    await engine.dispose()


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

if settings.cors_origin_list:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

app.include_router(public.router, prefix="/api", tags=["public"])
app.include_router(admin.router, prefix="/api")


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    messages: list[str] = []
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", []) if x not in ("body", "query", "path")]
        field = loc[-1] if loc else ""
        label = FIELD_LABELS.get(field, field or "内容")
        if err.get("type") in ("value_error", "string_type") and field == "email":
            messages.append("请填写有效的邮箱地址")
        elif err.get("type") == "missing":
            messages.append(f"请填写{label}")
        else:
            messages.append(f"{label}填写有误")
    detail = "；".join(dict.fromkeys(messages)) or "提交内容有误，请检查后重试"
    return JSONResponse(status_code=422, content={"detail": detail})
