"""集中配置与启动校验：所有配置来自环境变量，禁止硬编码密钥。"""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "dev-only-change-this-jwt-secret"
DEFAULT_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False,
        populate_by_name=True,
    )

    app_name: str = "AIPostway"
    env: Literal["local", "development", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    host: str = "0.0.0.0"
    port: int = 8000
    workers: int = 4

    db_dialect: Literal["postgresql", "mysql", "sqlite"] = "postgresql"
    database_url: str | None = None
    db_host: str = "postgres"
    db_port: int = 5432
    db_user: str = "aipostway"
    db_password: str = "change-me"
    db_name: str = "aipostway"

    redis_url: str = "redis://redis:6379/0"
    redis_memory: bool = False

    # 上传的 Excel/CSV 数据文件统一导入 ClickHouse 供只读查询
    clickhouse_host: str = "clickhouse"
    clickhouse_port: int = 8123
    clickhouse_db: str = "aipostway_data"
    clickhouse_user: str = "aipostway"
    clickhouse_password: str = "change-me"

    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7

    # Fernet key: 32 bytes urlsafe base64. 生产环境必须替换。
    secret_key: str = Field(default=DEFAULT_FERNET_KEY, alias="AIPOSTWAY_SECRET_KEY")

    cors_origins: str = "http://localhost:8080,http://127.0.0.1:8080"
    storage_dir: str = "./storage"
    minio_enabled: bool = True
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "aipostway-reports"
    minio_secure: bool = False
    rate_limit_rpm: int = 600
    agent_max_steps: int = 8
    upstream_timeout_seconds: int = 120
    # 上游与模型规格表均无法获取长度时的兜底值
    default_context_length: int = 8192
    default_max_output_tokens: int = 8192

    bootstrap_admin_email: str = "admin@aipostway.com"
    bootstrap_admin_password: str = "Admin@123456"

    @field_validator("cors_origins")
    @classmethod
    def _check_origins(cls, v: str) -> str:
        if "*" in v and v.strip() == "*":
            raise ValueError("生产禁止通配符 CORS 来源")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        if self.db_dialect == "postgresql":
            return (
                f"postgresql+asyncpg://{self.db_user}:{self.db_password}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
        if self.db_dialect == "mysql":
            return (
                f"mysql+aiomysql://{self.db_user}:{self.db_password}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
        return "sqlite+aiosqlite:///./aipostway_local.db"

    def validate(self) -> None:
        if self.env == "production":
            if self.jwt_secret == DEFAULT_JWT_SECRET or self.secret_key == DEFAULT_FERNET_KEY:
                raise RuntimeError("生产环境必须配置 JWT_SECRET 与 AIPOSTWAY_SECRET_KEY")
            if self.db_dialect == "sqlite" or self.redis_memory:
                raise RuntimeError("生产环境必须使用 PostgreSQL/MySQL 与外部 Redis")
        try:
            Fernet(self.secret_key.encode())
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("AIPOSTWAY_SECRET_KEY 不是合法的 Fernet 密钥") from exc
        if self.access_token_ttl_minutes <= 0 or self.refresh_token_ttl_days <= 0:
            raise RuntimeError("令牌有效期必须为正数")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.validate()
    return s
