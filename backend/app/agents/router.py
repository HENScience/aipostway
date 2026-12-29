from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.repository import AgentsRepository
from app.agents.schemas import AgentCreate, AgentOut, AgentResourceCreate, TaskCreate
from app.agents.service import AgentsService
from app.core.database import get_db
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/agents", tags=["Agents"])


def _svc(db: AsyncSession) -> AgentsService:
    return AgentsService(AgentsRepository(db))


@router.get("", response_model=list[AgentOut])
async def list_agents(
    type: str | None = None,
    p: Principal = Depends(require_permission("agent:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _svc(db).list_agents(p, type)


@router.post("", response_model=AgentOut, status_code=201)
async def create_agent(body: AgentCreate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_agent(body, p)


@router.post("/{agent_id}/resources", status_code=201)
async def add_resource(agent_id: str, body: AgentResourceCreate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    res = await _svc(db).add_resource(agent_id, body, p)
    return {"id": res.id, "resource_type": res.resource_type, "name": res.name, "uri": res.uri}


@router.get("/{agent_id}/resources")
async def list_resources(agent_id: str, p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_resources(agent_id, p)


@router.post("/tasks", status_code=202)
async def create_task(body: TaskCreate, p: Principal = Depends(require_permission("agent:run")), db: AsyncSession = Depends(get_db)):
    task = await _svc(db).create_task(body.agent_id, body.input_text, p)
    return {"id": task.id, "status": task.status, "agent_id": task.agent_id}
