from __future__ import annotations

from pydantic import BaseModel, Field


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    embedding_model_id: str | None = None


class KnowledgeDocumentOut(BaseModel):
    id: str
    kb_id: str
    file_name: str
    file_size: int
    parse_status: str
    chunk_count: int
