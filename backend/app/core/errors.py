"""类型化错误体系：客户端只看到规范化错误结构，绝不返回堆栈或内部细节。"""
from __future__ import annotations

from typing import Any


class AppError(Exception):
    code: str = "INTERNAL_ERROR"
    status_code: int = 500
    default_message: str = "服务暂时不可用，请稍后重试"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)

    def to_dict(self, request_id: str | None = None) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "request_id": request_id,
            "details": self.details,
        }


class ValidationError(AppError):
    code = "VALIDATION_ERROR"
    status_code = 422
    default_message = "请求参数不合法"


class UnauthorizedError(AppError):
    code = "UNAUTHORIZED"
    status_code = 401
    default_message = "登录状态已失效，请重新登录"


class ForbiddenError(AppError):
    code = "FORBIDDEN"
    status_code = 403
    default_message = "没有执行该操作的权限"


class NotFoundError(AppError):
    code = "NOT_FOUND"
    status_code = 404
    default_message = "请求的资源不存在"


class ConflictError(AppError):
    code = "CONFLICT"
    status_code = 409
    default_message = "资源已存在或状态冲突"


class RateLimitError(AppError):
    code = "RATE_LIMITED"
    status_code = 429
    default_message = "请求过于频繁，请稍后再试"


class UpstreamError(AppError):
    code = "UPSTREAM_ERROR"
    status_code = 502
    default_message = "上游模型服务调用失败"


class ModelKeyInvalidError(UpstreamError):
    code = "MODEL_KEY_INVALID"
    status_code = 502
    default_message = "模型密钥无效，请联系管理员检查厂商配置"


class ServiceUnavailableError(AppError):
    code = "SERVICE_UNAVAILABLE"
    status_code = 503
    default_message = "暂无可用的模型密钥或服务，请稍后再试"
