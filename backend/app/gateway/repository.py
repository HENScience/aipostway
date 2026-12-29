from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import GatewayCallLog, ProviderKey


class GatewayRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def save_log(self, log: GatewayCallLog) -> None:
        self.db.add(log)
        await self.db.commit()

    async def list_logs(self, limit: int = 50, model_name: str | None = None) -> list[GatewayCallLog]:
        stmt = select(GatewayCallLog).order_by(desc(GatewayCallLog.created_at)).limit(limit)
        if model_name:
            stmt = stmt.where(GatewayCallLog.model_name == model_name)
        return list((await self.db.execute(stmt)).scalars().all())

    async def mark_key_result(self, key_id: str, ok: bool, error_code: str | None = None) -> None:
        key = await self.db.get(ProviderKey, key_id)
        if not key:
            return
        key.last_used_at = datetime.now(timezone.utc)
        if ok:
            key.fail_count = 0
        else:
            key.fail_count += 1
            key.last_error = error_code
            if error_code in ("MODEL_KEY_INVALID", "401", "403"):
                key.status = "disabled"
            elif error_code in ("429", "UPSTREAM_ERROR", "TIMEOUT"):
                key.status = "cooling"
                from datetime import timedelta
                key.cooling_until = datetime.now(timezone.utc) + timedelta(minutes=min(2 ** key.fail_count, 30))
        await self.db.commit()
