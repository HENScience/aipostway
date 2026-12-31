"""Agent 数据接入（文件上传 / 外部数据源库表）与 Agent 专属知识库服务。"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.data_parser import (
    MAX_UPLOAD_BYTES, _numeric_stats, parse_document_text, parse_tabular_file,
    parse_tabular_rows, split_chunks,
)
from app.agents.db_connector import (
    clickhouse_internal_config, import_rows_to_clickhouse, load_table, list_tables,
    normalize_config, query_table, test_connection,
)
from app.core.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.core.security import decrypt_secret, encrypt_secret
from app.models import Agent, AgentDataSource, AgentImportJob, AgentKnowledge, AgentResource
from app.shared.deps import Principal


def _storage_root() -> Path:
    return Path(get_settings().storage_dir).resolve()


def _safe_name(name: str) -> str:
    clean = Path(name or "unnamed").name
    clean = re.sub(r"[^\w\u4e00-\u9fff.\-]+", "_", clean).strip("._")
    return clean or "unnamed"


def _clickhouse_table_name(agent_id: str, filename: str) -> str:
    """同名文件映射到同一张 ClickHouse 表，保证覆盖导入时直接覆盖更新。"""
    stem = re.sub(r"[^a-z0-9_]+", "_", Path(filename).stem.lower()).strip("_")[:40] or "dataset"
    digest = hashlib.sha1(filename.encode("utf-8")).hexdigest()[:6]
    return f"u{str(agent_id).replace('-', '')[:8]}_{stem}_{digest}"


def _mask_password(secret: str) -> str:
    text = str(secret or "")
    if not text:
        return ""
    if len(text) <= 4:
        return "*" * len(text)
    return f"{text[:2]}***{text[-2:]}"


def _initial_field_meta(fields: list[str], meta: dict | None = None) -> dict[str, dict]:
    """按源字段清单初始化字段中文词典，保留原类型与源注释。"""
    existing = (meta or {}).get("field_meta") or {}
    result: dict[str, dict] = {}
    for name in fields:
        base = existing.get(name) if isinstance(existing, dict) else {}
        if not isinstance(base, dict):
            base = {}
        source_comment = str(base.get("source_comment") or "")
        result[name] = {
            "data_type": str(base.get("data_type") or ""),
            "nullable": base.get("nullable", True),
            "primary_key": bool(base.get("primary_key", False)),
            "source_comment": source_comment,
            "label_zh": str(base.get("label_zh") or source_comment),
            "description": str(base.get("description") or ""),
        }
    return result


class AgentDataService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def _agent(self, agent_id: str, principal: Principal, *, write: bool) -> Agent:
        agent = await self.db.get(Agent, agent_id)
        if not agent or agent.is_deleted:
            raise NotFoundError("Agent 不存在")
        if not principal.is_super_admin and agent.org_id != principal.org_id:
            raise ForbiddenError("无权访问其他组织的 Agent")
        perm = "agent:create" if write else "agent:read"
        if not principal.has(perm):
            raise ForbiddenError()
        return agent

    # ------------------------------------------------------------------ #
    # 数据接入：Excel / CSV
    # ------------------------------------------------------------------ #
    async def upload_resource(self, agent_id: str, file: UploadFile, principal: Principal) -> dict:
        await self._agent(agent_id, principal, write=True)
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValidationError("文件超过 20MB 上限")
        filename = _safe_name(file.filename or "data.csv")
        try:
            meta = parse_tabular_file(raw, filename)
        except Exception as exc:
            raise ValidationError(str(exc)) from exc
        meta["field_meta"] = _initial_field_meta(meta.get("fields", []), meta)
        rel = str(Path("agent_data") / agent_id / filename)
        target = _storage_root() / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        res = AgentResource(
            agent_id=agent_id,
            resource_type="file",
            name=filename,
            uri=rel,
            meta_json=meta,
            created_by=principal.user_id,
        )
        self.db.add(res)
        await self.db.commit()
        await self.db.refresh(res)
        return self._serialize_resource(res)

    async def delete_resource(self, agent_id: str, resource_id: str, principal: Principal) -> None:
        await self._agent(agent_id, principal, write=True)
        res = await self.db.get(AgentResource, resource_id)
        if not res or res.agent_id != agent_id:
            raise NotFoundError("数据资源不存在")
        uri = res.uri or ""
        meta = res.meta_json or {}
        await self.db.delete(res)
        await self.db.commit()
        # 仅清理由本模块上传的文件
        if meta.get("format") and uri.startswith("agent_data/"):
            target = (_storage_root() / uri).resolve()
            if target.is_relative_to(_storage_root()) and target.is_file():
                try:
                    target.unlink()
                except OSError:
                    pass

    @staticmethod
    def _serialize_resource(res: AgentResource) -> dict:
        meta = res.meta_json or {}
        fields = meta.get("fields", [])
        raw_meta = meta.get("field_meta") or {}
        field_meta = []
        for name in fields:
            info = raw_meta.get(name) if isinstance(raw_meta, dict) else {}
            if not isinstance(info, dict):
                info = {}
            label_zh = str(info.get("label_zh") or "")
            source_comment = str(info.get("source_comment") or "")
            field_meta.append({
                "name": name,
                "data_type": str(info.get("data_type") or ""),
                "nullable": info.get("nullable", True),
                "primary_key": bool(info.get("primary_key", False)),
                "source_comment": source_comment,
                "label_zh": label_zh,
                "description": str(info.get("description") or ""),
                "status": "source" if source_comment else ("custom" if label_zh else "missing"),
            })
        is_db = res.resource_type == "db" or meta.get("format") == "db_table"
        size = 0
        if not is_db and res.uri:
            candidate = (_storage_root() / res.uri).resolve()
            if candidate.is_relative_to(_storage_root()) and candidate.is_file():
                size = candidate.stat().st_size
        return {
            "id": res.id,
            "agent_id": res.agent_id,
            "data_source_id": res.data_source_id or meta.get("source_id"),
            "source_name": meta.get("source_name") or ("本地上传" if not is_db else ""),
            "resource_type": res.resource_type,
            "name": res.name,
            "display_name": meta.get("display_name") or res.name,
            "uri": res.uri,
            "rows": meta.get("rows", 0),
            "columns": meta.get("columns", len(fields)),
            "fields": fields,
            "field_meta": field_meta,
            "format": meta.get("format", ""),
            "db_type": meta.get("db_type") or ("clickhouse" if meta.get("storage_backend") == "clickhouse" else None),
            "sheet": meta.get("sheet", ""),
            "schema_name": meta.get("schema_name", ""),
            "table_name": meta.get("table_name", ""),
            "source_comment": meta.get("source_comment", ""),
            "description": meta.get("description", "") or meta.get("source_comment", ""),
            "numeric_stats": meta.get("numeric_stats", {}),
            "preview": meta.get("preview", ""),
            "sample": meta.get("sample", ""),
            "enabled": meta.get("enabled", True),
            "storage_backend": meta.get("storage_backend") or "",
            "size": size,
            "created_at": res.created_at.isoformat(),
            "updated_at": res.updated_at.isoformat(),
        }

    # ------------------------------------------------------------------ #
    # 外部数据源连接与表模型加载
    # ------------------------------------------------------------------ #
    async def _source(self, agent_id: str, source_id: str, principal: Principal, *, write: bool) -> AgentDataSource:
        await self._agent(agent_id, principal, write=write)
        src = await self.db.get(AgentDataSource, source_id)
        if not src or src.agent_id != agent_id or src.is_deleted:
            raise NotFoundError("数据源不存在")
        return src

    @staticmethod
    def _config_of(src: AgentDataSource) -> dict[str, Any]:
        meta = src.meta_json or {}
        return {
            "db_type": src.db_type,
            "host": src.host,
            "port": src.port,
            "database": src.database,
            "username": src.username,
            "password": decrypt_secret(src.encrypted_password) if src.encrypted_password else "",
            "file_path": src.file_path,
            "auth": meta.get("auth") or None,
        }

    @staticmethod
    def _data_config_of(src: AgentDataSource) -> dict[str, Any]:
        """平台内数据实际存储位置配置：文件/Hive 迁移导入的数据均位于 ClickHouse。"""
        meta = src.meta_json or {}
        if meta.get("storage_backend") == "clickhouse":
            return clickhouse_internal_config()
        return AgentDataService._config_of(src)

    async def _resolve_password(self, cfg: dict[str, Any], principal: Principal) -> dict[str, Any]:
        """编辑数据源时密码留空则沿用已保存凭据。"""
        source_id = cfg.get("source_id")
        if source_id and not cfg.get("password"):
            src = await self._source(cfg["agent_id"], source_id, principal, write=True)
            cfg["password"] = decrypt_secret(src.encrypted_password) if src.encrypted_password else ""
        return cfg

    @staticmethod
    def _serialize_source(
        src: AgentDataSource, table_count: int = 0, loaded_table_count: int = 0
    ) -> dict:
        meta = src.meta_json or {}
        # 数据源列展示的是源库/源文件的可读表数量（检测连接或保存时探测写入 meta_json）
        if src.db_type == "file":
            count = 1
        else:
            try:
                count = int(meta.get("table_count") or table_count or 0)
            except (TypeError, ValueError):
                count = int(table_count or 0)
        return {
            "id": src.id,
            "agent_id": src.agent_id,
            "name": src.name,
            "db_type": src.db_type,
            "kind": "file" if src.db_type == "file" else "db",
            "host": src.host,
            "port": src.port,
            "database": src.database,
            "username": src.username,
            "masked_password": src.masked_password,
            "file_path": src.file_path,
            "description": str(meta.get("description") or ""),
            "meta_json": meta,
            "status": src.status,
            "last_error": src.last_error,
            "last_checked_at": src.last_checked_at.isoformat() if src.last_checked_at else None,
            "table_count": count,
            "imported_table_count": len(meta.get("ch_tables") or {}) if src.db_type == "hive" else None,
            "loaded_table_count": loaded_table_count,
            "access_mode": "import" if (
                src.db_type == "hive" or meta.get("storage_backend") == "clickhouse"
            ) else "direct",
            "virtual": False,
            "created_at": src.created_at.isoformat(),
            "updated_at": src.updated_at.isoformat(),
        }

    async def list_sources(self, agent_id: str, principal: Principal) -> list[dict]:
        await self._agent(agent_id, principal, write=False)
        rows = (
            await self.db.execute(
                select(AgentDataSource)
                .where(AgentDataSource.agent_id == agent_id, AgentDataSource.is_deleted.is_(False))
                .order_by(AgentDataSource.created_at.desc())
            )
        ).scalars().all()
        # 兼容旧数据源：首次列表时补齐源库表数量并持久化，避免列表展示为 0
        for s in rows:
            if s.db_type != "file" and (s.meta_json or {}).get("table_count") is None:
                try:
                    probe = await test_connection(normalize_config(self._config_of(s)))
                    s.meta_json = {
                        **(s.meta_json or {}),
                        "table_count": int(probe.get("table_count") or 0),
                    }
                    await self.db.commit()
                except Exception:
                    pass
        resources = (
            await self.db.execute(
                select(AgentResource)
                .where(AgentResource.agent_id == agent_id)
            )
        ).scalars().all()
        tally: dict[str, int] = {}
        for r in resources:
            if r.data_source_id:
                tally[r.data_source_id] = tally.get(r.data_source_id, 0) + 1
        result = [self._serialize_source(s, 0, tally.get(s.id, 0)) for s in rows]
        # 兼容旧版直接上传生成的文件表模型：以虚拟文件数据源展示
        for r in resources:
            if r.data_source_id or r.resource_type == "db" or (r.meta_json or {}).get("format") == "db_table":
                continue
            meta = r.meta_json or {}
            result.append({
                "id": f"legacy:{r.id}",
                "agent_id": agent_id,
                "name": r.name,
                "db_type": "file",
                "kind": "file",
                "host": None,
                "port": None,
                "database": None,
                "username": None,
                "masked_password": "",
                "file_path": r.uri,
                "description": str(meta.get("description") or ""),
                "meta_json": meta,
                "status": "active",
                "last_error": None,
                "last_checked_at": None,
                "table_count": 1,
                "loaded_table_count": 1,
                "virtual": True,
                "created_at": r.created_at.isoformat(),
                "updated_at": r.updated_at.isoformat(),
            })
        return result

    async def create_file_source(
        self, agent_id: str, file: UploadFile, name: str | None, principal: Principal
    ) -> dict:
        """上传 Excel/CSV/JSON 数据文件：导入 ClickHouse，同名文件覆盖式更新该表。"""
        await self._agent(agent_id, principal, write=True)
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValidationError("文件超过 20MB 上限")
        filename = _safe_name(file.filename or "data.csv")
        try:
            rows, fields, extra = parse_tabular_rows(raw, filename)
        except Exception as exc:
            raise ValidationError(str(exc)) from exc
        numeric = _numeric_stats(rows, fields)
        preview = json.dumps(rows[:5], ensure_ascii=False, default=str)[:2500]
        meta = {
            "file_ext": Path(filename).suffix.lower(),
            "rows": len(rows),
            "columns": len(fields),
            "fields": fields,
            "numeric_stats": numeric,
            "preview": preview,
            **extra,
        }
        rel = str(Path("agent_data") / agent_id / f"{int(time.time() * 1000)}_{filename}")
        target = _storage_root() / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

        settings = get_settings()
        ch_db = settings.clickhouse_db
        ch_table = _clickhouse_table_name(agent_id, filename)
        cfg = {
            "host": settings.clickhouse_host, "port": settings.clickhouse_port,
            "username": settings.clickhouse_user, "password": settings.clickhouse_password,
        }
        try:
            await import_rows_to_clickhouse(cfg, ch_db, ch_table, fields, rows, replace=True)
        except Exception as exc:
            raise ValidationError(f"导入 ClickHouse 失败：{str(exc)[:200]}") from exc

        meta.update({
            "field_meta": _initial_field_meta(fields, meta),
            "description": "",
            "size": len(raw),
            "table_count": 1,
            "original_filename": filename,
            "storage_backend": "clickhouse",
            "ch_database": ch_db,
            "ch_table": ch_table,
        })
        display_name = (name or "").strip()[:128] or Path(filename).stem[:128]
        existing_rows = (
            await self.db.execute(
                select(AgentDataSource).where(
                    AgentDataSource.agent_id == agent_id,
                    AgentDataSource.is_deleted.is_(False),
                    AgentDataSource.db_type == "clickhouse",
                )
            )
        ).scalars().all()
        src = next((s for s in existing_rows if (s.meta_json or {}).get("ch_table") == ch_table), None)
        if src is None:
            src = AgentDataSource(
                agent_id=agent_id,
                name=display_name,
                db_type="clickhouse",
                host=settings.clickhouse_host,
                port=settings.clickhouse_port,
                database=ch_db,
                username=settings.clickhouse_user,
                encrypted_password=encrypt_secret(cfg["password"]) if cfg["password"] else None,
                masked_password=_mask_password(cfg["password"]),
                file_path=rel,
                meta_json=meta,
                status="active",
                last_checked_at=datetime.now(timezone.utc),
                created_by=principal.user_id,
            )
            self.db.add(src)
            await self.db.commit()
            await self.db.refresh(src)
        else:
            prev_meta = src.meta_json or {}
            meta["description"] = str(prev_meta.get("description") or "")
            meta["field_meta"] = _initial_field_meta(fields, {
                "field_meta": {
                    f: {
                        **(prev_meta.get("field_meta") or {}).get(f, {}),
                        "label_zh": ((prev_meta.get("field_meta") or {}).get(f) or {}).get("label_zh")
                        or ((meta.get("field_meta") or {}).get(f) or {}).get("label_zh", ""),
                        "description": ((prev_meta.get("field_meta") or {}).get(f) or {}).get("description")
                        or ((meta.get("field_meta") or {}).get(f) or {}).get("description", ""),
                    }
                    for f in fields
                }
            })
            src.name = (name or "").strip()[:128] or src.name
            src.host = settings.clickhouse_host
            src.port = settings.clickhouse_port
            src.database = ch_db
            src.username = settings.clickhouse_user
            src.encrypted_password = encrypt_secret(cfg["password"]) if cfg["password"] else None
            src.masked_password = _mask_password(cfg["password"])
            src.file_path = rel
            src.meta_json = meta
            src.status = "active"
            src.last_error = None
            src.last_checked_at = datetime.now(timezone.utc)
            await self.db.commit()
            await self.db.refresh(src)
            await self._sync_file_resource_after_overwrite(agent_id, src, meta, fields, rows, numeric, preview)
        return self._serialize_source(src, 1, 0)

    async def _sync_file_resource_after_overwrite(
        self, agent_id: str, src: AgentDataSource, meta: dict, fields: list[str],
        rows: list[dict], numeric: dict, preview: str,
    ) -> None:
        """覆盖导入同名文件后，同步已创建的表模型（保留用户维护的数据描述与字段中文）。"""
        resources = await self._loaded_resources(agent_id, src.id)
        ch_db = meta["ch_database"]
        ch_table = meta["ch_table"]
        for res in resources:
            prev = res.meta_json or {}
            fm = _initial_field_meta(fields, {
                "field_meta": {
                    f: {
                        **(meta.get("field_meta") or {}).get(f, {}),
                        "label_zh": ((prev.get("field_meta") or {}).get(f) or {}).get("label_zh")
                        or ((meta.get("field_meta") or {}).get(f) or {}).get("label_zh", ""),
                        "description": ((prev.get("field_meta") or {}).get(f) or {}).get("description")
                        or ((meta.get("field_meta") or {}).get(f) or {}).get("description", ""),
                    }
                    for f in fields
                }
            })
            res.resource_type = "db"
            res.name = f"{ch_db}.{ch_table}"[:128]
            res.uri = f"db://{src.id}/{ch_db}.{ch_table}"
            res.meta_json = {
                **prev,
                "format": "db_table",
                "db_type": "clickhouse",
                "source_id": src.id,
                "source_name": src.name,
                "schema_name": ch_db,
                "table_name": ch_table,
                "display_name": prev.get("display_name") or src.name,
                "description": prev.get("description") or "",
                "fields": fields,
                "field_meta": fm,
                "rows": len(rows),
                "columns": len(fields),
                "numeric_stats": numeric,
                "preview": preview,
                "enabled": prev.get("enabled", True),
            }
        if resources:
            await self.db.commit()

    async def test_source_config(self, agent_id: str, cfg: dict[str, Any], principal: Principal) -> dict:
        await self._agent(agent_id, principal, write=True)
        if str(cfg.get("db_type") or "").lower() == "file":
            return {"ok": True, "latency_ms": 0, "database": cfg.get("name") or "本地文件", "table_count": 1, "mode": "import"}
        payload = {**cfg, "agent_id": agent_id}
        payload = await self._resolve_password(payload, principal)
        normalized = normalize_config(payload)
        if normalized["db_type"] == "hive":
            from app.agents.hive_connector import hive_probe

            probe = await hive_probe(normalized)
            probe["mode"] = "import"
            probe["message"] = "Hive 数仓连接成功：仅支持离线迁移导入 ClickHouse，不支持直连查询"
        else:
            probe = await test_connection(normalized)
        source_id = cfg.get("source_id")
        if source_id and probe.get("ok"):
            src = await self._source(agent_id, str(source_id), principal, write=True)
            src.meta_json = {
                **(src.meta_json or {}),
                "table_count": int(probe.get("table_count") or 0),
                **({"auth": normalized.get("auth") or ""} if normalized["db_type"] == "hive" else {}),
            }
            await self.db.commit()
        return probe

    async def create_source(self, agent_id: str, cfg: dict[str, Any], principal: Principal) -> dict:
        await self._agent(agent_id, principal, write=True)
        if str(cfg.get("db_type") or "").lower() == "file":
            raise ValidationError("本地文件数据源请通过文件上传接口创建")
        normalized = normalize_config(cfg)
        if normalized["db_type"] == "hive":
            from app.agents.hive_connector import hive_probe

            probe = await hive_probe(normalized)
        else:
            probe = await test_connection(normalized)
        table_count = int(probe.get("table_count") or 0)
        meta: dict[str, Any] = {
            "table_count": table_count,
            "access_mode": "import" if normalized["db_type"] in ("hive",) else "direct",
        }
        if normalized["db_type"] == "hive":
            meta["auth"] = normalized.get("auth") or ""
        src = AgentDataSource(
            agent_id=agent_id,
            name=str(cfg.get("name") or "").strip()[:128],
            db_type=normalized["db_type"],
            host=normalized["host"],
            port=normalized["port"],
            database=normalized["database"],
            username=normalized["username"],
            encrypted_password=encrypt_secret(normalized["password"]) if normalized["password"] else None,
            masked_password=_mask_password(normalized["password"]),
            file_path=normalized["file_path"],
            meta_json=meta,
            status="active",
            last_checked_at=datetime.now(timezone.utc),
            created_by=principal.user_id,
        )
        self.db.add(src)
        await self.db.commit()
        await self.db.refresh(src)
        return {**self._serialize_source(src, table_count, 0), "probe": probe}

    async def update_source(self, agent_id: str, source_id: str, cfg: dict[str, Any], principal: Principal) -> dict:
        src = await self._source(agent_id, source_id, principal, write=True)
        merged = {
            "name": cfg.get("name") if cfg.get("name") is not None else src.name,
            "db_type": cfg.get("db_type") or src.db_type,
            "host": cfg.get("host") if cfg.get("host") is not None else src.host,
            "port": cfg.get("port") if cfg.get("port") is not None else src.port,
            "database": cfg.get("database") if cfg.get("database") is not None else src.database,
            "username": cfg.get("username") if cfg.get("username") is not None else src.username,
            "password": cfg.get("password") or (decrypt_secret(src.encrypted_password) if src.encrypted_password else ""),
            "file_path": cfg.get("file_path") if cfg.get("file_path") is not None else src.file_path,
            "auth": cfg.get("auth") if cfg.get("auth") is not None else (src.meta_json or {}).get("auth"),
        }
        if src.db_type == "file":
            src.name = str(cfg.get("name") or src.name).strip()[:128]
            meta = {**(src.meta_json or {}), "table_count": 1}
            if cfg.get("description") is not None:
                meta["description"] = str(cfg["description"]).strip()[:500]
            src.meta_json = meta
            await self.db.commit()
            await self.db.refresh(src)
            return self._serialize_source(src, 1, 0)
        normalized = normalize_config(merged)
        probe = await test_connection(normalized)
        table_count = int(probe.get("table_count") or 0)
        src.name = str(merged["name"]).strip()[:128]
        src.db_type = normalized["db_type"]
        src.host = normalized["host"]
        src.port = normalized["port"]
        src.database = normalized["database"]
        src.username = normalized["username"]
        src.file_path = normalized["file_path"]
        if normalized["password"]:
            src.encrypted_password = encrypt_secret(normalized["password"])
            src.masked_password = _mask_password(normalized["password"])
        src.meta_json = {
            **(src.meta_json or {}),
            "table_count": table_count,
            "access_mode": "import" if normalized["db_type"] == "hive" else "direct",
            **({"auth": normalized.get("auth") or ""} if normalized["db_type"] == "hive" else {}),
        }
        src.status = "active"
        src.last_error = None
        src.last_checked_at = datetime.now(timezone.utc)
        await self.db.commit()
        await self.db.refresh(src)
        return {**self._serialize_source(src, table_count, 0), "probe": probe}

    async def delete_source(self, agent_id: str, source_id: str, principal: Principal) -> None:
        src = await self._source(agent_id, source_id, principal, write=True)
        await self.db.execute(
            delete(AgentResource).where(
                AgentResource.agent_id == agent_id, AgentResource.data_source_id == source_id
            )
        )
        await self.db.execute(delete(AgentDataSource).where(AgentDataSource.id == source_id))
        await self.db.commit()
        if src.db_type == "file" and src.file_path and src.file_path.startswith("agent_data/"):
            target = (_storage_root() / src.file_path).resolve()
            if target.is_relative_to(_storage_root()) and target.is_file():
                try:
                    target.unlink()
                except OSError:
                    pass
        if src.db_type == "hive":
            ch_tables = (src.meta_json or {}).get("ch_tables") or {}
            if ch_tables:
                try:
                    from app.agents.hive_import import drop_imported_tables

                    await drop_imported_tables(ch_tables)
                except Exception:
                    pass

    async def _loaded_resources(self, agent_id: str, source_id: str) -> list[AgentResource]:
        return (
            await self.db.execute(
                select(AgentResource).where(
                    AgentResource.agent_id == agent_id, AgentResource.data_source_id == source_id
                )
            )
        ).scalars().all()

    async def browse_tables(
        self, agent_id: str, source_id: str, keyword: str, schema: str, principal: Principal,
        page: int = 1, page_size: int = 10,
    ) -> dict:
        src = await self._source(agent_id, source_id, principal, write=False)
        meta = src.meta_json or {}
        if src.db_type == "file":
            name = Path(src.file_path or src.name).stem
            comment = str(meta.get("description") or "")
            kw = (keyword or "").strip().lower()
            if kw and kw not in name.lower() and kw not in comment.lower():
                tables = []
            else:
                tables = [{
                    "schema": "",
                    "name": name,
                    "full_name": name,
                    "comment": comment,
                    "columns": len(meta.get("fields") or []),
                    "estimated_rows": meta.get("rows"),
                }]
        elif src.db_type == "hive":
            # Hive 源仅展示已完成离线迁移、位于 ClickHouse 的数据表，供创建数据集
            kw = (keyword or "").strip().lower()
            tables = []
            for full_name, entry in (meta.get("ch_tables") or {}).items():
                ch_db = str(entry.get("ch_database") or "")
                ch_table = str(entry.get("ch_table") or "")
                if not ch_table:
                    continue
                hive_full = f"{entry.get('schema', '')}.{entry.get('name', full_name)}"
                comment = str(entry.get("comment") or "") or f"Hive {hive_full}（已迁移至 ClickHouse）"
                if kw and kw not in hive_full.lower() and kw not in ch_table.lower() and kw not in comment.lower():
                    continue
                tables.append({
                    "schema": ch_db,
                    "name": ch_table,
                    "full_name": f"{ch_db}.{ch_table}",
                    "comment": comment,
                    "columns": len(entry.get("columns") or []),
                    "estimated_rows": entry.get("rows"),
                    "hive_table": hive_full,
                })
        elif src.db_type == "clickhouse" and meta.get("storage_backend") == "clickhouse":
            ch_table = str(meta.get("ch_table") or "")
            tables = [
                t for t in await list_tables(self._config_of(src), keyword, src.database)
                if t["name"] == ch_table
            ]
        else:
            tables = await list_tables(self._config_of(src), keyword, schema)
        loaded = await self._loaded_resources(agent_id, source_id)
        loaded_keys = {
            f"{(r.meta_json or {}).get('schema_name', '')}.{(r.meta_json or {}).get('table_name', '')}"
            for r in loaded
        }
        for t in tables:
            t["loaded"] = t["full_name"] in loaded_keys
            t["model_id"] = next(
                (r.id for r in loaded
                 if (r.meta_json or {}).get("schema_name", "") == t["schema"]
                 and (r.meta_json or {}).get("table_name", "") == t["name"]),
                None,
            )
        # 服务端分页：表数量较多时只返回当前页，减少弹窗渲染压力
        page_size = max(1, min(int(page_size or 10), 100))
        total = len(tables)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(1, min(int(page or 1), total_pages))
        start = (page - 1) * page_size
        return {
            "source": self._serialize_source(src),
            "tables": tables[start:start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    async def browse_hive_tables(
        self, agent_id: str, source_id: str, keyword: str, schema: str,
        principal: Principal, page: int = 1, page_size: int = 10,
    ) -> dict:
        """浏览 Hive 源库表清单（供离线迁移选择），并标记各表是否已导入 ClickHouse。"""
        src = await self._source(agent_id, source_id, principal, write=False)
        if src.db_type != "hive":
            raise ValidationError("仅 Hive 数仓数据源支持离线迁移")
        from app.agents.hive_connector import hive_list_tables

        db = (schema or "").strip() or src.database or "default"
        try:
            tables = await hive_list_tables(self._config_of(src), keyword, db)
        except Exception as exc:
            raise ValidationError(f"读取 Hive 表清单失败：{str(exc)[:200]}") from exc
        ch_tables = (src.meta_json or {}).get("ch_tables") or {}
        imported_map = {
            f"{entry.get('schema', '')}.{entry.get('name', '')}": entry for entry in ch_tables.values()
        }
        for t in tables:
            entry = imported_map.get(t["full_name"])
            t["imported"] = bool(entry)
            t["ch_table"] = (entry or {}).get("ch_table")
            t["imported_rows"] = int((entry or {}).get("rows") or 0)
            t["imported_partitions"] = int((entry or {}).get("partitions") or 0)
            t["imported_at"] = (entry or {}).get("imported_at")
        page_size = max(1, min(int(page_size or 10), 100))
        total = len(tables)
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = max(1, min(int(page or 1), total_pages))
        start = (page - 1) * page_size
        return {
            "source": self._serialize_source(src),
            "databases": await self._hive_databases(src),
            "schema": db,
            "tables": tables[start:start + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    async def _hive_databases(self, src: AgentDataSource) -> list[str]:
        from app.agents.hive_connector import HiveClient

        client = HiveClient(self._config_of(src))
        try:
            await client.connect()
            dbs = await client.list_databases()
            return dbs[:200]
        except Exception:
            return [src.database or "default"]
        finally:
            await client.close()

    async def hive_table_partitions(
        self, agent_id: str, source_id: str, schema: str, table: str, principal: Principal
    ) -> dict:
        src = await self._source(agent_id, source_id, principal, write=False)
        from app.agents.hive_connector import hive_partitions

        if not table.strip():
            raise ValidationError("请指定 Hive 表名")
        try:
            info = await hive_partitions(self._config_of(src), schema or src.database or "default", table.strip())
        except Exception as exc:
            raise ValidationError(f"读取 Hive 分区信息失败：{str(exc)[:200]}") from exc
        partitions = info.get("partitions") or []
        # 分区列表可能很多：最多返回 5000 条，前端以字段+范围为主
        return {
            "partition_columns": info.get("partition_columns") or [],
            "partitions": partitions[:5000],
            "total": int(info.get("count") or len(partitions)),
        }

    async def create_hive_import(
        self, agent_id: str, source_id: str, payload: dict[str, Any], principal: Principal
    ) -> dict:
        src = await self._source(agent_id, source_id, principal, write=True)
        from app.agents.hive_import import create_import_job

        return await create_import_job(self.db, agent_id, src, payload, principal.user_id)

    async def list_hive_imports(
        self, agent_id: str, source_id: str, principal: Principal, limit: int = 20
    ) -> list[dict]:
        await self._source(agent_id, source_id, principal, write=False)
        from app.agents.hive_import import list_import_jobs

        return await list_import_jobs(self.db, agent_id, source_id, limit)

    async def _load_file_table(
        self, agent_id: str, src: AgentDataSource, description: str | None, principal: Principal
    ) -> dict:
        """把本地文件数据源生成/更新为一张数据表模型。"""
        meta = src.meta_json or {}
        existing = await self._loaded_resources(agent_id, src.id)
        res = existing[0] if existing else None
        prev_meta = (res.meta_json or {}) if res else {}
        merged = {
            "format": meta.get("format") or "csv",
            "source_id": src.id,
            "source_name": src.name,
            "display_name": src.name,
            "description": (description if description is not None else str(
                prev_meta.get("description") or meta.get("description") or ""
            ))[:500],
            "fields": meta.get("fields") or [],
            "field_meta": _initial_field_meta(meta.get("fields") or [], {
                "field_meta": {
                    name: {
                        **(meta.get("field_meta") or {}).get(name, {}),
                        "label_zh": ((prev_meta.get("field_meta") or {}).get(name) or {}).get("label_zh")
                        or ((meta.get("field_meta") or {}).get(name) or {}).get("label_zh", ""),
                        "description": ((prev_meta.get("field_meta") or {}).get(name) or {}).get("description")
                        or ((meta.get("field_meta") or {}).get(name) or {}).get("description", ""),
                    }
                    for name in (meta.get("fields") or [])
                }
            }),
            "rows": meta.get("rows", 0),
            "columns": meta.get("columns", len(meta.get("fields") or [])),
            "numeric_stats": meta.get("numeric_stats") or {},
            "preview": meta.get("preview") or "",
            "enabled": True,
        }
        if res is None:
            res = AgentResource(
                agent_id=agent_id,
                data_source_id=src.id,
                resource_type="file",
                name=src.name[:128],
                uri=src.file_path or "",
                meta_json=merged,
                created_by=principal.user_id,
            )
            self.db.add(res)
        else:
            res.name = src.name[:128]
            res.uri = src.file_path or ""
            res.meta_json = merged
        await self.db.commit()
        await self.db.refresh(res)
        return self._serialize_resource(res)

    async def _load_hive_resources(
        self, agent_id: str, src: AgentDataSource, tables: list[Any],
        description: str | None, principal: Principal,
    ) -> list[dict]:
        """从 Hive 已迁移至 ClickHouse 的数据表生成/刷新表模型。"""
        meta = src.meta_json or {}
        ch_tables: dict[str, Any] = meta.get("ch_tables") or {}
        if not ch_tables:
            raise ValidationError("该 Hive 数据源尚未完成离线迁移导入，请先执行「离线导入」")
        refs: list[tuple[str, str]] = []
        for ref in tables or []:
            if isinstance(ref, dict):
                schema = str(ref.get("schema") or ref.get("schema_name") or "").strip()
                name = str(ref.get("name") or "").strip()
            else:
                schema = str(getattr(ref, "schema_name", "") or "").strip()
                name = str(getattr(ref, "name", "") or "").strip()
            if schema and name:
                refs.append((schema, name))
        entries: list[tuple[str, dict]] = []
        for full_name, entry in ch_tables.items():
            if tables:
                matched = any(
                    (s == entry.get("ch_database") and n == entry.get("ch_table"))
                    or (s == entry.get("schema") and n == entry.get("name"))
                    for s, n in refs
                )
                if not matched:
                    continue
            entries.append((full_name, entry))
        if not entries:
            raise ValidationError("未匹配到已迁移的 ClickHouse 数据表，请先完成离线导入")
        ch_cfg = clickhouse_internal_config()
        existing = await self._loaded_resources(agent_id, src.id)
        by_key = {
            f"{(r.meta_json or {}).get('schema_name', '')}.{(r.meta_json or {}).get('table_name', '')}": r
            for r in existing
        }
        saved: list[AgentResource] = []
        errors: list[str] = []
        for full_name, entry in entries:
            ch_db = str(entry.get("ch_database") or "")
            ch_table = str(entry.get("ch_table") or "")
            if not ch_db or not ch_table:
                continue
            try:
                info = await load_table(ch_cfg, ch_db, ch_table)
            except Exception as exc:
                errors.append(f"{ch_table}: {str(exc)[:120]}")
                continue
            fields = info["fields"]
            field_names = [f["name"] for f in fields]
            key = f"{ch_db}.{ch_table}"
            prev_meta = (by_key.get(key).meta_json or {}) if by_key.get(key) else {}
            hive_schema = str(entry.get("schema") or "")
            hive_table = str(entry.get("name") or full_name)
            display = f"{hive_schema}.{hive_table}" if hive_schema else hive_table
            table_desc = description if description is not None else (
                prev_meta.get("description") or entry.get("comment") or info.get("comment")
                or f"Hive {display} 离线迁移至 ClickHouse"
            )
            resource_meta = {
                "format": "db_table",
                "db_type": "clickhouse",
                "storage_backend": "clickhouse",
                "source_id": src.id,
                "source_name": src.name,
                "schema_name": ch_db,
                "table_name": ch_table,
                "hive_schema": hive_schema,
                "hive_table": hive_table,
                "hive_full_name": display,
                "source_comment": entry.get("comment") or info.get("comment", ""),
                "display_name": prev_meta.get("display_name") or display,
                "description": str(table_desc)[:500],
                "fields": field_names,
                "field_meta": _initial_field_meta(field_names, {
                    "field_meta": {
                        f["name"]: {
                            **f,
                            "label_zh": ((prev_meta.get("field_meta") or {}).get(f["name"]) or {}).get("label_zh", ""),
                            "description": ((prev_meta.get("field_meta") or {}).get(f["name"]) or {}).get("description", ""),
                        }
                        for f in fields
                    }
                }),
                "rows": entry.get("rows") if entry.get("rows") is not None else info.get("rows"),
                "columns": len(field_names),
                "sample": json.dumps(info.get("sample", []), ensure_ascii=False, default=str)[:2500],
                "enabled": prev_meta.get("enabled", True),
            }
            res = by_key.get(key)
            if res is None:
                res = AgentResource(
                    agent_id=agent_id,
                    data_source_id=src.id,
                    resource_type="db",
                    name=display[:128],
                    uri=f"db://{src.id}/{ch_db}.{ch_table}",
                    meta_json=resource_meta,
                    created_by=principal.user_id,
                )
                self.db.add(res)
            else:
                res.resource_type = "db"
                res.name = display[:128]
                res.uri = f"db://{src.id}/{ch_db}.{ch_table}"
                res.meta_json = {**prev_meta, **resource_meta,
                                 "description": prev_meta.get("description") if description is None and prev_meta.get("description") else resource_meta["description"],
                                 "display_name": prev_meta.get("display_name") or display}
            saved.append(res)
        src.last_checked_at = datetime.now(timezone.utc)
        src.status = "active" if not errors else "error"
        src.last_error = "; ".join(errors) or None
        await self.db.commit()
        for r in saved:
            await self.db.refresh(r)
        return [self._serialize_resource(r) for r in saved]

    async def load_tables(
        self, agent_id: str, source_id: str, tables: list[Any], description: str | None = None,
        principal: Principal | None = None,
    ) -> list[dict]:
        src = await self._source(agent_id, source_id, principal, write=True)
        if src.db_type == "file":
            return [await self._load_file_table(agent_id, src, description, principal)]
        if src.db_type == "hive":
            return await self._load_hive_resources(agent_id, src, tables, description, principal)
        src_meta = src.meta_json or {}
        if src.db_type == "clickhouse" and src_meta.get("storage_backend") == "clickhouse" and not tables:
            from app.agents.schemas import TableRef
            tables = [TableRef(schema=src.database or "", name=str(src_meta.get("ch_table") or ""))]
        cfg = self._config_of(src)
        existing = (
            await self.db.execute(
                select(AgentResource).where(
                    AgentResource.agent_id == agent_id, AgentResource.data_source_id == source_id
                )
            )
        ).scalars().all()
        by_key = {
            f"{(r.meta_json or {}).get('schema_name', '')}.{(r.meta_json or {}).get('table_name', '')}": r
            for r in existing
        }
        saved: list[dict] = []
        errors: list[str] = []
        for ref in tables:
            if isinstance(ref, dict):
                schema = str(ref.get("schema") or ref.get("schema_name") or "").strip()
                name = str(ref.get("name") or "").strip()
            else:
                schema = str(getattr(ref, "schema_name", "") or "").strip()
                name = str(getattr(ref, "name", "") or "").strip()
            if not name:
                continue
            try:
                info = await load_table(cfg, schema, name)
            except Exception as exc:
                errors.append(f"{name}: {str(exc)[:120]}")
                continue
            fields = info["fields"]
            field_names = [f["name"] for f in fields]
            key = f"{schema}.{name}"
            prev_meta = (by_key.get(key).meta_json or {}) if by_key.get(key) else {}
            table_desc = description if description is not None else (
                prev_meta.get("description") or info.get("comment", "")
            )
            meta = {
                "format": "db_table",
                "db_type": src.db_type,
                "source_id": src.id,
                "source_name": src.name,
                "schema_name": schema,
                "table_name": name,
                "source_comment": info.get("comment", ""),
                "display_name": prev_meta.get("display_name") or info.get("comment") or name,
                "description": str(table_desc)[:500],
                "fields": field_names,
                "field_meta": _initial_field_meta(field_names, {
                    "field_meta": {
                        f["name"]: {
                            **f,
                            "label_zh": ((prev_meta.get("field_meta") or {}).get(f["name"]) or {}).get("label_zh", ""),
                            "description": ((prev_meta.get("field_meta") or {}).get(f["name"]) or {}).get("description", ""),
                        }
                        for f in fields
                    }
                }),
                "rows": info.get("rows"),
                "sample": json.dumps(info.get("sample", []), ensure_ascii=False, default=str)[:2500],
                "enabled": True,
            }
            display = f"{schema}.{name}" if schema else name
            res = by_key.get(key)
            if res is None:
                res = AgentResource(
                    agent_id=agent_id,
                    data_source_id=src.id,
                    resource_type="db",
                    name=display[:128],
                    uri=f"db://{src.id}/{display}",
                    meta_json=meta,
                    created_by=principal.user_id,
                )
                self.db.add(res)
            else:
                res.meta_json = meta
                res.uri = f"db://{src.id}/{display}"
            saved.append(res)
        src.last_checked_at = datetime.now(timezone.utc)
        src.status = "active" if not errors else "error"
        src.last_error = "; ".join(errors) or None
        await self.db.commit()
        for r in saved:
            await self.db.refresh(r)
        return [self._serialize_resource(r) for r in saved]

    async def get_resource(self, agent_id: str, resource_id: str, principal: Principal) -> AgentResource:
        await self._agent(agent_id, principal, write=False)
        res = await self.db.get(AgentResource, resource_id)
        if not res or res.agent_id != agent_id:
            raise NotFoundError("表模型不存在")
        return res

    async def update_field_labels(
        self, agent_id: str, resource_id: str, fields: list[Any], principal: Principal
    ) -> dict:
        res = await self.get_resource(agent_id, resource_id, principal)
        await self._agent(agent_id, principal, write=True)
        meta = dict(res.meta_json or {})
        field_meta = dict(meta.get("field_meta") or {})
        known = set(meta.get("fields") or [])
        for item in fields:
            name = str(getattr(item, "name", "") or "").strip()
            if name not in known:
                continue
            current = dict(field_meta.get(name) or {})
            current["label_zh"] = str(getattr(item, "label_zh", "") or "").strip()[:128]
            current["description"] = str(getattr(item, "description", "") or "").strip()[:500]
            field_meta[name] = current
        meta["field_meta"] = field_meta
        res.meta_json = meta
        await self.db.commit()
        await self.db.refresh(res)
        return self._serialize_resource(res)

    async def update_resource_settings(
        self, agent_id: str, resource_id: str, body: Any, principal: Principal
    ) -> dict:
        res = await self.get_resource(agent_id, resource_id, principal)
        await self._agent(agent_id, principal, write=True)
        meta = dict(res.meta_json or {})
        if getattr(body, "display_name", None):
            meta["display_name"] = body.display_name.strip()[:160]
        if getattr(body, "description", None) is not None:
            meta["description"] = body.description.strip()[:500]
        if getattr(body, "enabled", None) is not None:
            meta["enabled"] = bool(body.enabled)
        res.meta_json = meta
        await self.db.commit()
        await self.db.refresh(res)
        return self._serialize_resource(res)

    async def preview_resource(self, agent_id: str, resource_id: str, body: Any, principal: Principal) -> dict:
        """平台内只读预览数据表：最多 1000 行，支持分页与字段白名单筛选。"""
        await self._agent(agent_id, principal, write=False)
        res = await self.db.get(AgentResource, resource_id)
        if not res or res.agent_id != agent_id:
            raise NotFoundError("数据表不存在")
        meta = res.meta_json or {}
        if meta.get("enabled") is False:
            raise ForbiddenError("该数据表已停用")
        source_id = res.data_source_id or meta.get("source_id")
        if meta.get("storage_backend") == "clickhouse":
            cfg = clickhouse_internal_config()
        elif source_id:
            src = await self._source(agent_id, str(source_id), principal, write=False)
            cfg = self._data_config_of(src)
        else:
            # 兼容早期直接上传生成的文件表模型
            rel = res.uri or ""
            if not rel.startswith("agent_data/"):
                raise ValidationError("该数据表没有关联数据源")
            cfg = {"db_type": "file", "file_path": str((_storage_root() / rel).resolve())}
        allowed = list(meta.get("fields") or [])
        conditions = [
            {"field": str(c.field), "op": str(c.op), "value": c.value}
            for c in (getattr(body, "conditions", None) or [])
        ]
        page = max(1, int(getattr(body, "page", 1) or 1))
        page_size = max(1, min(100, int(getattr(body, "page_size", 50) or 50)))
        max_rows = 1000
        offset = (page - 1) * page_size
        fm = meta.get("field_meta") or {}
        labels = {
            name: (str((fm.get(name) or {}).get("label_zh") or "") if isinstance(fm, dict) else "")
            for name in allowed
        }
        if offset >= max_rows:
            return {
                "columns": allowed, "field_labels": labels, "rows": [], "total": max_rows,
                "raw_total": max_rows, "page": page, "page_size": page_size,
                "total_pages": 1, "max_rows": max_rows, "truncated": False,
            }
        result = await query_table(
            cfg, str(meta.get("schema_name") or ""), str(meta.get("table_name") or ""),
            allowed, None, conditions, min(page_size, max_rows - offset), offset,
        )
        raw_total = int(result.get("total") or 0)
        total = min(raw_total, max_rows)
        return {
            "columns": result["columns"],
            "field_labels": {k: labels.get(k, "") for k in result["columns"]},
            "rows": result["rows"],
            "total": total,
            "raw_total": raw_total,
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, math.ceil(total / page_size)),
            "max_rows": max_rows,
            "truncated": raw_total > max_rows,
        }

    # ------------------------------------------------------------------ #
    # Agent 知识库：PDF/MD 导入 + 手动输入
    # ------------------------------------------------------------------ #
    async def list_knowledge(self, agent_id: str, principal: Principal) -> list[dict]:
        await self._agent(agent_id, principal, write=False)
        rows = (
            await self.db.execute(
                select(AgentKnowledge)
                .where(AgentKnowledge.agent_id == agent_id, AgentKnowledge.is_deleted.is_(False))
                .order_by(AgentKnowledge.created_at.desc())
            )
        ).scalars().all()
        return [self._serialize_knowledge(k) for k in rows]

    async def add_manual_knowledge(self, agent_id: str, title: str, content: str, principal: Principal) -> dict:
        await self._agent(agent_id, principal, write=True)
        title = (title or "").strip()[:255]
        content = (content or "").strip()
        if not title or not content:
            raise ValidationError("标题与知识内容不能为空")
        obj = AgentKnowledge(
            agent_id=agent_id,
            title=title,
            source_type="manual",
            knowledge_type="business",
            content=content,
            chunk_count=len(split_chunks(content)),
            created_by=principal.user_id,
            meta_json={"chars": len(content)},
        )
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return self._serialize_knowledge(obj)

    async def upload_knowledge(
        self, agent_id: str, file: UploadFile, principal: Principal, knowledge_type: str = "business"
    ) -> dict:
        await self._agent(agent_id, principal, write=True)
        knowledge_type = (knowledge_type or "business").strip().lower()
        if knowledge_type not in ("template", "business"):
            raise ValidationError("知识类型仅支持报告模板（template）或业务知识（business）")
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValidationError("文件超过 20MB 上限")
        filename = _safe_name(file.filename or "knowledge.md")
        try:
            text, source_type = parse_document_text(raw, filename)
        except Exception as exc:
            raise ValidationError(str(exc)) from exc
        if not text:
            raise ValidationError("文档未解析出可读文本")
        rel = str(Path("agent_knowledge") / agent_id / f"{knowledge_type}_{int(time.time())}_{filename}")
        target = _storage_root() / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        title = Path(filename).stem[:255]
        obj = AgentKnowledge(
            agent_id=agent_id,
            title=title,
            source_type=source_type,
            knowledge_type=knowledge_type,
            source_file=rel,
            content=text,
            chunk_count=len(split_chunks(text)),
            meta_json={
                "chars": len(text), "file_name": filename, "bytes": len(raw),
                "knowledge_type": knowledge_type,
            },
            created_by=principal.user_id,
        )
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return self._serialize_knowledge(obj)

    async def update_knowledge(
        self, agent_id: str, item_id: str, title: str | None, content: str | None,
        principal: Principal, knowledge_type: str | None = None,
    ) -> dict:
        await self._agent(agent_id, principal, write=True)
        obj = await self.db.get(AgentKnowledge, item_id)
        if not obj or obj.agent_id != agent_id or obj.is_deleted:
            raise NotFoundError("知识条目不存在")
        if title and title.strip():
            obj.title = title.strip()[:255]
        if content and content.strip():
            obj.content = content.strip()
            obj.chunk_count = len(split_chunks(obj.content))
            obj.meta_json = {**(obj.meta_json or {}), "chars": len(obj.content)}
        if knowledge_type:
            normalized = knowledge_type.strip().lower()
            if normalized not in ("template", "business"):
                raise ValidationError("知识类型仅支持报告模板（template）或业务知识（business）")
            obj.knowledge_type = normalized
            obj.meta_json = {**(obj.meta_json or {}), "knowledge_type": normalized}
        await self.db.commit()
        await self.db.refresh(obj)
        return self._serialize_knowledge(obj)

    async def delete_knowledge(self, agent_id: str, item_id: str, principal: Principal) -> None:
        await self._agent(agent_id, principal, write=True)
        obj = await self.db.get(AgentKnowledge, item_id)
        if not obj or obj.agent_id != agent_id or obj.is_deleted:
            raise NotFoundError("知识条目不存在")
        rel = obj.source_file or ""
        await self.db.execute(delete(AgentKnowledge).where(AgentKnowledge.id == item_id))
        await self.db.commit()
        if rel.startswith("agent_knowledge/"):
            target = (_storage_root() / rel).resolve()
            if target.is_relative_to(_storage_root()) and target.is_file():
                try:
                    target.unlink()
                except OSError:
                    pass

    @staticmethod
    def _serialize_knowledge(k: AgentKnowledge) -> dict:
        meta = k.meta_json or {}
        return {
            "id": k.id,
            "agent_id": k.agent_id,
            "title": k.title,
            "source_type": k.source_type,
            "knowledge_type": getattr(k, "knowledge_type", "business") or "business",
            "source_file": k.source_file,
            "file_name": meta.get("file_name") or (Path(k.source_file).name if k.source_file else ""),
            "content": k.content,
            "chunk_count": k.chunk_count,
            "chars": meta.get("chars", len(k.content or "")),
            "created_at": k.created_at.isoformat(),
            "updated_at": k.updated_at.isoformat(),
        }
