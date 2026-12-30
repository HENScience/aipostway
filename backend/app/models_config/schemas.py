from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=8, max_length=512)
    protocol: str = Field(default="openai_compatible", pattern="^(openai_compatible|anthropic)$")
    config_json: dict = Field(default_factory=dict)


class ProviderKeyCreate(BaseModel):
    api_key: str = Field(min_length=4, max_length=512)
    weight: int = Field(default=1, ge=1, le=100)


class ProviderKeyOut(BaseModel):
    id: str
    masked_key: str
    weight: int
    status: str
    fail_count: int
    last_used_at: str | None = None


class ModelOut(BaseModel):
    id: str
    provider_id: str
    model_name: str
    display_name: str
    context_length: int
    max_output_tokens: int = 8192
    context_source: str = "default"
    output_source: str = "default"
    input_price_per_1k: float
    output_price_per_1k: float
    is_default: bool
    enabled: bool


class ProviderOut(BaseModel):
    id: str
    name: str
    base_url: str
    protocol: str
    status: str
    keys: list[ProviderKeyOut]
    models: list[ModelOut]


class ModelCreate(BaseModel):
    provider_id: str
    model_name: str = Field(min_length=1, max_length=128)
    display_name: str | None = None
    context_length: int | None = Field(default=None, ge=512)
    max_output_tokens: int | None = Field(default=None, ge=128, le=128000)
    input_price_per_1k: float = Field(default=0.0, ge=0)
    output_price_per_1k: float = Field(default=0.0, ge=0)


class ModelUpdate(BaseModel):
    display_name: str | None = None
    context_length: int | None = Field(default=None, ge=512)
    max_output_tokens: int | None = Field(default=None, ge=128, le=128000)
    input_price_per_1k: float | None = None
    output_price_per_1k: float | None = None
    enabled: bool | None = None
    is_default: bool | None = None


class ModelDetectRequest(BaseModel):
    provider_id: str
    model_name: str = Field(min_length=1, max_length=128)


class ModelDetectOut(BaseModel):
    context_length: int
    max_output_tokens: int
    context_source: str
    output_source: str
