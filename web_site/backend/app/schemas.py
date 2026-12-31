"""Pydantic 请求 / 响应模型。"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class LeadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    email: EmailStr
    company: str = Field(min_length=1, max_length=128)
    role: str = Field(default="", max_length=64)
    phone: str = Field(default="", max_length=32)
    plan: str = Field(default="", max_length=64)
    message: str = Field(default="", max_length=2000)
    source_page: str = Field(default="", max_length=64)

    @field_validator("name", "company", "role", "phone", "plan", "message", "source_page")
    @classmethod
    def _strip(cls, v: str) -> str:
        return (v or "").strip()


class LeadCreated(BaseModel):
    id: int
    message: str


class SubscribeIn(BaseModel):
    email: EmailStr


class SubscribeOut(BaseModel):
    subscribed: bool
    message: str


class TrackIn(BaseModel):
    path: str = Field(min_length=1, max_length=128)
    referrer: str = Field(default="", max_length=255)


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    tagline: str
    price: str
    price_unit: str
    highlight: bool
    badge: str
    features: list[Any]
    cta_label: str
    cta_action: str


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    company: str
    role: str
    phone: str
    plan: str
    message: str
    source_page: str
    status: str
    created_at: datetime


class AdminStats(BaseModel):
    leads: int
    new_leads: int
    subscribers: int
    page_views: int
    page_views_7d: int
    top_pages: list[dict[str, Any]]
    leads_7d: list[dict[str, Any]]


StatusLiteral = Literal["new", "contacted", "closed"]
