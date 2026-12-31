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
        self._lists: dict[str, list[str]] = {}
        self._list_exp: dict[str, float] = {}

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

    async def delete_if_equals(self, key: str, value: str) -> None:
        item = self._data.get(key)
        if item and item[0] == value:
            self._data.pop(key, None)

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

    async def list_push(self, key: str, value: str, ttl: int = 3600) -> None:
        async with self._lock:
            if self._list_exp.get(key, 0) < time.time():
                self._lists[key] = []
            self._lists.setdefault(key, []).append(value)
            self._list_exp[key] = time.time() + ttl

    async def list_drain(self, key: str) -> list[str]:
        async with self._lock:
            if self._list_exp.get(key, 0) < time.time():
                self._lists.pop(key, None)
                self._list_exp.pop(key, None)
                return []
            return self._lists.pop(key, [])

    async def publish(self, stream: str, payload: dict) -> str:
        entry_id = f"{int(time.time() * 1000)}-0"
        self._streams.setdefault(stream, []).append({"id": entry_id, "data": payload})
        return entry_id

    async def consume(self, stream: str, count: int = 1) -> list[dict]:
        items = self._streams.get(stream, [])
        out = items[:count]
        self._streams[stream] = items[count:]
        return out

    async def reclaim_pending(self, stream: str, count: int = 5) -> list[dict]:
        return []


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

    async def delete_if_equals(self, key: str, value: str) -> None:
        script = """
        if redis.call('GET', KEYS[1]) == ARGV[1] then
            return redis.call('DEL', KEYS[1])
        end
        return 0
        """
        await self.client.eval(script, 1, key, value)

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

    async def list_push(self, key: str, value: str, ttl: int = 3600) -> None:
        await self.client.rpush(key, value)
        await self.client.expire(key, ttl)

    async def list_drain(self, key: str) -> list[str]:
        script = """
        local v = redis.call('LRANGE', KEYS[1], 0, -1)
        redis.call('DEL', KEYS[1])
        return v
        """
        return list(await self.client.eval(script, 1, key))

    async def publish(self, stream: str, payload: dict) -> str:
        import json

        fields = {k: json.dumps(v, ensure_ascii=False, default=str) for k, v in payload.items()}
        # 限制流长度，避免长期运行后 Redis 内存无限增长
        return await self.client.xadd(stream, fields, maxlen=5000, approximate=True)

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

    async def reclaim_pending(self, stream: str, count: int = 5) -> list[dict]:
        """重新读取本消费者组中已投递但尚未 ack 的消息（进程重启后防丢任务）。"""
        import json

        try:
            await self.client.xgroup_create(stream, GROUP_WORKERS, id="0", mkstream=True)
        except Exception:
            pass
        entries = await self.client.xreadgroup(
            GROUP_WORKERS, "worker-local", {stream: "0"}, count=count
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


def task_cancel_key(task_id: str) -> str:
    return f"aipostway:task_cancel:{task_id}"


def task_lock_key(task_id: str) -> str:
    return f"aipostway:task_lock:{task_id}"


def task_heartbeat_key(task_id: str) -> str:
    return f"aipostway:task_heartbeat:{task_id}"


async def touch_task_heartbeat(task_id: str, owner: str, ttl: int) -> None:
    """刷新任务执行租约：心跳与执行锁同生命周期，进程崩溃后自动过期。"""
    await cache.set(task_heartbeat_key(task_id), owner, ttl=ttl)
    await cache.set(task_lock_key(task_id), owner, ttl=ttl)


async def is_task_alive(task_id: str) -> bool:
    """任务当前是否有存活执行进程（心跳存在即视为存活）。"""
    return bool(task_id) and await cache.get(task_heartbeat_key(task_id)) is not None


async def release_task_lease(task_id: str, owner: str) -> None:
    await cache.delete_if_equals(task_heartbeat_key(task_id), owner)
    await cache.delete_if_equals(task_lock_key(task_id), owner)


async def request_task_cancel(task_id: str) -> None:
    """标记任务需要暂停，worker 在下一个推理/工具边界检查并终止执行。"""
    await cache.set(task_cancel_key(task_id), "1", ttl=3600)


async def is_task_cancelled(task_id: str) -> bool:
    return bool(task_id) and await cache.get(task_cancel_key(task_id)) == "1"


def task_append_key(task_id: str) -> str:
    return f"aipostway:task_append:{task_id}"


async def append_task_instruction(task_id: str, text: str) -> None:
    """用户执行中追加的新要求，worker 在下一轮推理前原子取走并注入上下文。"""
    await cache.list_push(task_append_key(task_id), text, ttl=3600)


async def take_task_instructions(task_id: str) -> list[str]:
    if not task_id:
        return []
    return await cache.list_drain(task_append_key(task_id))


async def clear_task_instructions(task_id: str) -> None:
    await cache.delete(task_append_key(task_id))
