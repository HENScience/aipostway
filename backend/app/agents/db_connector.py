"""外部数据源的统一入口：配置校验 + 方言路由，具体连接/目录/查询由 sql_dialects 实现。

安全约束：
- 凭据仅存于加密字段，不进入模型上下文或日志；
- 库表浏览与查询均受超时、行数与白名单限制；
- 所有 SQL 执行经过只读闸门与连接级只读；
- 阻断云元数据地址，SQLite / 本地文件路径限制在平台存储目录内。
"""
from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Any

from app.agents.sql_dialects import (
    DEFAULT_ROWS,
    DIALECT_REGISTRY,
    DIALECT_SPECS,
    MAX_ROWS,
    MAX_TABLES,
    QUERY_TIMEOUT,
    BaseSqlDialect,
    _assert_readonly,
    connect_dialect,
    extract_table_refs,
    import_rows_to_clickhouse,
    validate_sql_references,
)
from app.core.config import get_settings
from app.core.errors import ValidationError

_BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal", "100.100.100.200"}


def normalize_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """规范化并校验数据源连接参数。"""
    db_type = str(cfg.get("db_type") or "").strip().lower()
    dialect_cls = DIALECT_REGISTRY.get(db_type)
    if dialect_cls is None and db_type != "hive":
        raise ValidationError(
            "仅支持 ClickHouse、PostgreSQL、MySQL、Oracle、SAP HANA、Hive、SQL Server、SQLite 与本地文件数据源"
        )
    if db_type == "hive":
        default_port = 10000
    else:
        default_port = dialect_cls.default_port if dialect_cls else None
    out: dict[str, Any] = {
        "db_type": db_type,
        "host": str(cfg.get("host") or "").strip()[:255] or None,
        "port": cfg.get("port"),
        "database": str(cfg.get("database") or "").strip()[:128] or None,
        "username": str(cfg.get("username") or "").strip()[:128] or None,
        "password": cfg.get("password") or "",
        "file_path": str(cfg.get("file_path") or "").strip()[:512] or None,
        "auth": str(cfg.get("auth") or "").strip().upper() or None,
    }
    if out["port"] not in (None, ""):
        try:
            out["port"] = int(out["port"])
        except (TypeError, ValueError) as exc:
            raise ValidationError("端口必须是 1~65535 的整数") from exc
        if not 1 <= out["port"] <= 65535:
            raise ValidationError("端口必须是 1~65535 的整数")
    else:
        out["port"] = default_port

    if db_type in ("sqlite", "file"):
        if not out["file_path"]:
            raise ValidationError("本地文件数据源需要指定平台存储目录内的文件路径")
        root = Path(get_settings().storage_dir).resolve()
        candidate = Path(out["file_path"])
        if not candidate.is_absolute():
            candidate = root / candidate
        target = candidate.resolve()
        if not target.is_relative_to(root):
            raise ValidationError("本地文件必须位于平台存储目录内（如 /app/storage/demo.db）")
        out["file_path"] = str(target)
        return out

    if not out["host"] or any(ch in out["host"] for ch in (" ", "/", "\\", "@", "?", "#")):
        raise ValidationError("请填写有效的数据库主机地址")
    host = out["host"]
    if host.lower() in _BLOCKED_HOSTS:
        raise ValidationError("禁止连接云元数据地址")
    try:
        addr = ipaddress.ip_address(host)
        if addr.is_link_local or addr.is_multicast:
            raise ValidationError("禁止连接链路本地或组播地址")
    except ValueError:
        pass

    if db_type == "hive":
        # Hive 数仓仅支持离线迁移导入 ClickHouse，不做直连查询
        out["database"] = out["database"] or "default"
        out["username"] = out["username"] or "hive"
        if out["auth"] and out["auth"] not in ("NONE", "NOSASL", "LDAP", "CUSTOM"):
            raise ValidationError("Hive 认证方式仅支持 NONE / NOSASL / LDAP / CUSTOM")
        return out

    if db_type == "hana":
        # HANA 直连：数据库名可留空，默认取用户名对应的 Schema
        out["username"] = out["username"]
        if not out["username"]:
            raise ValidationError("请填写数据库用户名")
        out["database"] = out["database"] or out["username"].upper()
        return out

    if not out["database"]:
        raise ValidationError("请指定数据库名称 / Service Name")
    if not out["username"]:
        raise ValidationError("请填写数据库用户名")
    return out


def clickhouse_internal_config() -> dict[str, Any]:
    """平台内部 ClickHouse 可读写配置：用于文件导入、Hive 迁移导入等平台侧写入。"""
    s = get_settings()
    return {
        "db_type": "clickhouse",
        "host": s.clickhouse_host,
        "port": s.clickhouse_port,
        "database": s.clickhouse_db,
        "username": s.clickhouse_user,
        "password": s.clickhouse_password,
    }


async def _connect(cfg: dict[str, Any]) -> BaseSqlDialect:
    return await connect_dialect(cfg)


async def test_connection(cfg: dict[str, Any]) -> dict[str, Any]:
    """验证连通性并返回库表概况；Hive 走元数据探测（仅用于离线迁移）。"""
    if str(cfg.get("db_type") or "").lower() == "hive":
        from app.agents.hive_connector import hive_probe

        return await hive_probe(cfg)
    adapter = await _connect(cfg)
    try:
        return await adapter.probe()
    finally:
        await adapter.close()


async def list_tables(cfg: dict[str, Any], keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
    adapter = await _connect(cfg)
    try:
        return await adapter.list_tables(keyword, schema)
    finally:
        await adapter.close()


async def load_table(cfg: dict[str, Any], schema: str, table: str) -> dict[str, Any]:
    """抽取单张表的字段结构、源注释与 5 行样本。"""
    adapter = await _connect(cfg)
    try:
        return await adapter.describe_table(schema, table)
    finally:
        await adapter.close()


async def query_table(
    cfg: dict[str, Any],
    schema: str,
    table: str,
    allowed_fields: list[str],
    columns: list[str] | None = None,
    conditions: list[dict[str, Any]] | None = None,
    limit: int = DEFAULT_ROWS,
    offset: int = 0,
) -> dict[str, Any]:
    """受控只读查询：字段、条件与行数均受已加载表模型限制，支持分页与总数统计。"""
    adapter = await _connect(cfg)
    try:
        return await adapter.select(schema, table, allowed_fields, columns, conditions, limit, offset)
    finally:
        await adapter.close()


async def execute_readonly_sql(
    cfg: dict[str, Any], sql: str, limit: int = 500
) -> dict[str, Any]:
    """执行模型生成的可查询 SQL（只读闸门 + 行数上限）。"""
    adapter = await _connect(cfg)
    try:
        return await adapter.execute_readonly_sql(sql, limit)
    finally:
        await adapter.close()


__all__ = [
    "BaseSqlDialect", "DIALECT_REGISTRY", "DIALECT_SPECS", "DEFAULT_ROWS", "MAX_ROWS",
    "MAX_TABLES", "QUERY_TIMEOUT", "_assert_readonly", "connect_dialect", "_connect",
    "normalize_config", "clickhouse_internal_config", "test_connection", "list_tables", "load_table", "query_table",
    "execute_readonly_sql", "extract_table_refs", "validate_sql_references",
    "import_rows_to_clickhouse",
]
