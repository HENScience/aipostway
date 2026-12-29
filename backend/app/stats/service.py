from __future__ import annotations

from app.core.errors import ForbiddenError
from app.shared.deps import Principal
from app.stats.repository import StatsRepository


class StatsService:
    def __init__(self, repo: StatsRepository) -> None:
        self.repo = repo

    async def overview(self, principal: Principal) -> dict:
        if not principal.has("stats:read"):
            raise ForbiddenError()
        calls = await self.repo.call_stats()
        agents = await self.repo.agent_stats()
        models = await self.repo.by_model()
        total = sum(m["requests"] for m in models) or 1
        return {
            "kpis": {
                "requests": calls["requests"],
                "tokens": calls["tokens"],
                "cost_cny": round(calls["cost_cny"], 4),
                "avg_latency_ms": round(calls["avg_latency_ms"], 1),
                "agent_tasks": agents["total"],
                "agent_success_rate": agents["success_rate"],
            },
            "model_share": [
                {**m, "share": round(m["requests"] / total * 100, 1)} for m in models
            ],
            "app_stats": await self.repo.by_app(),
        }
