from __future__ import annotations

from pathlib import Path

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.knowledge.repository import KnowledgeRepository
from app.knowledge.vector_store import get_vector_store
from app.models import KnowledgeBase, KnowledgeDocument
from app.shared.deps import Principal

ALLOWED_EXT = {".pdf", ".doc", ".docx", ".md", ".txt", ".csv", ".xlsx", ".json"}


class KnowledgeService:
    def __init__(self, repo: KnowledgeRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal, perm: str) -> None:
        if not principal.has(perm):
            raise ForbiddenError()

    async def list_bases(self, principal: Principal) -> list[KnowledgeBase]:
        self._check(principal, "knowledge:read")
        return await self.repo.list_bases()

    async def create_base(self, body, principal: Principal) -> KnowledgeBase:
        self._check(principal, "knowledge:manage")
        obj = KnowledgeBase(
            org_id=principal.org_id,
            name=body.name,
            description=body.description,
            embedding_model_id=body.embedding_model_id,
        )
        await self.repo.save(obj)
        return obj

    async def list_documents(self, kb_id: str, principal: Principal) -> list[KnowledgeDocument]:
        self._check(principal, "knowledge:read")
        if not await self.repo.get_base(kb_id):
            raise NotFoundError("知识库不存在")
        return await self.repo.list_documents(kb_id)

    async def upload_document(self, kb_id: str, file: UploadFile, principal: Principal) -> KnowledgeDocument:
        """v1.0：仅登记元数据并保存原始文件，不执行解析/向量化。"""
        self._check(principal, "knowledge:manage")
        if not await self.repo.get_base(kb_id):
            raise NotFoundError("知识库不存在")
        name = file.filename or "unnamed"
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED_EXT:
            raise ValidationError("不支持的文件类型")
        raw = await file.read(20 * 1024 * 1024)
        target = Path(get_settings().storage_dir) / "knowledge" / kb_id
        target.mkdir(parents=True, exist_ok=True)
        safe_name = Path(name).name
        (target / safe_name).write_bytes(raw)
        doc = KnowledgeDocument(
            kb_id=kb_id,
            file_name=safe_name,
            file_path=str(target / safe_name),
            file_size=len(raw),
            parse_status="uploaded",
        )
        await self.repo.save(doc)
        get_vector_store()  # 明确依赖抽象，后续替换实现不改本服务
        return doc
