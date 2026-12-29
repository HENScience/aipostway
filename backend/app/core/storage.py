"""MinIO 对象存储：Agent 报告落盘与读取，失败时回退本地 storage 目录。"""
from __future__ import annotations

import asyncio
import io
from functools import lru_cache

from minio import Minio

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("aipostway.storage")

MINIO_PREFIX = "minio://"


@lru_cache(maxsize=1)
def get_report_storage() -> "ReportStorage":
    return ReportStorage()


class ReportStorage:
    def __init__(self) -> None:
        s = get_settings()
        self.enabled = s.minio_enabled
        self.bucket = s.minio_bucket
        self.client: Minio | None = None
        if self.enabled:
            self.client = Minio(
                s.minio_endpoint,
                access_key=s.minio_access_key,
                secret_key=s.minio_secret_key,
                secure=s.minio_secure,
            )
        self._bucket_ready = False

    async def _ensure_bucket(self) -> None:
        if not self.client or self._bucket_ready:
            return

        def _create() -> None:
            assert self.client is not None
            if not self.client.bucket_exists(self.bucket):
                self.client.make_bucket(self.bucket)

        await asyncio.to_thread(_create)
        self._bucket_ready = True

    @staticmethod
    def object_key(path: str) -> str:
        """将 minio://bucket/reports/x.md 转为 reports/x.md。"""
        return path[len(MINIO_PREFIX):].split("/", 1)[1] if path.startswith(MINIO_PREFIX) else path

    async def put_report(self, task_id: str, content: str) -> str | None:
        """上传报告 Markdown 至 MinIO，返回 minio://bucket/key；失败返回 None。"""
        if not self.client:
            return None
        key = f"reports/{task_id}.md"
        data = content.encode("utf-8")
        try:
            await self._ensure_bucket()
            await asyncio.to_thread(
                self.client.put_object,
                self.bucket, key, io.BytesIO(data), len(data), "text/markdown; charset=utf-8",
            )
            return f"{MINIO_PREFIX}{self.bucket}/{key}"
        except Exception as exc:
            logger.warning("minio_upload_failed", extra={"event": "minio_upload_failed", "task_id": task_id, "error": str(exc)})
            self._bucket_ready = False
            return None

    async def get_report(self, path: str) -> str | None:
        """读取 MinIO 报告文本；非 MinIO 路径或读取失败返回 None。"""
        if not path.startswith(MINIO_PREFIX) or not self.client:
            return None
        key = self.object_key(path)
        try:
            await self._ensure_bucket()
            response = await asyncio.to_thread(self.client.get_object, self.bucket, key)
            try:
                return response.read().decode("utf-8")
            finally:
                response.close()
                response.release_conn()
        except Exception as exc:
            logger.warning("minio_read_failed", extra={"event": "minio_read_failed", "key": key, "error": str(exc)})
            self._bucket_ready = False
            return None

    async def delete_report(self, path: str) -> None:
        """删除 MinIO 报告对象；失败仅记录告警，不影响任务记录删除。"""
        if not path.startswith(MINIO_PREFIX) or not self.client:
            return
        key = self.object_key(path)
        try:
            await self._ensure_bucket()
            await asyncio.to_thread(self.client.remove_object, self.bucket, key)
        except Exception as exc:
            logger.warning("minio_delete_failed", extra={"event": "minio_delete_failed", "key": key, "error": str(exc)})

    async def presigned_url(self, path: str, expires: int = 3600) -> str | None:
        if not path.startswith(MINIO_PREFIX) or not self.client:
            return None
        try:
            await self._ensure_bucket()
            return await asyncio.to_thread(
                self.client.presigned_get_object, self.bucket, self.object_key(path), expires
            )
        except Exception:
            return None
