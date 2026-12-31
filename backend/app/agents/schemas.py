from __future__ import annotations

from typing import Any, Literal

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
    knowledge_type: Literal["business", "template"] = "business"


class KnowledgeUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    content: str | None = Field(default=None, max_length=100000)
    knowledge_type: Literal["business", "template"] | None = None


class AgentResourceCreate(BaseModel):
    resource_type: str = Field(pattern="^(file|db)$")
    name: str = Field(min_length=1, max_length=128)
    uri: str = Field(default="", max_length=512)
    meta_json: dict[str, Any] = Field(default_factory=dict)


DB_TYPES = ("clickhouse", "postgresql", "mysql", "oracle", "hana", "hive", "sqlserver", "sqlite", "file")


class DataSourceConfig(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    db_type: Literal["clickhouse", "postgresql", "mysql", "oracle", "hana", "hive", "sqlserver", "sqlite", "file"]
    host: str | None = None
    port: int | None = None
    database: str | None = None
    username: str | None = None
    password: str | None = None
    auth: str | None = Field(default=None, max_length=32)
    file_path: str | None = None
    source_id: str | None = None


class DataSourceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    db_type: Literal["clickhouse", "postgresql", "mysql", "oracle", "hana", "hive", "sqlserver", "sqlite", "file"] | None = None
    host: str | None = None
    port: int | None = None
    database: str | None = None
    username: str | None = None
    password: str | None = None
    auth: str | None = Field(default=None, max_length=32)
    file_path: str | None = None


class HiveImportTableIn(BaseModel):
    model_config = {"populate_by_name": True}

    schema_name: str = Field(default="", alias="schema")
    name: str = Field(min_length=1, max_length=128)
    partition_column: str | None = Field(default=None, max_length=128)
    partition_from: str | None = Field(default=None, max_length=64)
    partition_to: str | None = Field(default=None, max_length=64)
    partition_values: list[str] = Field(default_factory=list, max_length=500)


class HiveImportIn(BaseModel):
    tables: list[HiveImportTableIn] = Field(min_length=1, max_length=20)
    # 数据保留策略：最近 N 个分区（0=不按数量清理）；可叠加保留分区范围 [from, to]
    retention_count: int = Field(default=0, ge=0, le=100000)
    retention_from: str | None = Field(default=None, max_length=64)
    retention_to: str | None = Field(default=None, max_length=64)


class TableRef(BaseModel):
    model_config = {"populate_by_name": True}

    schema_name: str = Field(default="", alias="schema")
    name: str = Field(min_length=1, max_length=128)


class TableLoadIn(BaseModel):
    tables: list[TableRef] = Field(default_factory=list, max_length=50)
    description: str | None = Field(default=None, max_length=500)


class FieldMetaIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    label_zh: str = Field(default="", max_length=128)
    description: str = Field(default="", max_length=500)


class FieldUpdateIn(BaseModel):
    fields: list[FieldMetaIn] = Field(min_length=1, max_length=300)


class ResourceSettingsUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None


class QueryCondition(BaseModel):
    field: str = Field(min_length=1, max_length=128)
    op: Literal["eq", "neq", "gt", "gte", "lt", "lte", "like"]
    value: Any


class ResourcePreviewIn(BaseModel):
    conditions: list[QueryCondition] = Field(default_factory=list, max_length=10)
    page: int = Field(default=1, ge=1, le=100)
    page_size: int = Field(default=50, ge=1, le=100)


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
    # 输入框指定的 MCP Server：不写入 Agent 配置，仅对本任务生效；不传/空列表则不注入任何 MCP 工具
    mcp_server_ids: list[str] = Field(default_factory=list, max_length=8)
    # 本轮输入框上传的附件（先经 /agents/attachments 上传获得 id）
    attachments: list[str] = Field(default_factory=list, max_length=6)
    # 本轮输入框临时引用的 Skill
    skill_ids: list[str] = Field(default_factory=list, max_length=6)


class TaskAppend(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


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
