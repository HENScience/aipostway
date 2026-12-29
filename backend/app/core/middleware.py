"""请求 ID、安全头、结构化访问日志与全局错误处理。"""
from __future__ import annotations

import time
import uuid
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError
from app.core.logging import get_logger, request_id_var

logger = get_logger("aipostway.http")


def register_middlewares(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            latency = round((time.perf_counter() - started) * 1000, 2)
            logger.exception("unhandled_error", extra={"method": request.method, "path": request.url.path, "status": 500, "latency_ms": latency})
            response = JSONResponse(
                status_code=500,
                content=AppError().to_dict(rid),
            )
        finally:
            request_id_var.reset(token)
        latency = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        logger.info(
            "http_request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": latency,
            },
        )
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict(request_id_var.get()))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        from app.core.errors import ValidationError

        fields = []
        for item in exc.errors()[:10]:
            clean = {k: v for k, v in item.items() if k != "ctx"}
            if "ctx" in item:
                clean["ctx"] = {k: str(v) for k, v in item["ctx"].items()}
            fields.append(clean)
        return JSONResponse(
            status_code=422,
            content=ValidationError("请求参数不合法", details={"fields": fields}).to_dict(
                request_id_var.get()
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": code, "message": str(exc.detail), "request_id": request_id_var.get(), "details": {}},
        )
