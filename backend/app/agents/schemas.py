from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AgentCreate(BaseModel):
    type: str = Field(pattern="^(general|custom)$")
    name: str = Field(min_length=1, max_length=128)
    description: str = Field(default="", max_length=2000)
    model_name: str = Field(min_length=1, max_length=128)
    system_prompt: str = Field(default="", max_length=8000)
    tool_refs: list[str] = Field(default_factory=list)
    config_json: dict[str, Any] = Field(default_factory=dict)


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    model_name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    system_prompt: str | None = Field(default=None, max_length=8000)
    config_json: dict[str, Any] | None = None


class KnowledgeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=100000)


class KnowledgeUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, max_length=100000)


class AgentResourceCreate(BaseModel):
    resource_type: str = Field(pattern="^(file|db)$")
    name: str = Field(min_length=1, max_length=128)
    uri: str = Field(default="", max_length=512)
    meta_json: dict[str, Any] = Field(default_factory=dict)


class AgentOut(BaseModel):
    id: str
    type: str
    name: str
    description: str
    model_name: str
    system_prompt: str
    tool_refs: list[str]
    config_json: dict[str, Any]
    status: str


class TaskCreate(BaseModel):
    agent_id: str
    input_text: str = Field(min_length=1, max_length=8000)
    session_id: str | None = Field(default=None, max_length=64)
    retry_of_task_id: str | None = Field(default=None, max_length=36)


class SessionCreate(BaseModel):
    title: str = Field(default="新建会话", min_length=1, max_length=128)


class SessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=128)


class SessionOut(BaseModel):
    id: str
    agent_id: str
    title: str
    summary_preview: str = ""
    compressed_task_count: int = 0
    title_auto_named: bool = False
    task_count: int = 0
    last_active_at: str


class StepOut(BaseModel):
    id: str
    step_no: int
    phase: str
    thought: str
    action: str
    observation: str
    tokens: int
    latency_ms: int


class TaskOut(BaseModel):
    id: str
    agent_id: str
    agent_name: str
    session_id: str | None = None
    status: str
    input_text: str
    output_text: str | None
    tokens: int
    latency_ms: int
    error_message: str | None
    created_at: str
