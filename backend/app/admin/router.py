from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.repository import AdminRepository
from app.admin.schemas import (
    ApiKeyCreate, ApiKeyOut, GrantCreate, GrantOut, GrantUpdate, OrgCreate, OrgOut,
    OrgUpdate, RoleCreate, RoleOut, RoleUpdate, UserCreate, UserOut, UserUpdate,
)
from app.admin.service import AdminService
from app.core.database import get_db
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/admin", tags=["组织与权限"])


def _svc(db: AsyncSession) -> AdminService:
    return AdminService(AdminRepository(db))


@router.get("/orgs", response_model=list[OrgOut])
async def list_orgs(p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_orgs(p)


@router.post("/orgs", response_model=OrgOut, status_code=201)
async def create_org(body: OrgCreate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_org(body, p)


@router.get("/users", response_model=list[UserOut])
async def list_users(p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_users(p)


@router.post("/users", response_model=UserOut, status_code=201)
async def create_user(body: UserCreate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    user, role = await _svc(db).create_user(body, p)
    return {"id": user.id, "email": user.email, "display_name": user.display_name,
            "status": user.status, "org_id": body.org_id, "role_code": role}


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(p: Principal = Depends(require_permission("model:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_roles(p)


@router.post("/roles", response_model=RoleOut, status_code=201)
async def create_role(body: RoleCreate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_role(body, p)


@router.get("/grants", response_model=list[GrantOut])
async def list_grants(p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_grants(p)


@router.post("/grants", response_model=GrantOut, status_code=201)
async def create_grant(body: GrantCreate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_grant(body, p)


@router.patch("/orgs/{org_id}", response_model=OrgOut)
async def update_org(org_id: str, body: OrgUpdate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).update_org(org_id, body, p)


@router.delete("/orgs/{org_id}")
async def delete_org(org_id: str, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_org(org_id, p)
    return {"message": "组织已删除"}


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: str, body: UserUpdate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).update_user(user_id, body, p)


@router.delete("/users/{user_id}")
async def delete_user(user_id: str, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_user(user_id, p)
    return {"message": "用户已删除"}


@router.patch("/roles/{role_id}", response_model=RoleOut)
async def update_role(role_id: str, body: RoleUpdate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).update_role(role_id, body, p)


@router.delete("/roles/{role_id}")
async def delete_role(role_id: str, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_role(role_id, p)
    return {"message": "角色已删除"}


@router.patch("/grants/{grant_id}", response_model=GrantOut)
async def update_grant(grant_id: str, body: GrantUpdate, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).update_grant(grant_id, body, p)


@router.delete("/grants/{grant_id}")
async def delete_grant(grant_id: str, p: Principal = Depends(require_permission("admin:manage")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_grant(grant_id, p)
    return {"message": "资源授权已删除"}


@router.get("/api-keys", response_model=list[ApiKeyOut])
async def list_api_keys(p: Principal = Depends(require_permission("apikey:manage")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_api_keys(p)


@router.post("/api-keys", response_model=ApiKeyOut, status_code=201)
async def create_api_key(body: ApiKeyCreate, p: Principal = Depends(require_permission("apikey:manage")), db: AsyncSession = Depends(get_db)):
    key = await _svc(db).create_api_key(body, p)
    return ApiKeyOut(
        id=key.id, name=key.name, prefix=key.prefix, scopes=key.scopes,
        quota_daily=key.quota_daily, status=key.status, expires_at=key.expires_at,
        raw_key=getattr(key, "raw_key", None),
    )


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(key_id: str, p: Principal = Depends(require_permission("apikey:manage")), db: AsyncSession = Depends(get_db)):
    await _svc(db).revoke_api_key(key_id, p)
    return {"message": "API Key 已吊销"}
