"""极简内存限流：按客户端 IP 做固定窗口计数，保护写接口免受刷量。"""
from __future__ import annotations

import time
from collections import defaultdict

from app.config import get_settings


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = defaultdict(list)

    def allow(self, key: str) -> bool:
        settings = get_settings()
        window = settings.rate_limit_window_seconds
        now = time.monotonic()
        bucket = [t for t in self._hits[key] if now - t < window]
        if len(bucket) >= settings.rate_limit_max_requests:
            self._hits[key] = bucket
            return False
        bucket.append(now)
        self._hits[key] = bucket
        # 防止长期运行内存无限增长
        if len(self._hits) > 5000:
            for k in list(self._hits)[:2000]:
                self._hits.pop(k, None)
        return True

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)


limiter = RateLimiter()


def client_ip(request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "")[:64] or "unknown"
