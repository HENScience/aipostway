"""模型上下文/输出长度规格探测。

优先级：上游 /models 元数据 > 厂商配置默认值 > 内置常见模型规格 > 系统默认值。
所有值均需在无法获取时回退到可配置默认值，绝不硬编码为唯一标准。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import get_settings

# 常见上游字段命名（OpenAI 兼容 / OpenRouter / vLLM / Anthropic / 模型聚合平台）
CONTEXT_KEYS = (
    "context_length", "context_window", "context_size", "max_context_length",
    "max_context_tokens", "max_model_len", "max_input_tokens", "max_prompt_tokens",
    "max_sequence_length", "max_seq_len", "max_position_embeddings",
)
OUTPUT_KEYS = (
    "max_output_tokens", "max_completion_tokens", "max_tokens", "max_new_tokens",
    "max_generated_tokens", "output_tokens", "max_output_length",
)

# 内置常见公开模型规格（token）；仅收录有明确公开规格的模型，避免臆测专有模型
KNOWN_MODEL_SPECS: dict[str, tuple[int, int]] = {
    # OpenAI
    "gpt-5": (400000, 128000),
    "gpt-4.1": (1047576, 32768),
    "gpt-4o-mini": (128000, 16384),
    "gpt-4o": (128000, 16384),
    "gpt-4-turbo": (128000, 4096),
    "o4-mini": (200000, 100000),
    "o3": (200000, 100000),
    "o1": (200000, 100000),
    # Anthropic
    "claude-sonnet-4": (200000, 64000),
    "claude-opus-4": (200000, 32000),
    "claude-haiku-4": (200000, 64000),
    "claude-3-7-sonnet": (200000, 64000),
    "claude-3-5-sonnet": (200000, 8192),
    "claude-3-5-haiku": (200000, 8192),
    "claude-3-opus": (200000, 4096),
    "claude-3-sonnet": (200000, 4096),
    "claude-3-haiku": (200000, 4096),
    # DeepSeek
    "deepseek-reasoner": (65536, 8192),
    "deepseek-chat": (65536, 8192),
    "deepseek-r1": (65536, 8192),
    "deepseek-v3": (65536, 8192),
    # Qwen
    "qwen3-embedding": (32768, 8192),
    "qwen3": (131072, 32768),
    "qwen2.5": (131072, 32768),
    "qwen-max": (131072, 32768),
    "qwen-plus": (131072, 32768),
    "qwen-turbo": (1000000, 8192),
    # GLM / Kimi / Gemma / Llama / MiniCPM
    "glm-5": (200000, 32768),
    "glm-4.5": (128000, 32768),
    "glm-4": (128000, 8192),
    "kimi-k2": (131072, 32768),
    "moonshot-v1": (128000, 8192),
    "gemma-4": (262144, 8192),
    "gemma-3": (131072, 8192),
    "llama-4": (1048576, 16384),
    "llama-3.3": (131072, 8192),
    "minicpm": (131072, 8192),
    # Mistral
    "mistral-large": (128000, 8192),
    "mixtral": (32768, 8192),
}

SOURCE_UPSTREAM = "upstream"
SOURCE_PRESET = "preset"
SOURCE_DEFAULT = "default"
SOURCE_MANUAL = "manual"


@dataclass(frozen=True)
class ModelSpec:
    context_length: int
    max_output_tokens: int
    context_source: str = SOURCE_DEFAULT
    output_source: str = SOURCE_DEFAULT


def _positive_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = int(float(value))
    except (TypeError, ValueError):
        return None
    if num <= 0 or num > 10_000_000:
        return None
    return num


def _find_int(obj: Any, keys: tuple[str, ...], depth: int = 0) -> int | None:
    if not isinstance(obj, dict) or depth > 2:
        return None
    for key in keys:
        if key in obj:
            parsed = _positive_int(obj[key])
            if parsed is not None:
                return parsed
    for value in obj.values():
        if isinstance(value, dict):
            found = _find_int(value, keys, depth + 1)
            if found is not None:
                return found
    return None


def upstream_spec(item: dict | None) -> tuple[int | None, int | None]:
    """从 /models 的单条模型元数据中解析上下文与最大输出长度。"""
    if not isinstance(item, dict):
        return None, None
    return _find_int(item, CONTEXT_KEYS), _find_int(item, OUTPUT_KEYS)


def preset_spec(model_name: str) -> tuple[int | None, int | None]:
    """按模型标识匹配内置规格表（精确匹配优先，其次最长前缀匹配）。"""
    key = model_name.strip().lower().replace("_", "-")
    if key in KNOWN_MODEL_SPECS:
        return KNOWN_MODEL_SPECS[key]
    best_prefix_len = 0
    best_spec: tuple[int, int] | None = None
    for prefix, spec in KNOWN_MODEL_SPECS.items():
        if key.startswith(prefix + "-") and len(prefix) > best_prefix_len:
            best_prefix_len, best_spec = len(prefix), spec
    return best_spec or (None, None)


def resolve_model_spec(
    model_name: str,
    upstream_item: dict | None = None,
    provider_config: dict | None = None,
) -> ModelSpec:
    """确定模型的实际上下文长度与最大输出长度及各自来源。"""
    s = get_settings()
    default_ctx = max(512, s.default_context_length)
    default_out = max(128, s.default_max_output_tokens)
    cfg = provider_config if isinstance(provider_config, dict) else {}

    up_ctx, up_out = upstream_spec(upstream_item)
    pre_ctx, pre_out = preset_spec(model_name)

    cfg_ctx = _positive_int(cfg.get("context_length"))
    cfg_out = _positive_int(cfg.get("max_output_tokens"))

    # 上下文长度：上游 > 厂商配置 > 内置规格 > 系统默认
    if up_ctx is not None:
        ctx, ctx_source = up_ctx, SOURCE_UPSTREAM
    elif cfg_ctx is not None:
        ctx, ctx_source = cfg_ctx, SOURCE_PRESET
    elif pre_ctx is not None:
        ctx, ctx_source = pre_ctx, SOURCE_PRESET
    else:
        ctx, ctx_source = default_ctx, SOURCE_DEFAULT

    # 最大输出长度：上游 > 厂商配置 > 内置规格 > 系统默认（且不超过上下文长度）
    if up_out is not None:
        out, out_source = up_out, SOURCE_UPSTREAM
        if up_ctx is None and ctx == default_ctx and out > ctx:
            ctx = out
            ctx_source = SOURCE_DEFAULT
    elif cfg_out is not None:
        out, out_source = cfg_out, SOURCE_PRESET
    elif pre_out is not None:
        out, out_source = pre_out, SOURCE_PRESET
    else:
        out, out_source = default_out, SOURCE_DEFAULT

    if out > ctx:
        out = max(128, ctx)
        out_source = SOURCE_DEFAULT if out_source == SOURCE_UPSTREAM else out_source
    return ModelSpec(
        context_length=ctx,
        max_output_tokens=max(128, out),
        context_source=ctx_source,
        output_source=out_source,
    )
