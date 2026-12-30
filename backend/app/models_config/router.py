from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models_config.repository import ModelsRepository
from app.models_config.schemas import (
    ModelCreate, ModelDetectOut, ModelDetectRequest, ModelOut, ModelUpdate,
    ProviderCreate, ProviderKeyCreate, ProviderOut,
)
from app.models_config.service import ModelsService
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/providers", tags=["模型配置"])


def _svc(db: AsyncSession) -> ModelsService:
    return ModelsService(ModelsRepository(db))


@router.get("", response_model=list[ProviderOut])
async def list_providers(p: Principal = Depends(require_permission("model:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_providers(p)


@router.post("", status_code=201)
async def create_provider(body: ProviderCreate, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    provider = await _svc(db).create_provider(body, p)
    return {"id": provider.id, "name": provider.name, "base_url": provider.base_url, "protocol": provider.protocol, "status": provider.status}


@router.post("/{provider_id}/keys", status_code=201)
async def add_key(provider_id: str, body: ProviderKeyCreate, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    key = await _svc(db).add_key(provider_id, body, p)
    return {"id": key.id, "masked_key": key.masked_key, "weight": key.weight, "status": key.status}


@router.patch("/keys/{key_id}/status")
async def set_key_status(key_id: str, status: str, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    await _svc(db).set_key_status(key_id, status, p)
    return {"message": "密钥状态已更新"}


@router.delete("/keys/{key_id}")
async def delete_key(key_id: str, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_key(key_id, p)
    return {"message": "密钥已删除"}


@router.post("/{provider_id}/sync-models", response_model=list[ModelOut])
async def sync_models(provider_id: str, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).sync_models(provider_id, p)


@router.post("/{provider_id}/test")
async def test_provider(provider_id: str, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).test_provider(provider_id, p)


@router.post("/models/detect", response_model=ModelDetectOut)
async def detect_model_spec(body: ModelDetectRequest, p: Principal = Depends(require_permission("model:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).detect_model_spec(body, p)


@router.post("/models", response_model=ModelOut, status_code=201)
async def create_model(body: ModelCreate, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_model(body, p)


@router.patch("/models/{model_id}", response_model=ModelOut)
async def update_model(model_id: str, body: ModelUpdate, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).update_model(model_id, body, p)


@router.delete("/models/{model_id}")
async def delete_model(model_id: str, p: Principal = Depends(require_permission("model:configure")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_model(model_id, p)
    return {"message": "模型已删除"}
