"""Hive 数仓离线迁移至 ClickHouse：后台任务、分批写入、分区替换与保留策略清理。

设计要点：
- 仅支持从 Hive 抽取并写入平台内部 ClickHouse，不提供 Hive 直连查询；
- 每个表迁移为独立的 ClickHouse 表，表名由 Agent + Hive 库表确定性生成；
- 支持按分区范围/分区值导入；指定分区时先删除 ClickHouse 对应分区再写入，实现分区级覆盖；
- 支持数据保留策略：保留最近 N 个分区与/或指定分区范围，导入后自动清理范围外历史分区；
- 任务落库并在 Worker 进程后台执行，前端可查看进度，服务重启后中断任务标记失败可重试。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update

from app.agents.db_connector import clickhouse_internal_config
from app.agents.hive_connector import HiveClient
from app.core.database import SessionLocal
from app.core.errors import ValidationError
from app.core.logging import get_logger
from app.models import AgentDataSource, AgentImportJob, AgentResource

logger = get_logger("aipostway.hive_import")

IMPORT_BATCH_SIZE = 5000
JOB_HEARTBEAT_KEY = "aipostway:hive_import:heartbeat:{}"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ch_table_name(agent_id: str, schema: str, table: str) -> str:
    """按 Agent + Hive 库表生成稳定的 ClickHouse 表名（重跑覆盖同一张表）。"""
    raw = f"{schema}.{table}".lower()
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:6]
    stem = re.sub(r"[^a-z0-9_]+", "_", f"{schema}_{table}".lower()).strip("_")[:40] or "hive"
    return f"h{str(agent_id).replace('-', '')[:8]}_{stem}_{digest}"


def _ch_type(hive_type: str, *, nullable: bool = True) -> str:
    t = str(hive_type or "").lower().strip()
    if re.match(r"^(tinyint|smallint|int|integer|bigint)\b", t):
        base = "Int64"
    elif re.match(r"^(float|double|real|decimal|numeric)\b", t):
        base = "Float64"
    elif t.startswith("boolean") or t == "bool":
        base = "UInt8"
    else:
        base = "String"
    return f"Nullable({base})" if nullable else base


def _is_integer_ch_type(ch_type: str) -> bool:
    return "Int64" in ch_type or "UInt8" in ch_type


def _coerce(value: Any, ch_type: str) -> Any:
    if value is None:
        if "Nullable" in ch_type:
            return None
        return 0 if _is_integer_ch_type(ch_type) else (0.0 if "Float64" in ch_type else "")
    if isinstance(value, (bytes, bytearray)):
        value = bytes(value).decode("utf-8", errors="replace")
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (datetime, date)):
        value = value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, Decimal):
        value = float(value)
    if "Int64" in ch_type:
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0
    if "UInt8" in ch_type:
        if isinstance(value, str):
            return 1 if value.strip().lower() in ("1", "true", "t", "yes", "y") else 0
        try:
            return int(bool(value))
        except (TypeError, ValueError):
            return 0
    if "Float64" in ch_type:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None if "Nullable" in ch_type else 0.0
    text = str(value)
    return text


def _ch_literal(value: Any) -> str:
    return "'" + str(value if value is not None else "").replace("\\", "\\\\").replace("'", "\\'") + "'"


def _ch_partition_expr(value: str, ch_type: str) -> str:
    text = str(value)
    if _is_integer_ch_type(ch_type) and re.fullmatch(r"-?\d+", text.strip()):
        return text.strip()
    return _ch_literal(text)


def _partition_sort_key(value: str) -> tuple[int, Any]:
    text = str(value or "").strip().strip("'")
    try:
        return (1, float(text))
    except ValueError:
        return (0, text)


def _partition_in_range(value: str, start: str | None, end: str | None) -> bool:
    if start not in (None, "") and _compare_partition(value, str(start)) < 0:
        return False
    if end not in (None, "") and _compare_partition(value, str(end)) > 0:
        return False
    return True


def _compare_partition(a: str, b: str) -> int:
    a, b = str(a), str(b)
    try:
        fa, fb = float(a), float(b)
        return (fa > fb) - (fa < fb)
    except ValueError:
        return (a > b) - (a < b)


def _parse_partition_value(partition_id: str) -> str:
    text = str(partition_id or "").strip()
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("\\'", "'").replace("\\\\", "\\")
    return text


def _serialize_job(job: AgentImportJob, source_name: str = "") -> dict[str, Any]:
    config = job.config_json or {}
    summary = job.summary_json or {}
    tables = []
    for item in config.get("tables") or []:
        tables.append({
            "schema": item.get("schema_name") or item.get("schema") or "",
            "name": item.get("name") or "",
            "partition_column": item.get("partition_column") or "",
            "partition_from": item.get("partition_from") or "",
            "partition_to": item.get("partition_to") or "",
            "partition_values": list(item.get("partition_values") or []),
        })
    return {
        "id": job.id,
        "agent_id": job.agent_id,
        "source_id": job.source_id,
        "source_name": source_name,
        "job_type": job.job_type,
        "status": job.status,
        "progress": int(job.progress or 0),
        "total_rows": int(job.total_rows or 0),
        "imported_rows": int(job.imported_rows or 0),
        "config": {
            "tables": tables,
            "retention_count": int(config.get("retention_count") or 0),
            "retention_from": config.get("retention_from") or "",
            "retention_to": config.get("retention_to") or "",
        },
        "summary": summary,
        "error_message": job.error_message,
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def _normalize_job_config(payload: dict[str, Any]) -> dict[str, Any]:
    tables: list[dict[str, Any]] = []
    for t in payload.get("tables") or []:
        schema = str(t.get("schema") or t.get("schema_name") or "").strip()[:128]
        name = str(t.get("name") or "").strip()[:128]
        if not name:
            raise ValidationError("导入任务缺少表名")
        item = {
            "schema_name": schema,
            "name": name,
            "partition_column": (str(t.get("partition_column") or "").strip()[:128] or None),
            "partition_from": (str(t.get("partition_from") or "").strip()[:64] or None),
            "partition_to": (str(t.get("partition_to") or "").strip()[:64] or None),
            "partition_values": [str(v)[:64] for v in (t.get("partition_values") or []) if str(v).strip()][:500],
        }
        if item["partition_values"]:
            item["partition_column"] = item["partition_column"] or None
        tables.append(item)
    if not tables:
        raise ValidationError("请至少选择一张需要迁移的 Hive 表")
    return {
        "tables": tables,
        "retention_count": max(0, int(payload.get("retention_count") or 0)),
        "retention_from": (str(payload.get("retention_from") or "").strip()[:64] or None),
        "retention_to": (str(payload.get("retention_to") or "").strip()[:64] or None),
    }


async def create_import_job(
    db: Any, agent_id: str, source: AgentDataSource, payload: dict[str, Any], created_by: str | None
) -> dict[str, Any]:
    if source.db_type != "hive":
        raise ValidationError("仅 Hive 数仓数据源支持离线迁移导入")
    config = _normalize_job_config(payload)
    job = AgentImportJob(
        agent_id=agent_id,
        source_id=source.id,
        job_type="hive_import",
        status="queued",
        progress=0,
        total_rows=0,
        imported_rows=0,
        config_json=config,
        summary_json={"tables": []},
        created_by=created_by,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    return _serialize_job(job, source.name)


async def list_import_jobs(db: Any, agent_id: str, source_id: str, limit: int = 20) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(AgentImportJob)
            .where(
                AgentImportJob.agent_id == agent_id,
                AgentImportJob.source_id == source_id,
                AgentImportJob.is_deleted.is_(False),
            )
            .order_by(AgentImportJob.created_at.desc())
            .limit(max(1, min(50, limit)))
        )
    ).scalars().all()
    source = await db.get(AgentDataSource, source_id)
    name = source.name if source else ""
    return [_serialize_job(j, name) for j in rows]


async def recover_stale_jobs() -> int:
    """Worker 启动时收束上次进程异常中断的导入任务，避免长期停留在导入中。"""
    async with SessionLocal() as db:
        result = await db.execute(
            update(AgentImportJob)
            .where(AgentImportJob.status == "running", AgentImportJob.is_deleted.is_(False))
            .values(
                status="failed",
                error_message="服务重启或导入进程异常中断，任务已终止，请重新发起导入",
                finished_at=_utcnow(),
            )
        )
        await db.commit()
        return int(result.rowcount or 0)


async def claim_next_job() -> str | None:
    async with SessionLocal() as db:
        stmt = (
            select(AgentImportJob)
            .where(AgentImportJob.status == "queued", AgentImportJob.is_deleted.is_(False))
            .order_by(AgentImportJob.created_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = (await db.execute(stmt)).scalars().first()
        if not job:
            return None
        job.status = "running"
        job.started_at = _utcnow()
        job.updated_at = _utcnow()
        await db.commit()
        return job.id


async def _update_job(job_id: str, **fields: Any) -> None:
    async with SessionLocal() as db:
        job = await db.get(AgentImportJob, job_id)
        if not job:
            return
        for k, v in fields.items():
            setattr(job, k, v)
        await db.commit()


class _ChWriter:
    """ClickHouse 可写连接封装：建表、批量写入、分区删除与保留策略清理。"""

    def __init__(self) -> None:
        self.cfg = clickhouse_internal_config()
        self.client: Any = None

    async def connect(self) -> None:
        import clickhouse_connect

        self.client = await clickhouse_connect.get_async_client(
            host=self.cfg["host"], port=self.cfg["port"],
            username=self.cfg.get("username") or "default",
            password=self.cfg.get("password") or "",
            database=self.cfg.get("database") or "default",
        )

    async def close(self) -> None:
        if self.client is not None:
            try:
                await self.client.close()
            except Exception:
                pass

    async def ensure_database(self) -> None:
        await self.client.command(f"CREATE DATABASE IF NOT EXISTS `{self.cfg['database']}`")

    async def table_exists(self, database: str, table: str) -> bool:
        res = await self.client.query(
            "SELECT count() FROM system.tables WHERE database = {db:String} AND name = {tbl:String}",
            parameters={"db": database, "tbl": table},
        )
        rows = res.result_rows or []
        return bool(rows and int(rows[0][0]) > 0)

    async def create_table(
        self, database: str, table: str, columns: list[tuple[str, str]],
        partition_column: str | None, *, replace: bool,
    ) -> None:
        col_defs = ", ".join(f"`{name}` {ch_type}" for name, ch_type in columns)
        partition_sql = f" PARTITION BY `{partition_column}`" if partition_column else ""
        if replace:
            await self.client.command(f"DROP TABLE IF EXISTS `{database}`.`{table}`")
        await self.client.command(
            f"CREATE TABLE IF NOT EXISTS `{database}`.`{table}` ({col_defs}) "
            f"ENGINE = MergeTree{partition_sql} ORDER BY tuple()"
        )

    async def insert_batch(self, database: str, table: str, columns: list[str], data: list[list[Any]]) -> None:
        await self.client.insert(table=table, database=database, data=data, column_names=columns)

    async def drop_partition(self, database: str, table: str, expr: str) -> bool:
        try:
            await self.client.command(f"ALTER TABLE `{database}`.`{table}` DROP PARTITION {expr}")
            return True
        except Exception:
            return False

    async def list_partitions(self, database: str, table: str) -> list[dict[str, str]]:
        """返回活跃分区清单：value 为分区值（用于范围比较/排序），partition_id 用于删除。"""
        res = await self.client.query(
            "SELECT DISTINCT partition, partition_id FROM system.parts "
            "WHERE database = {db:String} AND table = {tbl:String} AND active = 1",
            parameters={"db": database, "tbl": table},
        )
        items: list[dict[str, str]] = []
        for r in (res.result_rows or []):
            if not r or r[1] is None:
                continue
            items.append({
                "value": str(r[0] if r[0] is not None else ""),
                "partition_id": str(r[1]),
            })
        return items

    async def drop_partition_id(self, database: str, table: str, partition_id: str) -> bool:
        try:
            await self.client.command(
                f"ALTER TABLE `{database}`.`{table}` DROP PARTITION ID {_ch_literal(partition_id)}"
            )
            return True
        except Exception:
            return False

    async def table_stats(self, database: str, table: str) -> tuple[int, int]:
        """返回 ClickHouse 表的当前行数与活跃分区数（基于 system.parts 元数据，开销低）。"""
        res = await self.client.query(
            "SELECT coalesce(sum(rows), 0) AS cnt, uniqExact(partition_id) AS parts "
            "FROM system.parts WHERE database = {db:String} AND table = {tbl:String} AND active = 1",
            parameters={"db": database, "tbl": table},
        )
        rows = res.result_rows or []
        if not rows:
            return 0, 0
        row = rows[0]
        return int(row[0] or 0), int(row[1] or 0)


def _merge_field_meta(columns: list[dict[str, Any]], prev_meta: dict[str, Any] | None) -> list[dict[str, Any]]:
    prev_fm = ((prev_meta or {}).get("field_meta") or {}) if isinstance(prev_meta, dict) else {}
    result: list[dict[str, Any]] = []
    for col in columns:
        name = col["name"]
        base = prev_fm.get(name) or {}
        result.append({
            "name": name,
            "data_type": col.get("data_type") or "",
            "nullable": col.get("nullable", True),
            "primary_key": bool(base.get("primary_key", False)),
            "source_comment": str(base.get("source_comment") or ""),
            "label_zh": str(base.get("label_zh") or ""),
            "description": str(base.get("description") or ""),
        })
    return result


async def _sync_resources(agent_id: str, source_id: str, ch_db: str, ch_table: str,
                          columns: list[dict[str, Any]], rows: int, partition_count: int) -> None:
    """导入完成后刷新已创建的数据表模型（保留已维护的数据描述与字段中文）。"""
    async with SessionLocal() as db:
        resources = (
            await db.execute(
                select(AgentResource).where(
                    AgentResource.agent_id == agent_id,
                    AgentResource.data_source_id == source_id,
                )
            )
        ).scalars().all()
        changed = False
        for res in resources:
            meta = res.meta_json or {}
            if meta.get("schema_name") != ch_db or meta.get("table_name") != ch_table:
                continue
            prev_fm = meta.get("field_meta") or {}
            names = [c["name"] for c in columns]
            merged: list[dict[str, Any]] = []
            for c in columns:
                base = prev_fm.get(c["name"]) or {}
                merged.append({
                    "name": c["name"],
                    "data_type": c.get("data_type") or "",
                    "nullable": c.get("nullable", True),
                    "primary_key": bool(base.get("primary_key", False)),
                    "source_comment": str(base.get("source_comment") or ""),
                    "label_zh": str(base.get("label_zh") or ""),
                    "description": str(base.get("description") or ""),
                })
            meta["fields"] = names
            meta["field_meta"] = {m["name"]: {k: v for k, v in m.items() if k != "name"} for m in merged}
            meta["rows"] = rows
            meta["columns"] = len(names)
            meta["partitions"] = partition_count
            res.meta_json = meta
            changed = True
        if changed:
            await db.commit()


async def _enforce_retention(
    writer: _ChWriter, ch_db: str, ch_table: str,
    retention_count: int, retention_from: str | None, retention_to: str | None,
) -> list[str]:
    """按保留策略清理 ClickHouse 历史分区，返回被清理的分区 ID。"""
    if not retention_count and not retention_from and not retention_to:
        return []
    ids = await writer.list_partitions(ch_db, ch_table)
    if not ids:
        return []
    kept: list[dict[str, str]] = []
    for item in sorted(ids, key=lambda x: _partition_sort_key(_parse_partition_value(x["value"]))):
        val = _parse_partition_value(item["value"])
        if not _partition_in_range(val, retention_from, retention_to):
            continue
        kept.append(item)
    if retention_count > 0 and len(kept) > retention_count:
        kept = kept[-retention_count:]
    keep_set = {item["partition_id"] for item in kept}
    dropped: list[str] = []
    for item in ids:
        if item["partition_id"] in keep_set:
            continue
        if await writer.drop_partition_id(ch_db, ch_table, item["partition_id"]):
            dropped.append(_parse_partition_value(item["value"]))
    return dropped


async def _plan_partitions(
    hive: HiveClient, schema: str, table: str, partition_column: str,
    partition_from: str | None, partition_to: str | None, partition_values: list[str],
) -> list[str] | None:
    """返回需要替换的分区值列表；None 表示未指定分区（整表导入）。"""
    if partition_values:
        return list(partition_values)
    if not partition_from and not partition_to:
        return None
    if not partition_column:
        raise ValidationError("该表没有分区字段，无法按分区范围导入")
    info = await hive.list_partitions(schema, table)
    values: list[str] = []
    for item in info.get("partitions") or []:
        val = str((item.get("values") or {}).get(partition_column) or item.get("value") or "")
        if val == "":
            continue
        if _partition_in_range(val, partition_from, partition_to):
            values.append(val)
    # 去重保持稳定排序
    values = sorted(set(values), key=_partition_sort_key)
    if not values:
        raise ValidationError("所选分区范围内没有可导入的 Hive 分区，请检查分区字段与起止范围")
    return values


async def execute_import_job(job_id: str) -> None:
    """后台执行一次 Hive 离线导入：逐表抽取 → 分批写入 ClickHouse → 清理保留范围外分区。"""
    job_meta: dict[str, Any] | None = None
    async with SessionLocal() as db:
        job = await db.get(AgentImportJob, job_id)
        if not job:
            return
        source = await db.get(AgentDataSource, job.source_id)
        if not source or source.is_deleted:
            job.status = "failed"
            job.error_message = "数据源不存在或已删除"
            job.finished_at = _utcnow()
            await db.commit()
            return
        config = dict(job.config_json or {})
        source_cfg = {
            "host": source.host, "port": source.port, "database": source.database,
            "username": source.username,
            "password": "",  # 下面从加密字段解析
            "auth": (source.meta_json or {}).get("auth"),
        }
        from app.core.security import decrypt_secret

        source_cfg["password"] = decrypt_secret(source.encrypted_password) if source.encrypted_password else ""
        job_meta = {
            "agent_id": job.agent_id, "source_id": source.id, "source_name": source.name,
            "config": config,
        }

    agent_id = str(job_meta["agent_id"])
    source_id = str(job_meta["source_id"])
    tables: list[dict[str, Any]] = list(config.get("tables") or [])
    retention_count = int(config.get("retention_count") or 0)
    retention_from = config.get("retention_from")
    retention_to = config.get("retention_to")
    hive = HiveClient(source_cfg)
    writer = _ChWriter()
    started = time.perf_counter()
    summary_tables: list[dict[str, Any]] = []
    total_imported = 0
    try:
        await hive.connect()
        await writer.connect()
        await writer.ensure_database()
        for t_idx, t in enumerate(tables):
            schema = str(t.get("schema_name") or source_cfg.get("database") or "default")
            table = str(t.get("name") or "")
            desc = await hive.describe_table(schema, table)
            fields: list[dict[str, Any]] = list(desc.get("fields") or [])
            part_cols: list[str] = list(desc.get("partition_columns") or [])
            partition_column = str(t.get("partition_column") or (part_cols[0] if part_cols else "") or "")
            if partition_column and partition_column not in {f["name"] for f in fields}:
                # 个别 Hive 版本 DESCRIBE 不含分区列：按分区值推断类型后补列
                inferred = "bigint" if all(
                    re.fullmatch(r"-?\d+", str(v)) for v in (t.get("partition_values") or [])
                ) and t.get("partition_values") else "string"
                fields.append({
                    "name": partition_column, "data_type": inferred, "nullable": False,
                    "primary_key": False, "source_comment": "", "partition": True,
                })
            if not fields:
                raise ValidationError(f"Hive 表 {schema}.{table} 无可用字段")
            columns: list[tuple[str, str]] = []
            for f in fields:
                is_part = f["name"] == partition_column
                columns.append((f["name"], _ch_type(f.get("data_type") or "string", nullable=not is_part)))
            column_names = [c[0] for c in columns]
            ch_db = str(writer.cfg["database"])
            ch_table = _ch_table_name(agent_id, schema, table)

            selected_partitions = await _plan_partitions(
                hive, schema, table, partition_column,
                t.get("partition_from"), t.get("partition_to"), list(t.get("partition_values") or []),
            )
            full_refresh = selected_partitions is None
            await writer.create_table(ch_db, ch_table, columns, partition_column or None, replace=full_refresh)
            dropped_for_replace: list[str] = []
            if not full_refresh and partition_column:
                # 分区级覆盖：仅删除 ClickHouse 中已存在的待更新分区，再写入新数据
                part_type = next((ct for n, ct in columns if n == partition_column), "String")
                existing_vals = {
                    _parse_partition_value(item["value"])
                    for item in await writer.list_partitions(ch_db, ch_table)
                }
                for val in selected_partitions or []:
                    if val not in existing_vals:
                        continue
                    expr = _ch_partition_expr(val, part_type)
                    if await writer.drop_partition(ch_db, ch_table, expr):
                        dropped_for_replace.append(val)

            imported_rows = 0
            table_started = time.perf_counter()
            async for batch in hive.stream_rows(
                schema, table, column_names,
                partition_column=partition_column or None,
                partition_from=t.get("partition_from") if not t.get("partition_values") else None,
                partition_to=t.get("partition_to") if not t.get("partition_values") else None,
                partition_values=list(t.get("partition_values") or []) or None,
                batch_size=IMPORT_BATCH_SIZE,
            ):
                data: list[list[Any]] = []
                for row in batch:
                    lower = {str(k).lower(): v for k, v in row.items()}
                    data.append([
                        _coerce(lower.get(name.lower()), ch_type)
                        for name, ch_type in columns
                    ])
                if data:
                    await writer.insert_batch(ch_db, ch_table, column_names, data)
                    imported_rows += len(data)
                    total_imported += len(data)
                    progress = int(((t_idx + 0.5) / max(1, len(tables))) * 100)
                    await _update_job(job_id, imported_rows=total_imported, progress=min(99, max(1, progress)))
            dropped_retention = await _enforce_retention(
                writer, ch_db, ch_table, retention_count, retention_from, retention_to
            )
            ch_rows, ch_partitions = await writer.table_stats(ch_db, ch_table)
            columns_info = [
                {"name": n, "data_type": ct.replace("Nullable(", "").rstrip(")"), "nullable": "Nullable" in ct}
                for n, ct in columns
            ]
            summary_tables.append({
                "schema": schema,
                "name": table,
                "ch_database": ch_db,
                "ch_table": ch_table,
                "rows": imported_rows,
                "ch_rows": ch_rows,
                "partitions": ch_partitions,
                "partition_column": partition_column,
                "imported_partitions": selected_partitions if not full_refresh else None,
                "dropped_partitions": dropped_for_replace + dropped_retention,
                "full_refresh": full_refresh,
                "duration_ms": int((time.perf_counter() - table_started) * 1000),
            })

            # 更新数据源元数据（已迁移表清单）与已有表模型
            async with SessionLocal() as db:
                src = await db.get(AgentDataSource, source_id)
                if src:
                    meta = dict(src.meta_json or {})
                    ch_tables = dict(meta.get("ch_tables") or {})
                    full_name = f"{schema}.{table}"
                    ch_tables[full_name] = {
                        "schema": schema,
                        "name": table,
                        "ch_database": ch_db,
                        "ch_table": ch_table,
                        "rows": ch_rows,
                        "columns": columns_info,
                        "partitions": ch_partitions,
                        "partition_column": partition_column,
                        "comment": desc.get("comment") or "",
                        "imported_at": _utcnow().isoformat(),
                        "last_job_id": job_id,
                    }
                    meta["ch_tables"] = ch_tables
                    meta["storage_backend"] = "clickhouse"
                    meta["imported_table_count"] = len(ch_tables)
                    meta["last_import_at"] = _utcnow().isoformat()
                    src.meta_json = meta
                    src.last_checked_at = _utcnow()
                    await db.commit()
            await _sync_resources(agent_id, source_id, ch_db, ch_table, columns_info, ch_rows, ch_partitions)

        summary = {
            "tables": summary_tables,
            "retention": {
                "count": retention_count,
                "from": retention_from or "",
                "to": retention_to or "",
            },
            "duration_ms": int((time.perf_counter() - started) * 1000),
        }
        await _update_job(
            job_id, status="succeeded", progress=100, total_rows=total_imported,
            imported_rows=total_imported, summary_json=summary, error_message=None,
            finished_at=_utcnow(),
        )
        logger.info(
            "hive_import_succeeded",
            extra={"event": "hive_import_succeeded", "job_id": job_id, "rows": total_imported},
        )
    except Exception as exc:
        message = str(exc)[:1000] or exc.__class__.__name__
        logger.exception("hive_import_failed", extra={"event": "hive_import_failed", "job_id": job_id})
        await _update_job(
            job_id, status="failed", error_message=message,
            summary_json={
                "tables": summary_tables,
                "retention": {"count": retention_count, "from": retention_from or "", "to": retention_to or ""},
                "duration_ms": int((time.perf_counter() - started) * 1000),
            },
            finished_at=_utcnow(),
        )
    finally:
        await hive.close()
        await writer.close()


async def drop_imported_tables(ch_tables: dict[str, Any]) -> None:
    """删除 Hive 数据源时清理其迁移到 ClickHouse 的表（尽力而为）。"""
    writer = _ChWriter()
    try:
        await writer.connect()
        for entry in (ch_tables or {}).values():
            db = str(entry.get("ch_database") or writer.cfg["database"])
            tbl = str(entry.get("ch_table") or "")
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$", db) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$", tbl):
                continue
            try:
                await writer.client.command(f"DROP TABLE IF EXISTS `{db}`.`{tbl}`")
            except Exception:
                pass
    finally:
        await writer.close()


async def process_next_import_job() -> bool:
    """Worker 轮询：领取并执行一个排队中的导入任务。"""
    job_id = await claim_next_job()
    if not job_id:
        return False
    await execute_import_job(job_id)
    return True
