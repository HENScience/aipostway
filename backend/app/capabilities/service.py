from __future__ import annotations

import httpx

from app.capabilities.repository import CapabilitiesRepository
from app.core.errors import ForbiddenError, NotFoundError, UpstreamError
from app.models import McpServer, Skill
from app.models_config.service import validate_endpoint
from app.shared.deps import Principal


class CapabilitiesService:
    def __init__(self, repo: CapabilitiesRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal, perm: str) -> None:
        if not principal.has(perm):
            raise ForbiddenError()

    async def list_mcp(self, principal: Principal) -> list[McpServer]:
        self._check(principal, "capability:read")
        return await self.repo.list_mcp()

    async def create_mcp(self, body, principal: Principal) -> McpServer:
        self._check(principal, "capability:manage")
        if body.endpoint.startswith("http"):
            validate_endpoint(body.endpoint, allow_private=True)
        obj = McpServer(
            org_id=principal.org_id,
            name=body.name,
            transport=body.transport,
            endpoint=body.endpoint,
            tools_json=body.tools_json,
            status="online",
        )
        await self.repo.save(obj)
        return obj

    async def fetch_tools(self, mcp_id: str, principal: Principal) -> list[dict]:
        self._check(principal, "capability:manage")
        obj = await self.repo.get_mcp(mcp_id)
        if not obj:
            raise NotFoundError("MCP Server 不存在")
        if obj.endpoint.startswith("http"):
            try:
                async with httpx.AsyncClient(timeout=15) as client:
                    resp = await client.post(
                        obj.endpoint,
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                        headers={"Accept": "application/json, text/event-stream"},
                    )
                if resp.status_code < 400:
                    data = resp.json()
                    obj.tools_json = data.get("result", {}).get("tools", [])
                    obj.status = "online"
            except httpx.HTTPError:
                obj.status = "offline"
                raise UpstreamError("无法连接 MCP Server 拉取工具列表")
        await self.repo.db.commit()
        return obj.tools_json

    async def list_skills(self, principal: Principal) -> list[Skill]:
        self._check(principal, "capability:read")
        return await self.repo.list_skills()

    async def create_skill(self, body, principal: Principal) -> Skill:
        self._check(principal, "capability:manage")
        obj = Skill(
            org_id=principal.org_id,
            name=body.name,
            version=body.version,
            description=body.description,
            schema_json=body.spec_json,
        )
        await self.repo.save(obj)
        return obj
