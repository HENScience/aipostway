"""可插拔 SQL 方言层：基础类定义统一契约，各数据库实现独立适配。

设计目标：
- 核心查询逻辑（只读闸门、条件编译、分页、表模型描述）只依赖 BaseSqlDialect 抽象接口，
  与具体数据库驱动完全解耦；新增数据库只需新增一个方言子类并注册到 DIALECT_REGISTRY。
- 所有方言统一强制只读：连接级只读优先，外加 SQL 只读闸门。
- DIALECT_SPECS 提供面向模型的方言说明，便于两阶段 SQL 推理生成目标库可执行语句。
"""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Any

from app.core.errors import ValidationError

QUERY_TIMEOUT = 8.0
MAX_TABLES = 200
MAX_ROWS = 1000
DEFAULT_ROWS = 100

_IDENT_RE = re.compile(r"^[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff$\- ]{0,127}$")
_WRITE_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|REPLACE|MERGE|GRANT|REVOKE|"
    r"EXEC|EXECUTE|CALL|COPY|ATTACH|DETACH|VACUUM|INTO|LOCK|COMMIT|ROLLBACK|SET|"
    r"KILL|OPTIMIZE|EXCHANGE|RENAME|USE|DESCRIBE|SHOW|ANALYZE|REFRESH)\b",
    re.IGNORECASE,
)
_DANGEROUS_FUNCS_RE = re.compile(
    r"\b(file|url|s3|mysql|postgresql|sqlite|remote|jdbc|odbc|hdfs|azure|gcs)\s*\(",
    re.IGNORECASE,
)
_BARE_IDENT = r"[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_$\u4e00-\u9fff\-]*"

DIALECT_SPECS: dict[str, dict[str, str]] = {
    "postgresql": {
        "label": "PostgreSQL",
        "hint": "PostgreSQL 方言：标识符用双引号 \"col\"，占位符 $1，分页 LIMIT n OFFSET m，字符串单引号，日期函数 DATE_TRUNC / TO_CHAR。",
    },
    "mysql": {
        "label": "MySQL",
        "hint": "MySQL 方言：标识符用反引号 `col`，占位符 ?，分页 LIMIT n OFFSET m，日期函数 DATE_FORMAT。",
    },
    "oracle": {
        "label": "Oracle",
        "hint": "Oracle 方言：标识符用双引号 \"COL\"，占位符 :1，分页 FETCH FIRST n ROWS ONLY（不支持 LIMIT），日期函数 TO_CHAR。直连模式（thin）无需安装 Oracle Client。",
    },
    "hana": {
        "label": "SAP HANA",
        "hint": "SAP HANA 方言：标识符用双引号 \"COL\"（未加引号时默认大写），占位符 ?，分页 LIMIT n OFFSET m，Schema 限定 \"SCHEMA\".\"TABLE\"，日期函数 TO_DATE / TO_CHAR，字符串单引号。",
    },
    "hive": {
        "label": "Hive 数仓（离线导入 ClickHouse）",
        "hint": "Hive 数据仅支持离线迁移导入 ClickHouse 后查询，不提供直连 SQL；查询时使用 ClickHouse 方言。",
    },
    "sqlserver": {
        "label": "SQL Server",
        "hint": "SQL Server 方言：标识符用方括号 [col] 或双引号 \"col\"，分页 TOP n / OFFSET n ROWS FETCH NEXT m ROWS ONLY，日期函数 FORMAT。",
    },
    "sqlite": {
        "label": "SQLite",
        "hint": "SQLite 方言：标识符用双引号 \"col\"，占位符 ?，分页 LIMIT n OFFSET m，日期函数 strftime。",
    },
    "clickhouse": {
        "label": "ClickHouse",
        "hint": "ClickHouse 方言：标识符用反引号 `col` 或双引号 \"col\"，分页 LIMIT n OFFSET m，聚合 sum()/count()/avg()，日期函数 toYYYYMM()/formatDateTime()；不要使用 MySQL 的 DATE_FORMAT 或 PostgreSQL 的 DATE_TRUNC。",
    },
    "file": {
        "label": "本地数据文件",
        "hint": "本地文件不支持直接执行 SQL，请使用 query_data_table 按字段条件只读查询。",
    },
}


def _assert_readonly(sql: str) -> None:
    """统一 SQL 只读闸门：仅允许单条 SELECT / WITH 查询或只读 PRAGMA。"""
    text = str(sql or "").strip()
    if not text:
        raise ValidationError("禁止执行空 SQL")
    if ";" in text.rstrip(";"):
        raise ValidationError("数据源仅支持只读查询，禁止多语句执行")
    text = text.rstrip(";")
    head = re.match(r"^\s*([A-Za-z]+)", text)
    verb = (head.group(1) if head else "").upper()
    if verb == "PRAGMA":
        if not re.match(r"^\s*PRAGMA\s+table_info\s*\(", text, re.IGNORECASE):
            raise ValidationError("数据源仅支持只读查询，禁止修改、删除等危险操作")
        return
    if verb not in ("SELECT", "WITH") or _WRITE_SQL_RE.search(text) or _DANGEROUS_FUNCS_RE.search(text):
        raise ValidationError("数据源仅支持只读查询，禁止修改、删除等危险操作")


def _mask_string_literals(sql: str) -> str:
    """将单引号字符串字面量替换为等长空白，避免误判其中的关键字与标识符。"""
    return re.sub(r"'(?:''|\\'|[^'])*'", lambda m: "'" + " " * (len(m.group(0)) - 2) + "'", sql or "")


def _unquote(ident: str) -> str:
    s = (ident or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "`", "["):
        return s[1:-1]
    return s


def extract_table_refs(sql: str) -> list[tuple[str, str]]:
    """提取 SQL 中 FROM / JOIN 引用的 (schema, table)。"""
    text = _mask_string_literals(sql)
    q_ident = r'"[^"]+"|`[^`]+`|\[[^\]]+\]|' + _BARE_IDENT
    pattern = re.compile(
        r"(?i)\b(?:FROM|JOIN)\s+"
        + r"((?:" + q_ident + r")\s*\.\s*)?"
        + r"(" + q_ident + r")"
    )
    return [(_unquote(m.group(1).rstrip(".").strip()) if m.group(1) else "", _unquote(m.group(2)))
            for m in pattern.finditer(text)]


def extract_quoted_identifiers(sql: str) -> set[str]:
    """提取 SQL 中所有被显式引号包裹的标识符，用于字段白名单校验。"""
    text = _mask_string_literals(sql)
    return {_unquote(m.group(0)) for m in re.finditer(r'"[^"]+"|`[^`]+`|\[[^\]]+\]', text)}


def validate_sql_references(
    sql: str, allowed_tables: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """校验模型生成 SQL 只访问已授权表与已授权字段（白名单），返回命中的表模型。"""
    refs = extract_table_refs(sql)
    if not refs:
        raise ValidationError("SQL 缺少 FROM / JOIN 数据源表")
    catalog: dict[str, dict[str, Any]] = {}
    by_table: dict[str, list[dict[str, Any]]] = {}
    for t in allowed_tables:
        key = f"{t.get('schema_name') or ''}.{t.get('table_name') or ''}"
        catalog[key.lower()] = t
        by_table.setdefault(str(t.get("table_name") or "").lower(), []).append(t)
    matched: list[dict[str, Any]] = []
    for schema, table in refs:
        key = f"{schema}.{table}".lower()
        item = catalog.get(key)
        if item is None and not schema:
            candidates = by_table.get(table.lower(), [])
            if len(candidates) == 1:
                item = candidates[0]
        if item is None:
            raise ValidationError(f"SQL 引用了未授权的数据表：{schema + '.' if schema else ''}{table}")
        if item not in matched:
            matched.append(item)
    allowed_fields: set[str] = set()
    for item in matched:
        allowed_fields.update(str(f) for f in (item.get("fields") or []))
    allowed_names = {str(t.get("table_name") or "") for t in allowed_tables}
    allowed_names.update(str(t.get("schema_name") or "") for t in allowed_tables if t.get("schema_name"))
    aliases = {m.group(1) for m in re.finditer(r"(?i)\bAS\s+(\"[^\"]+\"|`[^`]+`|[A-Za-z_][\w$]*)",
                                               _mask_string_literals(sql))}
    aliases = {_unquote(a) for a in aliases}
    for ident in extract_quoted_identifiers(sql):
        if ident in allowed_names or ident in aliases:
            continue
        if ident not in allowed_fields:
            raise ValidationError(f"SQL 引用了未授权字段：{ident}")
    return matched


class BaseSqlDialect:
    """所有数据库方言的基础类：定义连接与目录契约，复用通用只读查询实现。"""

    key: str = ""
    label: str = ""
    default_port: int | None = None
    sql_hint: str = ""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.conn: Any = None
        self.cursor: Any = None

    @classmethod
    def spec(cls) -> dict[str, str]:
        return {"label": cls.label, "hint": cls.sql_hint}

    # --- 驱动相关：子类实现 ------------------------------------------------ #
    async def connect(self) -> None:
        raise NotImplementedError

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        raise NotImplementedError

    async def close(self) -> None:
        import inspect

        for obj in (self.cursor, self.conn):
            if obj is None:
                continue
            try:
                res = obj.close()
                if inspect.isawaitable(res):
                    await asyncio.wait_for(res, timeout=2)
            except Exception:
                pass

    # --- 语法相关：基类提供默认，子类按需覆盖 ------------------------------ #
    def quote(self, ident: str) -> str:
        if not _IDENT_RE.match(str(ident)):
            raise ValidationError(f"非法标识符：{ident}")
        return '"' + str(ident).replace('"', '""') + '"'

    def qualify(self, schema: str, table: str) -> str:
        return f"{self.quote(schema)}.{self.quote(table)}" if schema else self.quote(table)

    def placeholder(self, index: int) -> str:
        return "?"

    def limit_clause(self, n: int, offset: int = 0) -> str:
        return f"LIMIT {int(n)} OFFSET {int(offset)}" if offset else f"LIMIT {int(n)}"

    def one_sql(self) -> str:
        return "SELECT 1 AS ok"

    def wrap_limit(self, sql: str, limit: int) -> str:
        return f"SELECT * FROM ({sql.rstrip('; ')}) AS _aipostway_q LIMIT {int(limit)}"

    # --- 目录相关：子类实现 ------------------------------------------------ #
    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        raise NotImplementedError

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def table_comment(self, schema: str, table: str) -> str:
        return ""

    # --- 通用能力：完全基于抽象契约，不依赖具体驱动 ------------------------ #
    async def probe(self) -> dict[str, Any]:
        start = time.monotonic()
        await self.fetch(self.one_sql())
        tables = await self.list_tables()
        return {
            "ok": True,
            "latency_ms": int((time.monotonic() - start) * 1000),
            "database": self.cfg.get("database") or Path(self.cfg.get("file_path") or "本地文件").name,
            "table_count": len(tables),
        }

    async def describe_table(self, schema: str, table: str) -> dict[str, Any]:
        fields = await self.columns(schema, table)
        if not fields:
            raise ValidationError(f"表不存在或无字段：{(schema + '.') if schema else ''}{table}")
        comment = await self.table_comment(schema, table)
        qualified = self.qualify(schema, table)
        sample: list[dict[str, Any]] = []
        try:
            sample = await self.fetch(f"SELECT * FROM {qualified} {self.limit_clause(5)}")
        except Exception:
            pass
        row_count = None
        try:
            r = await self.fetch(f"SELECT count(*) AS cnt FROM {qualified}")
            row_count = int(r[0]["cnt"]) if r else None
        except Exception:
            pass
        return {
            "schema": schema, "name": table, "comment": comment,
            "fields": fields, "rows": row_count, "sample": sample,
        }

    @staticmethod
    def _filter_tables(rows: list[dict[str, Any]], keyword: str, schema: str) -> list[dict[str, Any]]:
        kw = (keyword or "").strip().lower()
        result: list[dict[str, Any]] = []
        for r in rows:
            table_name = str(r.get("table_name") or "")
            schema_name = str(r.get("schema_name") or "")
            comment = str(r.get("comment") or "").strip()
            if schema and schema_name != schema:
                continue
            if kw and kw not in table_name.lower() and kw not in comment.lower():
                continue
            result.append({
                "schema": schema_name,
                "name": table_name,
                "full_name": f"{schema_name}.{table_name}" if schema_name else table_name,
                "comment": comment,
                "columns": int(r.get("column_count") or 0),
                "estimated_rows": int(r.get("estimated_rows") or 0) if r.get("estimated_rows") is not None else None,
            })
            if len(result) >= MAX_TABLES:
                break
        return result

    def _normalize_fields(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        fields: list[dict[str, Any]] = []
        for r in rows:
            name = str(r.get("name") or "")
            if not name:
                continue
            not_null = r.get("not_null")
            if self.key in ("mysql", "sqlserver"):
                not_null = str(not_null).upper() == "NO"
                is_pk = str(r.get("column_key") or "") == "PRI" if self.key == "mysql" else bool(r.get("primary_key"))
            elif self.key == "sqlite":
                is_pk = bool(r.get("pk"))
            else:
                is_pk = bool(r.get("primary_key"))
            fields.append({
                "name": name,
                "data_type": str(r.get("data_type") or ""),
                "nullable": not bool(not_null),
                "primary_key": is_pk,
                "source_comment": str(r.get("comment") or "").strip(),
            })
        return fields

    async def select(
        self,
        schema: str,
        table: str,
        allowed_fields: list[str],
        columns: list[str] | None = None,
        conditions: list[dict[str, Any]] | None = None,
        limit: int = DEFAULT_ROWS,
        offset: int = 0,
    ) -> dict[str, Any]:
        """受控只读查询：字段、条件与行数均受已加载表模型限制，支持分页与总数统计。"""
        allowed = set(allowed_fields)
        if not allowed:
            raise ValidationError("该表模型尚无可用字段")
        if columns:
            invalid = [str(c) for c in columns if str(c) not in allowed]
            if invalid:
                raise ValidationError(f"包含未授权字段：{', '.join(invalid[:5])}")
            selected = [str(c) for c in columns]
        else:
            selected = list(allowed_fields)
        try:
            limit = max(1, min(MAX_ROWS, int(limit or DEFAULT_ROWS)))
            offset = max(0, min(MAX_ROWS, int(offset or 0)))
        except (TypeError, ValueError) as exc:
            raise ValidationError("limit / offset 必须是整数") from exc

        parts: list[str] = []
        params: list[Any] = []
        for cond in conditions or []:
            if not isinstance(cond, dict):
                continue
            field = str(cond.get("field") or "")
            op = str(cond.get("op") or "eq").lower()
            value = cond.get("value")
            if field not in allowed:
                raise ValidationError(f"过滤条件包含未授权字段：{field[:64]}")
            if op not in _OPS or value is None:
                continue
            if op == "like":
                value = str(value)[:200]
            parts.append(f"{self.quote(field)} {_OPS[op]} {self.placeholder(len(params) + 1)}")
            params.append(value)
        where_sql = (" WHERE " + " AND ".join(parts)) if parts else ""
        qualified = self.qualify(schema, table)
        count_rows = await self.fetch(f"SELECT count(*) AS cnt FROM {qualified}{where_sql}", tuple(params))
        total = int(count_rows[0]["cnt"]) if count_rows else 0
        col_sql = ", ".join(self.quote(c) for c in selected)
        sql = f"SELECT {col_sql} FROM {qualified}{where_sql} {self.limit_clause(limit, offset)}"
        rows = await self.fetch(sql, tuple(params))
        return {
            "columns": selected, "rows": rows, "count": len(rows),
            "total": total, "truncated": offset + len(rows) < total,
        }

    async def execute_readonly_sql(self, sql: str, limit: int = 500) -> dict[str, Any]:
        """执行模型生成的可查询 SQL，统一加只读闸门与行数上限。"""
        _assert_readonly(sql)
        limit = max(1, min(500, int(limit or 500)))
        rows = await self.fetch(self.wrap_limit(sql, limit))
        return {
            "columns": list(rows[0].keys()) if rows else [],
            "rows": rows,
            "count": len(rows),
            "truncated": len(rows) >= limit,
        }


class PostgresDialect(BaseSqlDialect):
    key, label, default_port = "postgresql", "PostgreSQL", 5432
    sql_hint = DIALECT_SPECS["postgresql"]["hint"]

    async def connect(self) -> None:
        import asyncpg

        self.conn = await asyncio.wait_for(
            asyncpg.connect(
                host=self.cfg["host"], port=self.cfg["port"], user=self.cfg["username"],
                password=self.cfg["password"], database=self.cfg["database"],
                timeout=5, command_timeout=QUERY_TIMEOUT,
                server_settings={"default_transaction_read_only": "on"},
            ),
            timeout=QUERY_TIMEOUT,
        )

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        rows = await asyncio.wait_for(self.conn.fetch(sql, *params), timeout=QUERY_TIMEOUT)
        return [dict(r) for r in rows]

    def placeholder(self, index: int) -> str:
        return "$" + str(index)

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT n.nspname AS schema_name, c.relname AS table_name,
                   obj_description(c.oid, 'pg_class') AS comment,
                   (SELECT count(*) FROM pg_attribute a
                     WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped) AS column_count
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE c.relkind IN ('r','p','v','m','f')
              AND n.nspname NOT IN ('pg_catalog','information_schema')
              AND n.nspname NOT LIKE 'pg_toast%'
            ORDER BY n.nspname, c.relname
            LIMIT 500
            """
        )
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT a.attname AS name, format_type(a.atttypid, a.atttypmod) AS data_type,
                   a.attnotnull AS not_null, col_description(a.attrelid, a.attnum) AS comment,
                   EXISTS (SELECT 1 FROM pg_index i WHERE i.indrelid = c.oid AND i.indisprimary
                           AND a.attnum = ANY(i.indkey)) AS primary_key
            FROM pg_attribute a
            JOIN pg_class c ON c.oid = a.attrelid
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE a.attnum > 0 AND NOT a.attisdropped
              AND c.relname = $1 AND n.nspname = $2
            ORDER BY a.attnum
            """,
            (table, schema),
        )
        return self._normalize_fields(rows)

    async def table_comment(self, schema: str, table: str) -> str:
        r = await self.fetch(
            "SELECT obj_description(c.oid, 'pg_class') AS comment "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relname = $1 AND n.nspname = $2 LIMIT 1",
            (table, schema),
        )
        return str((r[0].get("comment") if r else None) or "")


class MySQLDialect(BaseSqlDialect):
    key, label, default_port = "mysql", "MySQL", 3306
    sql_hint = DIALECT_SPECS["mysql"]["hint"]

    async def connect(self) -> None:
        import aiomysql

        self.conn = await asyncio.wait_for(
            aiomysql.connect(
                host=self.cfg["host"], port=self.cfg["port"], user=self.cfg["username"],
                password=self.cfg["password"], db=self.cfg["database"],
                connect_timeout=5, charset="utf8mb4",
                init_command="SET SESSION TRANSACTION READ ONLY",
            ),
            timeout=QUERY_TIMEOUT,
        )
        self.cursor = await self.conn.cursor(aiomysql.DictCursor)

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        await asyncio.wait_for(self.cursor.execute(sql, params), timeout=QUERY_TIMEOUT)
        rows = await asyncio.wait_for(self.cursor.fetchall(), timeout=QUERY_TIMEOUT)
        return [dict(r) for r in rows]

    def quote(self, ident: str) -> str:
        if not _IDENT_RE.match(str(ident)):
            raise ValidationError(f"非法标识符：{ident}")
        return "`" + str(ident).replace("`", "``") + "`"

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT TABLE_SCHEMA AS schema_name, TABLE_NAME AS table_name,
                   TABLE_COMMENT AS comment, TABLE_ROWS AS estimated_rows,
                   (SELECT COUNT(*) FROM information_schema.COLUMNS c
                     WHERE c.TABLE_SCHEMA = t.TABLE_SCHEMA AND c.TABLE_NAME = t.TABLE_NAME) AS column_count
            FROM information_schema.TABLES t
            WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE'
            ORDER BY TABLE_NAME LIMIT 500
            """,
            (self.cfg["database"],),
        )
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT COLUMN_NAME AS name, COLUMN_TYPE AS data_type,
                   IS_NULLABLE AS not_null, COLUMN_COMMENT AS comment,
                   COLUMN_KEY AS column_key
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
            ORDER BY ORDINAL_POSITION
            """,
            (schema or self.cfg["database"], table),
        )
        return self._normalize_fields(rows)

    async def table_comment(self, schema: str, table: str) -> str:
        r = await self.fetch(
            "SELECT TABLE_COMMENT AS comment FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s LIMIT 1",
            (schema or self.cfg["database"], table),
        )
        return str((r[0].get("comment") if r else None) or "")


class OracleDialect(BaseSqlDialect):
    key, label, default_port = "oracle", "Oracle", 1521
    sql_hint = DIALECT_SPECS["oracle"]["hint"]

    async def connect(self) -> None:
        import oracledb

        # 直连模式（thin）：无需 Oracle Client，直接通过 TCP 连接 Oracle 数据库
        try:
            oracledb.defaults.thin = True
        except Exception:
            pass
        # database 支持 Service Name（ORCLPDB1）或 host:port/service 形式的完整连接串
        dsn = self.cfg["database"]
        if ":" not in dsn and "/" not in dsn:
            dsn = f"{self.cfg['host']}:{self.cfg['port']}/{self.cfg['database']}"
        self.conn = await asyncio.wait_for(
            asyncio.to_thread(oracledb.connect, user=self.cfg["username"], password=self.cfg["password"], dsn=dsn),
            timeout=QUERY_TIMEOUT,
        )
        self.cursor = self.conn.cursor()
        self.cursor.row_factory = oracledb.DictCursor

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        await asyncio.wait_for(asyncio.to_thread(self.cursor.execute, sql, params), timeout=QUERY_TIMEOUT)
        rows = await asyncio.wait_for(asyncio.to_thread(self.cursor.fetchall), timeout=QUERY_TIMEOUT)
        return [{str(k).lower(): v for k, v in dict(r).items()} for r in (rows or [])]

    async def close(self) -> None:
        for obj in (self.cursor, self.conn):
            if obj is not None:
                try:
                    await asyncio.wait_for(asyncio.to_thread(obj.close), timeout=2)
                except Exception:
                    pass

    def placeholder(self, index: int) -> str:
        return ":" + str(index)

    def limit_clause(self, n: int, offset: int = 0) -> str:
        return (f"OFFSET {int(offset)} ROWS FETCH FIRST {int(n)} ROWS ONLY"
                if offset else f"FETCH FIRST {int(n)} ROWS ONLY")

    def one_sql(self) -> str:
        return "SELECT 1 AS ok FROM DUAL"

    def wrap_limit(self, sql: str, limit: int) -> str:
        return f"SELECT * FROM ({sql.rstrip('; ')}) _aipostway_q FETCH FIRST {int(limit)} ROWS ONLY"

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT c.OWNER AS schema_name, c.TABLE_NAME AS table_name,
                   c.COMMENTS AS comment,
                   (SELECT COUNT(*) FROM ALL_TAB_COLUMNS col
                     WHERE col.OWNER = c.OWNER AND col.TABLE_NAME = c.TABLE_NAME) AS column_count
            FROM ALL_TAB_COMMENTS c
            WHERE c.TABLE_TYPE = 'TABLE'
              AND c.OWNER NOT IN ('SYS','SYSTEM','CTXSYS','XDB','MDSYS','OLAPSYS','WMSYS','DBSNMP','OUTLN','AUDSYS')
            ORDER BY c.OWNER, c.TABLE_NAME
            FETCH FIRST 500 ROWS ONLY
            """
        )
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT c.COLUMN_NAME AS name,
                   c.DATA_TYPE || CASE WHEN c.DATA_PRECISION IS NOT NULL
                     THEN '(' || c.DATA_PRECISION || ',' || NVL(c.DATA_SCALE, 0) || ')' ELSE '' END AS data_type,
                   c.NULLABLE AS not_null, cc.COMMENTS AS comment,
                   EXISTS (
                     SELECT 1 FROM ALL_CONS_COLUMNS k
                     JOIN ALL_CONSTRAINTS p ON p.OWNER = k.OWNER AND p.CONSTRAINT_NAME = k.CONSTRAINT_NAME
                     WHERE p.CONSTRAINT_TYPE = 'P' AND k.OWNER = c.OWNER
                       AND k.TABLE_NAME = c.TABLE_NAME AND k.COLUMN_NAME = c.COLUMN_NAME
                   ) AS primary_key
            FROM ALL_TAB_COLUMNS c
            LEFT JOIN ALL_COL_COMMENTS cc
              ON cc.OWNER = c.OWNER AND cc.TABLE_NAME = c.TABLE_NAME AND cc.COLUMN_NAME = c.COLUMN_NAME
            WHERE c.OWNER = :1 AND c.TABLE_NAME = :2
            ORDER BY c.COLUMN_ID
            """,
            (schema or self.cfg["username"].upper(), table),
        )
        return self._normalize_fields(rows)

    async def table_comment(self, schema: str, table: str) -> str:
        r = await self.fetch(
            "SELECT COMMENTS AS comment FROM ALL_TAB_COMMENTS "
            "WHERE OWNER = :1 AND TABLE_NAME = :2 AND TABLE_TYPE = 'TABLE' FETCH FIRST 1 ROWS ONLY",
            (schema or self.cfg["username"].upper(), table),
        )
        return str((r[0].get("comment") if r else None) or "")


class HanaDialect(BaseSqlDialect):
    """SAP HANA 直连方言：通过 hdbcli 直连数据库，统一只读闸门约束。"""

    key, label, default_port = "hana", "SAP HANA", 30015
    sql_hint = DIALECT_SPECS["hana"]["hint"]

    async def connect(self) -> None:
        try:
            from hdbcli import dbapi
        except ImportError as exc:
            raise ValidationError("当前运行环境未安装 SAP HANA 驱动（hdbcli）") from exc
        kwargs = {
            "address": self.cfg["host"],
            "port": int(self.cfg["port"] or self.default_port),
            "user": self.cfg["username"],
            "password": self.cfg.get("password") or "",
            "encrypt": "true",
            "sslValidateCertificate": "false",
        }
        try:
            self.conn = await asyncio.wait_for(
                asyncio.to_thread(dbapi.connect, **kwargs), timeout=QUERY_TIMEOUT
            )
        except Exception:
            # 部分内网 HANA 未开启 TLS：回退明文直连再尝试一次
            kwargs.pop("encrypt", None)
            kwargs.pop("sslValidateCertificate", None)
            self.conn = await asyncio.wait_for(
                asyncio.to_thread(dbapi.connect, **kwargs), timeout=QUERY_TIMEOUT
            )
        self.cursor = await asyncio.to_thread(self.conn.cursor)

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        def _run() -> list[dict[str, Any]]:
            cursor = self.conn.cursor()
            try:
                if params:
                    cursor.execute(sql, list(params))
                else:
                    cursor.execute(sql)
                rows = cursor.fetchall() or []
                cols = [str(d[0]).lower() for d in (cursor.description or [])]
                return [dict(zip(cols, row)) for row in rows]
            finally:
                try:
                    cursor.close()
                except Exception:
                    pass
        return await asyncio.wait_for(asyncio.to_thread(_run), timeout=QUERY_TIMEOUT)

    async def close(self) -> None:
        for obj in (self.cursor, self.conn):
            if obj is not None:
                try:
                    await asyncio.wait_for(asyncio.to_thread(obj.close), timeout=2)
                except Exception:
                    pass

    def one_sql(self) -> str:
        return 'SELECT 1 AS "OK" FROM DUMMY'

    def wrap_limit(self, sql: str, limit: int) -> str:
        return f'SELECT * FROM ({sql.rstrip("; ")}) AS "_aipostway_q" LIMIT {int(limit)}'

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT t.SCHEMA_NAME AS schema_name, t.TABLE_NAME AS table_name,
                   (SELECT COUNT(*) FROM SYS.TABLE_COLUMNS c
                     WHERE c.SCHEMA_NAME = t.SCHEMA_NAME AND c.TABLE_NAME = t.TABLE_NAME) AS column_count
            FROM SYS.TABLES t
            WHERE t.SCHEMA_NAME NOT IN (
                'SYS','SYSTEM','_SYS_BI','_SYS_BIC','_SYS_REPO','_SYS_STATISTICS',
                'SAP_XS_LIBRARY','SAP_XS_ODATA','SAP_HANA_IM_CDS'
            )
            ORDER BY t.SCHEMA_NAME, t.TABLE_NAME
            LIMIT 500
            """
        )
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT c.COLUMN_NAME AS name, c.DATA_TYPE_NAME AS data_type,
                   c.IS_NULLABLE AS is_nullable, c.POSITION AS pos,
                   c.LENGTH AS length, c.SCALE AS scale
            FROM SYS.TABLE_COLUMNS c
            WHERE c.SCHEMA_NAME = ? AND c.TABLE_NAME = ?
            ORDER BY c.POSITION
            """,
            (schema, table),
        )
        pk_cols: set[str] = set()
        try:
            pk_rows = await self.fetch(
                """
                SELECT ic.COLUMN_NAME AS name
                FROM SYS.CONSTRAINTS k
                JOIN SYS.INDEXCOLUMNS ic
                  ON ic.INDEX_NAME = k.INDEX_NAME AND ic.SCHEMA_NAME = k.SCHEMA_NAME
                WHERE k.SCHEMA_NAME = ? AND k.TABLE_NAME = ? AND k.IS_PRIMARY_KEY = 'TRUE'
                """,
                (schema, table),
            )
            pk_cols = {str(r.get("name")) for r in pk_rows}
        except Exception:
            pk_cols = set()
        normalized: list[dict[str, Any]] = []
        for r in rows:
            data_type = str(r.get("data_type") or "")
            if data_type.upper() in ("DECIMAL", "SMALLDECIMAL", "NUMERIC") and r.get("length") is not None:
                data_type = f"{data_type}({r.get('length')},{r.get('scale') or 0})"
            elif data_type.upper() in ("VARCHAR", "NVARCHAR", "CHAR", "NCHAR") and r.get("length") is not None:
                data_type = f"{data_type}({r.get('length')})"
            normalized.append({
                "name": str(r.get("name") or ""),
                "data_type": data_type,
                "not_null": str(r.get("is_nullable") or "").upper() != "TRUE",
                "primary_key": str(r.get("name")) in pk_cols,
                "comment": "",
            })
        return self._normalize_fields(normalized)

    async def table_comment(self, schema: str, table: str) -> str:
        try:
            r = await self.fetch(
                "SELECT COMMENTS AS comment FROM SYS.COMMENTS "
                "WHERE SCHEMA_NAME = ? AND OBJECT_NAME = ? AND OBJECT_TYPE = 'TABLE'",
                (schema, table),
            )
            return str((r[0].get("comment") if r else None) or "")
        except Exception:
            return ""


class SQLServerDialect(BaseSqlDialect):
    key, label, default_port = "sqlserver", "SQL Server", 1433
    sql_hint = DIALECT_SPECS["sqlserver"]["hint"]

    async def connect(self) -> None:
        import pymssql

        self.conn = await asyncio.wait_for(
            asyncio.to_thread(
                pymssql.connect,
                server=self.cfg["host"], port=self.cfg["port"], user=self.cfg["username"],
                password=self.cfg["password"], database=self.cfg["database"],
                timeout=5, login_timeout=5, as_dict=True,
            ),
            timeout=QUERY_TIMEOUT,
        )
        self.cursor = self.conn.cursor()

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        await asyncio.wait_for(asyncio.to_thread(self.cursor.execute, sql, params), timeout=QUERY_TIMEOUT)
        rows = await asyncio.wait_for(asyncio.to_thread(self.cursor.fetchall), timeout=QUERY_TIMEOUT)
        return [dict(r) for r in (rows or [])]

    async def close(self) -> None:
        for obj in (self.cursor, self.conn):
            if obj is not None:
                try:
                    await asyncio.wait_for(asyncio.to_thread(obj.close), timeout=2)
                except Exception:
                    pass

    def wrap_limit(self, sql: str, limit: int) -> str:
        return f"SELECT TOP {int(limit)} * FROM ({sql.rstrip('; ')}) AS _aipostway_q"

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT s.name AS schema_name, t.name AS table_name,
                   CAST(ep.value AS NVARCHAR(1000)) AS comment,
                   (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS c
                     WHERE c.TABLE_SCHEMA = s.name AND c.TABLE_NAME = t.name) AS column_count
            FROM sys.tables t
            JOIN sys.schemas s ON s.schema_id = t.schema_id
            LEFT JOIN sys.extended_properties ep
              ON ep.major_id = t.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description'
            ORDER BY s.name, t.name
            """
        )
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT c.COLUMN_NAME AS name,
                   c.DATA_TYPE + CASE WHEN c.CHARACTER_MAXIMUM_LENGTH IS NOT NULL
                     THEN '(' + CAST(c.CHARACTER_MAXIMUM_LENGTH AS VARCHAR(16)) + ')' ELSE '' END AS data_type,
                   c.IS_NULLABLE AS not_null,
                   CAST(ep.value AS NVARCHAR(1000)) AS comment,
                   CASE WHEN k.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END AS primary_key
            FROM INFORMATION_SCHEMA.COLUMNS c
            LEFT JOIN sys.tables t ON t.name = c.TABLE_NAME
            LEFT JOIN sys.schemas s ON s.name = c.TABLE_SCHEMA AND s.schema_id = t.schema_id
            LEFT JOIN sys.extended_properties ep
              ON ep.major_id = t.object_id AND ep.minor_id = c.ORDINAL_POSITION AND ep.name = 'MS_Description'
            LEFT JOIN (
              SELECT kcu.TABLE_SCHEMA, kcu.TABLE_NAME, kcu.COLUMN_NAME
              FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
              JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
                ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME AND tc.TABLE_SCHEMA = kcu.TABLE_SCHEMA
              WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
            ) k ON k.TABLE_SCHEMA = c.TABLE_SCHEMA AND k.TABLE_NAME = c.TABLE_NAME AND k.COLUMN_NAME = c.COLUMN_NAME
            WHERE c.TABLE_SCHEMA = ? AND c.TABLE_NAME = ?
            ORDER BY c.ORDINAL_POSITION
            """,
            (schema or "dbo", table),
        )
        return self._normalize_fields(rows)

    async def table_comment(self, schema: str, table: str) -> str:
        r = await self.fetch(
            "SELECT CAST(ep.value AS NVARCHAR(1000)) AS comment "
            "FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id "
            "LEFT JOIN sys.extended_properties ep ON ep.major_id = t.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description' "
            "WHERE s.name = ? AND t.name = ?",
            (schema or "dbo", table),
        )
        return str((r[0].get("comment") if r else None) or "")


class SQLiteDialect(BaseSqlDialect):
    key, label, default_port = "sqlite", "SQLite", None
    sql_hint = DIALECT_SPECS["sqlite"]["hint"]

    async def connect(self) -> None:
        import aiosqlite

        path = Path(self.cfg["file_path"])
        if not path.is_file():
            raise ValidationError(f"SQLite 数据库文件不存在：{self.cfg['file_path']}")
        ro_uri = path.resolve().as_uri() + "?mode=ro"
        self.conn = await asyncio.wait_for(aiosqlite.connect(ro_uri, uri=True), timeout=QUERY_TIMEOUT)
        self.conn.row_factory = aiosqlite.Row
        self.cursor = await self.conn.cursor()

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        await asyncio.wait_for(self.cursor.execute(sql, params), timeout=QUERY_TIMEOUT)
        rows = await asyncio.wait_for(self.cursor.fetchall(), timeout=QUERY_TIMEOUT)
        return [dict(r) for r in rows]

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT '' AS schema_name, name AS table_name, type AS table_type
            FROM sqlite_master
            WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%'
            ORDER BY name LIMIT 500
            """
        )
        for r in rows:
            try:
                cols = await self.fetch(f"PRAGMA table_info({self.quote(str(r['table_name']))})")
                r["column_count"] = len(cols)
            except Exception:
                r["column_count"] = 0
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        return self._normalize_fields(await self.fetch(f"PRAGMA table_info({self.quote(table)})"))


class ClickHouseDialect(BaseSqlDialect):
    key, label, default_port = "clickhouse", "ClickHouse", 8123
    sql_hint = DIALECT_SPECS["clickhouse"]["hint"]

    async def connect(self) -> None:
        import clickhouse_connect

        self.conn = await clickhouse_connect.get_async_client(
            host=self.cfg["host"],
            port=self.cfg["port"],
            username=self.cfg.get("username") or "default",
            password=self.cfg.get("password") or "",
            database=self.cfg.get("database") or "default",
            settings={"readonly": 1},
        )

    @staticmethod
    def _literal(value: Any) -> str:
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "1" if value else "0"
        if isinstance(value, (int, float)):
            return str(value)
        text = str(value).replace("\\", "\\\\").replace("'", "\\'")
        return "'" + text + "'"

    @classmethod
    def _render_params(cls, sql: str, params: tuple | list) -> str:
        """点击 house HTTP 接口使用字面量内联；仅替换引号外的 ? 占位符。"""
        if not params:
            return sql
        out: list[str] = []
        idx = 0
        in_quote = False
        for ch in sql:
            if ch == "'":
                in_quote = not in_quote
                out.append(ch)
            elif ch == "?" and not in_quote and idx < len(params):
                out.append(cls._literal(params[idx]))
                idx += 1
            else:
                out.append(ch)
        return "".join(out)

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        rendered = self._render_params(sql, params)
        result = await asyncio.wait_for(self.conn.query(rendered), timeout=QUERY_TIMEOUT)
        return [dict(r) for r in result.named_results()]

    def quote(self, ident: str) -> str:
        if not _IDENT_RE.match(str(ident)):
            raise ValidationError(f"非法标识符：{ident}")
        return "`" + str(ident).replace("`", "``") + "`"

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        db = schema or self.cfg.get("database") or "default"
        rows = await self.fetch(
            """
            SELECT t.database AS schema_name, t.name AS table_name, t.comment AS comment,
                   count(c.name) AS column_count
            FROM system.tables AS t
            LEFT JOIN system.columns AS c
              ON c.database = t.database AND c.table = t.name
            WHERE t.database = ? AND t.engine NOT LIKE '%Dictionary%'
            GROUP BY t.database, t.name, t.comment
            ORDER BY t.name LIMIT 500
            """,
            (db,),
        )
        return self._filter_tables(rows, keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        db = schema or self.cfg.get("database") or "default"
        rows = await self.fetch(
            """
            SELECT name, type AS data_type, comment
            FROM system.columns
            WHERE database = ? AND table = ?
            ORDER BY position
            """,
            (db, table),
        )
        for r in rows:
            r["nullable"] = "Nullable(" in str(r.get("data_type") or "")
        return self._normalize_fields(rows)

    async def table_comment(self, schema: str, table: str) -> str:
        db = schema or self.cfg.get("database") or "default"
        r = await self.fetch(
            "SELECT comment FROM system.tables WHERE database = ? AND name = ? LIMIT 1",
            (db, table),
        )
        return str((r[0].get("comment") if r else None) or "")


class FileDialect(BaseSqlDialect):
    """兼容早期直接上传的本地文件数据源：不执行 SQL，按字段白名单做内存只读查询。"""

    key, label, default_port = "file", "本地数据文件", None
    sql_hint = DIALECT_SPECS["file"]["hint"]

    async def connect(self) -> None:
        path = Path(self.cfg.get("file_path") or "")
        if not path.is_file():
            raise ValidationError("本地数据文件不存在")

    async def fetch(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        _assert_readonly(sql)
        raise ValidationError("本地文件数据源不支持直接执行 SQL，请使用 query_data_table 按条件查询")

    async def _rows(self) -> tuple[list[dict[str, Any]], list[str]]:
        from app.agents.data_parser import parse_tabular_rows

        path = Path(self.cfg["file_path"])
        try:
            rows, fields, _ = parse_tabular_rows(path.read_bytes(), path.name)
        except Exception as exc:
            raise ValidationError(f"本地数据文件解析失败：{str(exc)[:160]}") from exc
        return rows, fields

    async def list_tables(self, keyword: str = "", schema: str = "") -> list[dict[str, Any]]:
        _, fields = await self._rows()
        name = Path(self.cfg["file_path"]).stem
        return self._filter_tables([{
            "schema_name": "", "table_name": name, "comment": "",
            "column_count": len(fields),
        }], keyword, schema)

    async def columns(self, schema: str, table: str) -> list[dict[str, Any]]:
        _, fields = await self._rows()
        return [{"name": f, "data_type": "", "nullable": True, "primary_key": False, "source_comment": ""}
                for f in fields]

    async def describe_table(self, schema: str, table: str) -> dict[str, Any]:
        rows, fields = await self._rows()
        return {
            "schema": "", "name": table, "comment": "",
            "fields": await self.columns(schema, table),
            "rows": len(rows), "sample": rows[:5],
        }

    async def select(
        self, schema: str, table: str, allowed_fields: list[str],
        columns: list[str] | None = None, conditions: list[dict[str, Any]] | None = None,
        limit: int = DEFAULT_ROWS, offset: int = 0,
    ) -> dict[str, Any]:
        allowed = set(allowed_fields)
        if not allowed:
            raise ValidationError("该表模型尚无可用字段")
        selected = [str(c) for c in columns] if columns else list(allowed_fields)
        invalid = [c for c in selected if c not in allowed]
        if invalid:
            raise ValidationError(f"包含未授权字段：{', '.join(invalid[:5])}")
        try:
            limit = max(1, min(MAX_ROWS, int(limit or DEFAULT_ROWS)))
            offset = max(0, min(MAX_ROWS, int(offset or 0)))
        except (TypeError, ValueError) as exc:
            raise ValidationError("limit / offset 必须是整数") from exc
        rows, _ = await self._rows()
        matched = []
        for row in rows:
            ok = True
            for cond in conditions or []:
                if not isinstance(cond, dict):
                    continue
                field = str(cond.get("field") or "")
                op = str(cond.get("op") or "eq").lower()
                value = cond.get("value")
                if field not in allowed:
                    raise ValidationError(f"过滤条件包含未授权字段：{field[:64]}")
                if op not in _OPS or value is None:
                    continue
                if not _compare(row.get(field), value, op):
                    ok = False
                    break
            if ok:
                matched.append({c: row.get(c) for c in selected})
        page = matched[offset:offset + limit]
        return {
            "columns": selected, "rows": page, "count": len(page),
            "total": len(matched), "truncated": offset + len(page) < len(matched),
        }

    async def execute_readonly_sql(self, sql: str, limit: int = 500) -> dict[str, Any]:
        raise ValidationError("本地文件数据源不支持 SQL，请使用 query_data_table 按条件查询")


DIALECT_REGISTRY: dict[str, type[BaseSqlDialect]] = {
    cls.key: cls for cls in (
        PostgresDialect, MySQLDialect, OracleDialect, HanaDialect,
        SQLServerDialect, SQLiteDialect, ClickHouseDialect, FileDialect,
    )
}

_OPS = {
    "eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "like": "LIKE",
}


def _compare(left: Any, right: Any, op: str) -> bool:
    if op == "like":
        return str(right).strip("%").lower() in str(left or "").lower()
    try:
        a, b = float(left), float(right)
    except (TypeError, ValueError):
        a, b = str(left or ""), str(right)
    return {
        "eq": a == b, "neq": a != b, "gt": a > b,
        "gte": a >= b, "lt": a < b, "lte": a <= b,
    }.get(op, True)


async def connect_dialect(cfg: dict[str, Any]) -> BaseSqlDialect:
    """按数据源类型创建并连接对应方言实例；新增数据库仅需注册方言类。"""
    key = str(cfg.get("db_type") or "").lower()
    cls = DIALECT_REGISTRY.get(key)
    if cls is None:
        raise ValidationError(f"暂不支持的数据库类型：{key}")
    dialect = cls(cfg)
    try:
        await dialect.connect()
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(f"数据库连接失败：{str(exc)[:200]}") from exc
    return dialect


def _ch_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _infer_clickhouse_type(values: list[Any]) -> str:
    samples = [v for v in values if v is not None and str(v).strip() != ""]
    if not samples:
        return "Nullable(String)"
    def is_num(v: Any) -> bool:
        try:
            float(v)
            return True
        except (TypeError, ValueError):
            return False
    if all(isinstance(v, bool) for v in samples):
        return "Nullable(UInt8)"
    if all(is_num(v) for v in samples):
        return "Nullable(Int64)" if all(float(v).is_integer() for v in samples) else "Nullable(Float64)"
    return "Nullable(String)"


async def import_rows_to_clickhouse(
    cfg: dict[str, Any],
    database: str,
    table: str,
    fields: list[str],
    rows: list[dict[str, Any]],
    *,
    replace: bool = True,
) -> dict[str, Any]:
    """将解析后的表格行导入 ClickHouse；replace=True 时覆盖式重建同名表。

    使用平台内部可写连接（区别于只读查询方言），仅允许平台生成的合法标识符。
    """
    import clickhouse_connect

    for ident in (database, table):
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$", str(ident)):
            raise ValidationError(f"ClickHouse 导入包含非法标识符：{ident}")
    for field in fields:
        if not _IDENT_RE.match(str(field)):
            raise ValidationError(f"ClickHouse 导入包含非法字段名：{field}")
    client = await clickhouse_connect.get_async_client(
        host=cfg["host"], port=cfg["port"],
        username=cfg.get("username") or "default",
        password=cfg.get("password") or "",
        database=database,
    )
    try:
        await client.command(f"CREATE DATABASE IF NOT EXISTS `{database}`")
        col_types = {f: _infer_clickhouse_type([r.get(f) for r in rows]) for f in fields}
        if replace:
            await client.command(f"DROP TABLE IF EXISTS `{database}`.`{table}`")
        col_defs = ", ".join(f"`{f}` {col_types[f]}" for f in fields) or "`_row` Nullable(String)"
        await client.command(
            f"CREATE TABLE IF NOT EXISTS `{database}`.`{table}` ({col_defs}) "
            "ENGINE = MergeTree ORDER BY tuple()"
        )
        if rows and fields:
            data = []
            for r in rows:
                row_vals = []
                for f in fields:
                    v = r.get(f)
                    if v is None or str(v).strip() == "":
                        row_vals.append(None)
                    elif col_types[f] == "Nullable(String)":
                        row_vals.append(str(v))
                    elif col_types[f] == "Nullable(Float64)":
                        row_vals.append(float(v))
                    else:
                        row_vals.append(int(float(v)))
                data.append(row_vals)
            await client.insert(table=table, database=database, data=data, column_names=fields)
        return {"database": database, "table": table, "rows": len(rows), "columns": len(fields)}
    finally:
        await client.close()
