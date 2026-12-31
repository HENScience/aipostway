"""站点配置：全部通过环境变量注入，便于容器化部署。"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AIPostway Site API"
    env: str = "production"
    # 形如 mysql+aiomysql://user:pass@host:3306/db?charset=utf8mb4
    database_url: str = "mysql+aiomysql://aipostway:change-me@mysql:3306/aipostway_site?charset=utf8mb4"
    # 逗号分隔的允许来源；留空表示不启用 CORS（同源部署推荐，Nginx 反代 /api）
    cors_origins: str = ""
    # 管理端查询令牌（GET /api/admin/* 需带 X-Admin-Token）
    admin_token: str = ""
    # 每个 IP 在窗口期内的提交上限（预约 + 订阅 + 埋点共享）
    rate_limit_window_seconds: int = 600
    rate_limit_max_requests: int = 30

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
