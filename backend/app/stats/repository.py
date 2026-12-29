from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentTask, GatewayCallLog


class StatsRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def call_stats(self) -> dict:
        row = (
            await self.db.execute(
                select(
                    func.count(GatewayCallLog.id),
                    func.coalesce(func.sum(GatewayCallLog.total_tokens), 0),
                    func.coalesce(func.sum(GatewayCallLog.cost_cny), 0.0),
                    func.coalesce(func.avg(GatewayCallLog.latency_ms), 0.0),
                )
            )
        ).one()
        return {"requests": int(row[0] or 0), "tokens": int(row[1] or 0), "cost_cny": float(row[2] or 0), "avg_latency_ms": float(row[3] or 0)}

    async def by_model(self) -> list[dict]:
        rows = (
            await self.db.execute(
                select(GatewayCallLog.model_name, func.count(GatewayCallLog.id), func.sum(GatewayCallLog.total_tokens))
                .group_by(GatewayCallLog.model_name)
                .order_by(func.count(GatewayCallLog.id).desc())
                .limit(10)
            )
        ).all()
        return [{"model_name": r[0], "requests": int(r[1]), "tokens": int(r[2] or 0)} for r in rows]

    async def by_app(self) -> list[dict]:
        rows = (
            await self.db.execute(
                select(
                    GatewayCallLog.app_id,
                    func.count(GatewayCallLog.id),
                    func.sum(GatewayCallLog.total_tokens),
                    func.coalesce(func.avg(GatewayCallLog.latency_ms), 0.0),
                )
                .group_by(GatewayCallLog.app_id)
                .order_by(func.count(GatewayCallLog.id).desc())
                .limit(10)
            )
        ).all()
        return [
            {"app_id": r[0] or "default", "requests": int(r[1]), "tokens": int(r[2] or 0), "avg_latency_ms": round(float(r[3] or 0), 1)}
            for r in rows
        ]

    async def agent_stats(self) -> dict:
        total = (await self.db.execute(select(func.count(AgentTask.id)))).scalar() or 0
        succeeded = (await self.db.execute(select(func.count(AgentTask.id)).where(AgentTask.status == "succeeded"))).scalar() or 0
        return {"total": int(total), "succeeded": int(succeeded), "success_rate": round(succeeded / total * 100, 1) if total else 0.0}
