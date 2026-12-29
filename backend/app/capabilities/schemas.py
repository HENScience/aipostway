from __future__ import annotations

from pydantic import BaseModel, Field


class McpCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    transport: str = Field(default="streamable HTTP", max_length=48)
    endpoint: str = Field(min_length=3, max_length=512)
    tools_json: list[dict] = Field(default_factory=list)


class SkillCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    version: str = Field(default="1.0.0", max_length=32)
    description: str = Field(default="", max_length=2000)
    spec_json: dict = Field(default_factory=dict)
