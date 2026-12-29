from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.knowledge.repository import KnowledgeRepository
from app.knowledge.schemas import KnowledgeBaseCreate
from app.knowledge.service import KnowledgeService
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/knowledge", tags=["企业知识库"])


def _svc(db: AsyncSession) -> KnowledgeService:
    return KnowledgeService(KnowledgeRepository(db))


@router.get("/pipeline-status")
async def pipeline_status(p: Principal = Depends(require_permission("knowledge:read"))):
    return {
        "stage": "page_skeleton",
        "message": "解析、关键词/实体/事件抽取、Embedding 与向量入库将在后续里程碑实现",
        "steps": ["解析", "分块", "关键词/实体/事件抽取", "Embedding", "pgvector 入库"],
    }


@router.get("/bases")
async def list_bases(p: Principal = Depends(require_permission("knowledge:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_bases(p)


@router.post("/bases", status_code=201)
async def create_base(body: KnowledgeBaseCreate, p: Principal = Depends(require_permission("knowledge:manage")), db: AsyncSession = Depends(get_db)):
    obj = await _svc(db).create_base(body, p)
    return {"id": obj.id, "name": obj.name, "description": obj.description, "status": obj.status}


@router.get("/bases/{kb_id}/documents")
async def list_documents(kb_id: str, p: Principal = Depends(require_permission("knowledge:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_documents(kb_id, p)


@router.post("/bases/{kb_id}/documents", status_code=201)
async def upload_document(kb_id: str, file: UploadFile = File(...), p: Principal = Depends(require_permission("knowledge:manage")), db: AsyncSession = Depends(get_db)):
    doc = await _svc(db).upload_document(kb_id, file, p)
    return {"id": doc.id, "file_name": doc.file_name, "file_size": doc.file_size, "parse_status": doc.parse_status}
