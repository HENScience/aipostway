"""Redis 缓存 / 限流 / 任务队列抽象；本地开发可切换内存实现。"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any

from app.core.config import get_settings

STREAM_TASKS = "aipostway:tasks"
STREAM_DLQ = "aipostway:dlq"
GROUP_WORKERS = "aipostway-workers"


class MemoryCache:
    """本地开发/冒烟测试用的内存实现，遵循相同 TTL 与写后失效语义。"""

    def __init__(self) -> None:
        self._data: dict[str, tuple[Any, float | None]] = {}
        self._lock = asyncio.Lock()
        self._streams: dict[str, list[dict]] = {}
        self._seen: set[str] = set()

    async def get(self, key: str) -> str | None:
        item = self._data.get(key)
        if not item:
            return None
        value, expires = item
        if expires is not None and time.time() > expires:
            self._data.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: str, ttl: int = 300) -> None:
        self._data[key] = (value, time.time() + ttl if ttl > 0 else None)

    async def delete(self, *keys: str) -> None:
        for k in keys:
            self._data.pop(k, None)

    async def setnx(self, key: str, value: str, ttl: int = 300) -> bool:
        async with self._lock:
            if await self.get(key) is not None:
                return False
            await self.set(key, value, ttl)
            return True

    async def sliding_window(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        async with self._lock:
            now = time.time()
            q = self._data.get(key)
            items: deque[float] = deque(q[0]) if q and isinstance(q[0], deque) else deque()
            while items and now - items[0] > window_seconds:
                items.popleft()
            if len(items) >= limit:
                self._data[key] = (items, now + window_seconds)
                return False, len(items)
            items.append(now)
            self._data[key] = (items, now + window_seconds)
            return True, len(items)

    async def publish(self, stream: str, payload: dict) -> str:
        entry_id = f"{int(time.time() * 1000)}-0"
        self._streams.setdefault(stream, []).append({"id": entry_id, "data": payload})
        return entry_id

    async def consume(self, stream: str, count: int = 1) -> list[dict]:
        items = self._streams.get(stream, [])
        out = items[:count]
        self._streams[stream] = items[count:]
        return out


class RedisCache:
    def __init__(self, url: str) -> None:
        import redis.asyncio as aioredis

        self.client = aioredis.from_url(url, decode_responses=True, max_connections=50)

    async def get(self, key: str) -> str | None:
        return await self.client.get(key)

    async def set(self, key: str, value: str, ttl: int = 300) -> None:
        await self.client.set(key, value, ex=ttl if ttl > 0 else None)

    async def delete(self, *keys: str) -> None:
        if keys:
            await self.client.delete(*keys)

    async def setnx(self, key: str, value: str, ttl: int = 300) -> bool:
        return bool(await self.client.set(key, value, nx=True, ex=ttl if ttl > 0 else None))

    async def sliding_window(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        """原子滑动窗口限流（Lua 脚本）。"""
        script = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])
        local window = tonumber(ARGV[2])
        local limit = tonumber(ARGV[3])
        redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
        local count = redis.call('ZCARD', key)
        if count >= limit then return {0, count} end
        redis.call('ZADD', key, now, now .. '-' .. math.random())
        redis.call('PEXPIRE', key, window * 1000)
        return {1, count + 1}
        """
        res = await self.client.eval(script, 1, key, time.time(), window_seconds, limit)
        return bool(res[0]), int(res[1])

    async def publish(self, stream: str, payload: dict) -> str:
        import json

        flat = []
        for k, v in payload.items():
            flat.extend([k, json.dumps(v, ensure_ascii=False, default=str)])
        return await self.client.xadd(stream, flat)

    async def consume(self, stream: str, count: int = 1) -> list[dict]:
        import json

        try:
            await self.client.xgroup_create(stream, GROUP_WORKERS, id="0", mkstream=True)
        except Exception:
            pass
        entries = await self.client.xreadgroup(
            GROUP_WORKERS, "worker-local", {stream: ">"}, count=count, block=1000
        )
        result = []
        for _, messages in entries:
            for msg_id, fields in messages:
                result.append({"id": msg_id, "data": {k: json.loads(v) for k, v in fields.items()}})
        return result

    async def ack(self, stream: str, entry_id: str) -> None:
        await self.client.xack(stream, GROUP_WORKERS, entry_id)

    async def close(self) -> None:
        await self.client.aclose()


def make_cache() -> RedisCache | MemoryCache:
    s = get_settings()
    if s.redis_memory:
        return MemoryCache()
    return RedisCache(s.redis_url)


cache = make_cache()

CACHE_TTL_MODEL_CATALOG = 120
CACHE_TTL_KEY_STATE = 60
CACHE_TTL_PERMISSIONS = 300
