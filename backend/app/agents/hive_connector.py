"""Hive 数仓连接器：仅用于元数据探测与离线抽取，数据统一迁移至 ClickHouse。

Hive 不提供直连查询：平台通过 PyHive 连接 HiveServer2，读取库表结构、分区清单与数据行，
由导入任务分批写入 ClickHouse，后续 Agent 只读查询 ClickHouse。
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Any, AsyncIterator

from app.core.errors import ValidationError

HIVE_TIMEOUT = 20.0
HIVE_FETCH_BATCH = 5000

_HIVE_AUTH = {"NONE", "NOSASL", "LDAP", "CUSTOM"}
_HIVE_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")


def _quote(ident: str) -> str:
    if not _HIVE_IDENT.match(str(ident or "")):
        raise ValidationError(f"非法 Hive 标识符：{ident}")
    return "`" + str(ident) + "`"


def _hive_conn(cfg: dict[str, Any]) -> Any:
    try:
        from pyhive import hive
    except ImportError as exc:
        raise ValidationError("当前运行环境未安装 Hive 驱动（pyhive）") from exc
    auth = str(cfg.get("auth") or "").upper()
    username = str(cfg.get("username") or "").strip() or "hive"
    password = str(cfg.get("password") or "")
    if not auth:
        auth = "LDAP" if password else "NONE"
    if auth not in _HIVE_AUTH:
        raise ValidationError("Hive 认证方式仅支持 NONE / NOSASL / LDAP / CUSTOM")
    kwargs: dict[str, Any] = {
        "host": cfg.get("host"),
        "port": int(cfg.get("port") or 10000),
        "username": username,
        "database": cfg.get("database") or "default",
        "auth": auth,
    }
    if auth in ("LDAP", "CUSTOM"):
        kwargs["password"] = password
    if auth == "NONE":
        kwargs["password"] = None
    try:
        return hive.Connection(**kwargs)
    except Exception as exc:
        msg = str(exc)
        if "thrift_sasl" in msg or "No module named 'sasl'" in msg:
            raise ValidationError(
                "Hive 当前认证方式需要 SASL 依赖；请改用 NOSASL 认证方式或联系管理员安装 SASL 组件"
            ) from exc
        raise


class HiveClient:
    """同步 PyHive 连接的异步封装：所有阻塞调用放入线程池执行。"""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.conn: Any = None

    async def connect(self) -> None:
        try:
            self.conn = await asyncio.wait_for(asyncio.to_thread(_hive_conn, self.cfg), timeout=HIVE_TIMEOUT)
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError(f"Hive 数仓连接失败：{str(exc)[:200]}") from exc

    async def close(self) -> None:
        if self.conn is not None:
            try:
                await asyncio.wait_for(asyncio.to_thread(self.conn.close), timeout=3)
            except Exception:
                pass

    def _query_sync(self, sql: str) -> list[tuple]:
        cursor = self.conn.cursor()
        try:
            cursor.execute(sql)
            return list(cursor.fetchall() or [])
        finally:
            try:
                cursor.close()
            except Exception:
                pass

    async def query(self, sql: str) -> list[tuple]:
        return await asyncio.wait_for(asyncio.to_thread(self._query_sync, sql), timeout=HIVE_TIMEOUT)

    async def probe(self) -> dict[str, Any]:
        start = time.monotonic()
        await self.query("SELECT 1")
        tables = await self.list_tables()
        return {
            "ok": True,
            "latency_ms": int((time.monotonic() - start) * 1000),
            "database": self.cfg.get("database") or "default",
            "table_count": len(tables),
            "mode": "import",
            "message": "Hive 仅支持离线迁移导入 ClickHouse，已识别可迁移表数量",
        }

    async def list_databases(self) -> list[str]:
        rows = await self.query("SHOW DATABASES")
        names = [str(r[0]) for r in rows if r]
        return [n for n in names if n and n.lower() != "information_schema"]

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        db = schema or self.cfg.get("database") or "default"
        rows = await self.query(f"SHOW TABLES IN {_quote(db)}")
        kw = (keyword or "").strip().lower()
        result: list[dict[str, Any]] = []
        for r in rows:
            name = str(r[0]) if r else ""
            if not name:
                continue
            if kw and kw not in name.lower():
                continue
            result.append({
                "schema": db,
                "name": name,
                "full_name": f"{db}.{name}",
                "comment": "",
                "columns": 0,
                "estimated_rows": None,
                "table_type": str(r[1]) if len(r) > 1 else "TABLE",
            })
        return result

    async def describe_table(self, schema: str, table: str) -> dict[str, Any]:
        db = schema or self.cfg.get("database") or "default"
        rows = await self.query(f"DESCRIBE {_quote(db)}.{_quote(table)}")
        fields: list[dict[str, Any]] = []
        by_name: dict[str, dict[str, Any]] = {}
        partition_columns: list[str] = []
        in_partition = False
        for r in rows:
            if not r:
                continue
            col = str(r[0]).strip() if r[0] is not None else ""
            dtype = str(r[1]).strip() if len(r) > 1 and r[1] is not None else ""
            comment = str(r[2]).strip() if len(r) > 2 and r[2] is not None else ""
            if col.startswith("#"):
                if "Partition Information" in col:
                    in_partition = True
                # 其余 # col_name / # Detailed Table Information 等表头行跳过且不改变分区段状态
                continue
            if not col:
                continue
            if in_partition:
                if col not in partition_columns:
                    partition_columns.append(col)
                if col in by_name:
                    by_name[col]["partition"] = True
                    by_name[col]["nullable"] = False
                else:
                    item = {
                        "name": col, "data_type": dtype, "nullable": False,
                        "primary_key": False, "source_comment": comment, "partition": True,
                    }
                    fields.append(item)
                    by_name[col] = item
                continue
            item = {
                "name": col, "data_type": dtype, "nullable": True,
                "primary_key": False, "source_comment": comment, "partition": False,
            }
            fields.append(item)
            by_name[col] = item
        if not fields:
            raise ValidationError(f"Hive 表不存在或无字段：{db}.{table}")
        return {
            "schema": db,
            "name": table,
            "comment": await self.table_comment(db, table),
            "fields": fields,
            "partition_columns": partition_columns,
        }

    async def table_comment(self, schema: str, table: str) -> str:
        try:
            rows = await self.query(f"DESCRIBE FORMATTED {_quote(schema)}.{_quote(table)}")
        except Exception:
            return ""
        for r in rows:
            if not r:
                continue
            key = str(r[0]).strip().lower() if r[0] is not None else ""
            if key == "comment" and len(r) > 1 and r[1] is not None:
                val = str(r[1]).strip()
                if val and val not in ("NULL", "null"):
                    return val
        return ""

    async def list_partitions(self, schema: str, table: str) -> dict[str, Any]:
        """返回分区字段与分区清单：partitions 中每项包含 spec 与按字段解析出的 values。"""
        db = schema or self.cfg.get("database") or "default"
        info = await self.describe_table(db, table)
        part_cols: list[str] = list(info.get("partition_columns") or [])
        if not part_cols:
            return {"partition_columns": [], "partitions": []}
        try:
            rows = await self.query(f"SHOW PARTITIONS {_quote(db)}.{_quote(table)}")
        except Exception as exc:
            raise ValidationError(f"读取 Hive 分区失败：{str(exc)[:200]}") from exc
        specs: list[dict[str, Any]] = []
        for r in rows:
            spec = str(r[0]) if r else ""
            if not spec:
                continue
            values: dict[str, str] = {}
            for part in spec.split("/"):
                if "=" in part:
                    k, v = part.split("=", 1)
                    values[k.strip()] = v.strip()
            specs.append({"spec": spec, "values": values, "value": values.get(part_cols[0], "")})
        return {"partition_columns": part_cols, "partitions": specs, "count": len(specs)}

    async def stream_rows(
        self,
        schema: str,
        table: str,
        columns: list[str],
        *,
        partition_column: str | None = None,
        partition_from: str | None = None,
        partition_to: str | None = None,
        partition_values: list[str] | None = None,
        batch_size: int = HIVE_FETCH_BATCH,
    ) -> AsyncIterator[list[dict[str, Any]]]:
        """按分区条件下推读取数据行，分批 yield 字典列表。"""
        db = schema or self.cfg.get("database") or "default"
        col_sql = ", ".join(_quote(c) for c in columns)
        where_parts: list[str] = []
        if partition_column:
            col = _quote(partition_column)
            if partition_values:
                literals = ", ".join(_sql_literal(v) for v in partition_values)
                where_parts.append(f"{col} IN ({literals})")
            else:
                if partition_from not in (None, ""):
                    where_parts.append(f"{col} >= {_sql_literal(partition_from)}")
                if partition_to not in (None, ""):
                    where_parts.append(f"{col} <= {_sql_literal(partition_to)}")
        where_sql = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""
        sql = f"SELECT {col_sql} FROM {_quote(db)}.{_quote(table)}{where_sql}"
        start = time.monotonic()

        def _open() -> Any:
            cursor = self.conn.cursor()
            cursor.execute(sql)
            return cursor

        cursor = await asyncio.to_thread(_open)
        try:
            while True:
                batch = await asyncio.to_thread(cursor.fetchmany, batch_size)
                if not batch:
                    break
                desc = [str(d[0]).split(".")[-1] for d in (cursor.description or [])]
                yield [dict(zip(desc, row)) for row in batch]
                if time.monotonic() - start > 6 * 3600:
                    raise ValidationError("Hive 单次导入超过 6 小时已自动终止")
        finally:
            try:
                await asyncio.to_thread(cursor.close)
            except Exception:
                pass


def _sql_literal(value: Any) -> str:
    """Hive 分区过滤字面量：纯数字直接内联，其余转义单引号。"""
    text = str(value if value is not None else "")
    if re.fullmatch(r"-?\d+", text):
        return text
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


async def hive_probe(cfg: dict[str, Any]) -> dict[str, Any]:
    client = HiveClient(cfg)
    await client.connect()
    try:
        return await client.probe()
    finally:
        await client.close()


async def hive_list_tables(cfg: dict[str, Any], keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
    client = HiveClient(cfg)
    await client.connect()
    try:
        return await client.list_tables(keyword, schema)
    finally:
        await client.close()


async def hive_partitions(cfg: dict[str, Any], schema: str, table: str) -> dict[str, Any]:
    client = HiveClient(cfg)
    await client.connect()
    try:
        return await client.list_partitions(schema, table)
    finally:
        await client.close()
