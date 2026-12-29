"""向量存储抽象：v1.0 仅定义契约，M5 实现 pgvector 及后续专业向量库替换。"""
from __future__ import annotations

from abc import ABC, abstractmethod


class VectorStore(ABC):
    @abstractmethod
    async def upsert(self, kb_id: str, chunks: list[dict]) -> int:
        """写入片段与向量，返回写入数量。"""

    @abstractmethod
    async def search(self, kb_id: str, query_vector: list[float], top_k: int = 5) -> list[dict]:
        """按余弦相似度检索 top_k 片段。"""


class PgVectorStore(VectorStore):
    """PostgreSQL pgvector 实现占位（M5 里程碑）。"""

    async def upsert(self, kb_id: str, chunks: list[dict]) -> int:
        raise NotImplementedError("知识库向量化将在 M5 里程碑实现")

    async def search(self, kb_id: str, query_vector: list[float], top_k: int = 5) -> list[dict]:
        raise NotImplementedError("知识库检索将在 M5 里程碑实现")


def get_vector_store() -> VectorStore:
    return PgVectorStore()
