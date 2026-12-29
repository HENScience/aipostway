from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.capabilities.repository import CapabilitiesRepository
from app.capabilities.schemas import McpCreate, SkillCreate
from app.capabilities.service import CapabilitiesService
from app.core.database import get_db
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/capabilities", tags=["MCP 与 Skill"])


def _svc(db: AsyncSession) -> CapabilitiesService:
    return CapabilitiesService(CapabilitiesRepository(db))


@router.get("/mcp-servers")
async def list_mcp(p: Principal = Depends(require_permission("capability:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_mcp(p)


@router.post("/mcp-servers", status_code=201)
async def create_mcp(body: McpCreate, p: Principal = Depends(require_permission("capability:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_mcp(body, p)


@router.post("/mcp-servers/{mcp_id}/fetch-tools")
async def fetch_tools(mcp_id: str, p: Principal = Depends(require_permission("capability:manage")), db: AsyncSession = Depends(get_db)):
    return {"tools": await _svc(db).fetch_tools(mcp_id, p)}


@router.get("/skills")
async def list_skills(p: Principal = Depends(require_permission("capability:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_skills(p)


@router.post("/skills", status_code=201)
async def create_skill(body: SkillCreate, p: Principal = Depends(require_permission("capability:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_skill(body, p)
