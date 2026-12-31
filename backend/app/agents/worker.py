"""独立 Worker 进程：消费任务流、幂等执行、失败重试、孤儿任务回收与 Hive 离线导入。"""
from __future__ import annotations

import asyncio

from app.agents.hive_import import claim_next_job, execute_import_job, recover_stale_jobs
from app.agents.service import execute_agent_task, recover_stale_tasks
from app.core.logging import configure_logging, get_logger
from app.core.redis import STREAM_DLQ, STREAM_TASKS, cache

logger = get_logger("aipostway.worker")

SWEEP_INTERVAL_SECONDS = 10
MAX_CONCURRENT_IMPORTS = 2


async def _handle_entry(entry: dict) -> None:
    payload = entry["data"]
    task_id = payload.get("task_id")
    if not task_id:
        return
    try:
        await execute_agent_task(task_id)
        await cache.ack(STREAM_TASKS, entry["id"])
    except Exception as exc:
        logger.exception("worker_task_error", extra={"event": "worker_error", "task_id": task_id})
        await cache.publish(STREAM_DLQ, {"task_id": task_id, "error": str(exc), "retry": 1})
        try:
            await cache.ack(STREAM_TASKS, entry["id"])
        except Exception:
            pass


async def run_once() -> None:
    entries = await cache.consume(STREAM_TASKS, count=5)
    for entry in entries:
        await _handle_entry(entry)


async def _reclaim_pending() -> None:
    """进程重启后重新处理上次已投递但未确认的消息，防止排队任务丢失。"""
    while True:
        entries = await cache.reclaim_pending(STREAM_TASKS, count=5)
        if not entries:
            break
        for entry in entries:
            await _handle_entry(entry)


async def _sweeper() -> None:
    """定时巡检失联/超时任务并收束，兜底服务重启后残留的 running 状态。"""
    while True:
        try:
            await recover_stale_tasks()
        except Exception:
            logger.exception("worker_sweep_error")
        await asyncio.sleep(SWEEP_INTERVAL_SECONDS)


async def _run_import_job(job_id: str) -> None:
    try:
        await execute_import_job(job_id)
    except Exception:
        logger.exception("worker_import_error", extra={"event": "worker_import_error", "job_id": job_id})


async def _dispatch_imports(active: set[asyncio.Task]) -> None:
    """在后台并发执行 Hive 离线导入任务，不阻塞 Agent 任务消费。"""
    while len(active) < MAX_CONCURRENT_IMPORTS:
        job_id = await claim_next_job()
        if not job_id:
            break
        task = asyncio.create_task(_run_import_job(job_id))
        active.add(task)
        task.add_done_callback(active.discard)


async def main() -> None:
    configure_logging()
    logger.info("worker_started", extra={"event": "worker_start"})
    # 先回收上次进程退出遗留的运行中/排队超时任务与中断的导入任务，再重投未确认队列消息
    await recover_stale_tasks()
    try:
        recovered = await recover_stale_jobs()
        if recovered:
            logger.info("hive_import_recovered", extra={"event": "hive_import_recovered", "count": recovered})
    except Exception:
        logger.exception("worker_import_recover_error")
    try:
        await _reclaim_pending()
    except Exception:
        logger.exception("worker_reclaim_error")
    sweeper = asyncio.create_task(_sweeper())
    active_imports: set[asyncio.Task] = set()
    try:
        while True:
            try:
                await run_once()
                await _dispatch_imports(active_imports)
            except Exception:
                logger.exception("worker_loop_error")
                await asyncio.sleep(2)
    finally:
        sweeper.cancel()
        for task in list(active_imports):
            task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
