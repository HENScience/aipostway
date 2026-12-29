"""独立 Worker 进程：消费任务流、幂等执行、失败重试与死信队列。"""
from __future__ import annotations

import asyncio
import json

from app.agents.service import execute_agent_task
from app.core.logging import configure_logging, get_logger
from app.core.redis import STREAM_DLQ, STREAM_TASKS, cache

logger = get_logger("aipostway.worker")


async def run_once() -> None:
    entries = await cache.consume(STREAM_TASKS, count=5)
    for entry in entries:
        payload = entry["data"]
        task_id = payload.get("task_id")
        if not task_id:
            continue
        try:
            await execute_agent_task(task_id)
            if hasattr(cache, "ack"):
                await cache.ack(STREAM_TASKS, entry["id"])
        except Exception as exc:
            logger.exception("worker_task_error", extra={"event": "worker_error", "task_id": task_id})
            await cache.publish(STREAM_DLQ, {"task_id": task_id, "error": str(exc), "retry": 1})


async def main() -> None:
    configure_logging()
    logger.info("worker_started", extra={"event": "worker_start"})
    while True:
        try:
            await run_once()
        except Exception:
            logger.exception("worker_loop_error")
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
