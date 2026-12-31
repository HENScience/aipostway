from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

API_KEY_SCOPES = frozenset({
    "gateway:call", "agent:read", "agent:run", "agent:create",
    "audit:read", "stats:read", "model:read", "model:configure",
    "capability:read", "capability:manage", "knowledge:read", "knowledge:manage",
    "apikey:manage", "admin:manage",
})


class OrgCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=64)
    token_quota_daily: int = Field(default=1_000_000, ge=1000)


class OrgOut(BaseModel):
    id: str
    name: str
    code: str
    status: str
    token_quota_daily: int


class UserCreate(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=8, max_length=128)
    org_id: str
    role_code: str = "analyst"


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    status: str
    org_id: str
    role_code: str


class OrgUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    code: str | None = Field(default=None, min_length=1, max_length=64)
    status: Literal["active", "disabled"] | None = None
    token_quota_daily: int | None = Field(default=None, ge=1000)


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    email: EmailStr | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    status: Literal["active", "disabled"] | None = None
    org_id: str | None = None
    role_code: str | None = None


class RoleCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    permissions: list[str] | None = None


class RoleOut(BaseModel):
    id: str
    code: str
    name: str
    permissions: list[str]
    builtin: bool


class GrantCreate(BaseModel):
    resource_type: str
    resource_id: str
    principal_type: Literal["org", "role", "user"]
    principal_id: str
    level: Literal["use", "edit", "admin"] = "use"


class GrantUpdate(BaseModel):
    resource_type: str | None = None
    resource_id: str | None = None
    principal_type: Literal["org", "role", "user"] | None = None
    principal_id: str | None = None
    level: Literal["use", "edit", "admin"] | None = None


class GrantOut(GrantCreate):
    id: str
    org_id: str


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    scopes: list[str] = Field(default_factory=lambda: ["gateway:call", "agent:run"])
    quota_daily: int = Field(default=100_000, ge=1000)
    expires_in_days: int | None = Field(default=90, ge=1, le=3650)

    @field_validator("scopes")
    @classmethod
    def _validate_scopes(cls, v: list[str]) -> list[str]:
        unknown = sorted(set(v) - API_KEY_SCOPES)
        if unknown:
            raise ValueError(f"未知授权范围：{', '.join(unknown)}")
        return sorted(set(v))


class ApiKeyOut(BaseModel):
    id: str
    name: str
    prefix: str
    scopes: list[str]
    quota_daily: int
    status: str
    expires_at: datetime | None
    raw_key: str | None = None
