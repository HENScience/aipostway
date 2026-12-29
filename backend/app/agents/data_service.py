"""Agent 数据接入（Excel/CSV）与 Agent 专属知识库（PDF/MD/手动输入）服务。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.data_parser import MAX_UPLOAD_BYTES, parse_document_text, parse_tabular_file, split_chunks
from app.core.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.models import Agent, AgentKnowledge, AgentResource
from app.shared.deps import Principal


def _storage_root() -> Path:
    return Path(get_settings().storage_dir).resolve()


def _safe_name(name: str) -> str:
    clean = Path(name or "unnamed").name
    clean = re.sub(r"[^\w\u4e00-\u9fff.\-]+", "_", clean).strip("._")
    return clean or "unnamed"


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
        return {
            "id": res.id,
            "agent_id": res.agent_id,
            "resource_type": res.resource_type,
            "name": res.name,
            "uri": res.uri,
            "rows": meta.get("rows", 0),
            "columns": meta.get("columns", 0),
            "fields": meta.get("fields", []),
            "format": meta.get("format", ""),
            "sheet": meta.get("sheet", ""),
            "numeric_stats": meta.get("numeric_stats", {}),
            "preview": meta.get("preview", ""),
            "size": (_storage_root() / res.uri).stat().st_size if res.uri and (_storage_root() / res.uri).exists() else 0,
            "created_at": res.created_at.isoformat(),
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
            content=content,
            chunk_count=len(split_chunks(content)),
            created_by=principal.user_id,
            meta_json={"chars": len(content)},
        )
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return self._serialize_knowledge(obj)

    async def upload_knowledge(self, agent_id: str, file: UploadFile, principal: Principal) -> dict:
        await self._agent(agent_id, principal, write=True)
        raw = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValidationError("文件超过 20MB 上限")
        filename = _safe_name(file.filename or "template.md")
        try:
            text, source_type = parse_document_text(raw, filename)
        except Exception as exc:
            raise ValidationError(str(exc)) from exc
        if not text:
            raise ValidationError("文档未解析出可读文本")
        rel = str(Path("agent_knowledge") / agent_id / filename)
        target = _storage_root() / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        title = Path(filename).stem[:255]
        obj = AgentKnowledge(
            agent_id=agent_id,
            title=title,
            source_type=source_type,
            source_file=rel,
            content=text,
            chunk_count=len(split_chunks(text)),
            meta_json={"chars": len(text), "file_name": filename, "bytes": len(raw)},
            created_by=principal.user_id,
        )
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
        return self._serialize_knowledge(obj)

    async def update_knowledge(self, agent_id: str, item_id: str, title: str, content: str, principal: Principal) -> dict:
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
        return {
            "id": k.id,
            "agent_id": k.agent_id,
            "title": k.title,
            "source_type": k.source_type,
            "source_file": k.source_file,
            "content": k.content,
            "chunk_count": k.chunk_count,
            "chars": (k.meta_json or {}).get("chars", len(k.content or "")),
            "created_at": k.created_at.isoformat(),
            "updated_at": k.updated_at.isoformat(),
        }
