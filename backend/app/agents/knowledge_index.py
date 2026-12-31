"""Agent 知识库检索：报告模板注入 + 业务知识语义相似度索引。

业务知识采用本地可解释的中文友好向量索引：将文本切分为片段，
以汉字二元组 + 英文/数字词项构建 TF-IDF 向量，用余弦相似度检索与用户问题最相关的片段；
无需外部嵌入服务即可离线运行，并带相关性阈值，仅在真正相关时注入模型上下文。
"""
from __future__ import annotations

import math
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentKnowledge

WORD_RE = re.compile(r"[a-zA-Z0-9_]{2,}")
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
STOP_TOKENS = {
    "什么", "怎么", "如何", "是否", "请问", "可以", "我们", "这个", "那个", "哪些", "一下",
    "以及", "相关", "关于", "需要", "进行", "问题", "情况", "时候", "多少", "有哪", "帮我",
    "告诉", "介绍", "说明", "一个", "一些", "现在", "目前", "具体", "能够", "因为", "所以",
}

CHUNK_SIZE = 650
CHUNK_OVERLAP = 80
MAX_TEMPLATE_CHARS = 12000
MAX_TEMPLATE_SINGLE_CHARS = 6000
MAX_BUSINESS_CHARS = 4200
MIN_SEMANTIC_SCORE = 0.06


def tokenize(text: str) -> list[str]:
    """中文二元组 + 英文/数字词项，适合无分词依赖的中文相似度计算。"""
    raw = (text or "").lower()
    tokens = [w for w in WORD_RE.findall(raw) if len(w) >= 2]
    for seg in CJK_RE.findall(raw):
        if len(seg) == 1:
            if seg not in "的了吗呢吧啊和与及及或是有在不也就都还":
                tokens.append(seg)
            continue
        tokens.extend(seg[i:i + 2] for i in range(len(seg) - 1))
    return [t for t in tokens if t not in STOP_TOKENS]


def split_knowledge_chunks(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    normalized = re.sub(r"\r\n?", "\n", text or "").strip()
    if not normalized:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", normalized) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        while len(para) > size:
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.append(para[:size])
            para = para[size - overlap:]
        if len(buf) + len(para) + 1 <= size:
            buf = f"{buf}\n{para}".strip()
        else:
            if buf:
                chunks.append(buf)
            buf = para
    if buf:
        chunks.append(buf)
    return chunks


def rank_chunks(
    items: list[dict],
    query: str,
    *,
    top_k: int = 4,
    min_score: float = MIN_SEMANTIC_SCORE,
    max_chars: int = MAX_BUSINESS_CHARS,
) -> list[dict]:
    """对知识条目分块后按 TF-IDF 余弦相似度排序，返回相关性达标的 top_k 片段。"""
    q_tokens = tokenize(query)
    if not q_tokens or not items:
        return []
    chunks: list[dict] = []
    for item in items:
        title = str(item.get("title") or "")
        content = str(item.get("content") or "")
        for idx, chunk in enumerate(split_knowledge_chunks(content) or ([content] if content.strip() else [])):
            # 标题重复计入以提升标题命中权重
            tokens = tokenize(f"{title} {title} {chunk}")
            if not tokens:
                continue
            chunks.append({
                "id": item.get("id"),
                "title": title,
                "content": chunk,
                "source_type": item.get("source_type") or "manual",
                "knowledge_type": item.get("knowledge_type") or "business",
                "chunk_index": idx,
                "tokens": tokens,
            })
    if not chunks:
        return []
    n_docs = len(chunks)
    df: Counter[str] = Counter()
    for c in chunks:
        df.update(set(c["tokens"]))

    def idf(token: str) -> float:
        return math.log((n_docs + 1) / (df.get(token, 0) + 1)) + 1.0

    def vectorize(tokens: list[str]) -> tuple[dict[str, float], float]:
        tf = Counter(tokens)
        total = max(1, len(tokens))
        vec = {t: (cnt / total) * idf(t) for t, cnt in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return vec, norm

    q_vec, q_norm = vectorize(q_tokens)
    q_set = set(q_tokens)
    scored: list[dict] = []
    for c in chunks:
        shared = q_set & set(c["tokens"])
        if not shared:
            continue
        c_vec, c_norm = vectorize(c["tokens"])
        dot = sum(q_vec[t] * c_vec.get(t, 0.0) for t in q_vec)
        score = dot / (q_norm * c_norm)
        # 标题直接命中额外加权（如问题中出现知识标题中的关键业务词）
        title_shared = q_set & set(tokenize(c["title"]))
        if title_shared:
            score += min(0.18, 0.06 * len(title_shared))
        if score >= min_score:
            scored.append({**{k: v for k, v in c.items() if k != "tokens"}, "score": round(score, 4)})
    scored.sort(key=lambda x: (-x["score"], x["chunk_index"]))
    hits: list[dict] = []
    used = 0
    seen: set[tuple[str, int]] = set()
    for hit in scored:
        key = (str(hit["id"]), int(hit["chunk_index"]))
        if key in seen:
            continue
        seen.add(key)
        if len(hits) >= top_k or used >= max_chars:
            break
        room = max_chars - used
        if room < 120:
            break
        text = hit["content"][:room]
        used += len(text)
        hits.append({**hit, "content": text})
    return hits


async def build_knowledge_context(db: AsyncSession, agent_id: str, question: str) -> str:
    """装配当前 Agent 的知识上下文：报告模板全量注入，业务知识按问题语义相似度检索注入。"""
    rows = (
        await db.execute(
            select(AgentKnowledge)
            .where(AgentKnowledge.agent_id == agent_id, AgentKnowledge.is_deleted.is_(False))
            .order_by(AgentKnowledge.updated_at.desc())
            .limit(200)
        )
    ).scalars().all()
    if not rows:
        return ""
    templates = [k for k in rows if (getattr(k, "knowledge_type", "business") or "business") == "template"]
    business = [k for k in rows if (getattr(k, "knowledge_type", "business") or "business") != "template"]
    parts: list[str] = []
    if templates:
        blocks: list[str] = []
        used = 0
        for k in templates[:4]:
            text = (k.content or "").strip()
            if not text:
                continue
            room = min(MAX_TEMPLATE_SINGLE_CHARS, MAX_TEMPLATE_CHARS - used)
            if room < 200:
                break
            snippet = text[:room]
            used += len(snippet)
            blocks.append(f"### 模板：{k.title}\n{snippet}")
        if blocks:
            parts.append(
                "【报告模板 · 最高优先级】用户已上传报告模板。最终答复（报告正文）必须严格遵循以下模板的章节结构、"
                "标题层级、表格与写作风格，用真实工具结果与分析结论填充对应章节；禁止保留空白占位符、禁止输出模板说明文字、"
                "禁止编造无依据的数据；若模板中的某些章节缺少数据支撑，请明确说明数据缺口：\n\n"
                + "\n\n".join(blocks)
            )
    if business:
        hits = rank_chunks(
            [
                {
                    "id": k.id,
                    "title": k.title,
                    "content": k.content or "",
                    "source_type": k.source_type,
                    "knowledge_type": "business",
                }
                for k in business
            ],
            question,
            top_k=4,
            max_chars=MAX_BUSINESS_CHARS,
        )
        if hits:
            blocks = [
                f"[{i}] 《{h['title']}》（语义相似度 {h['score']:.2f}）\n{h['content']}"
                for i, h in enumerate(hits, start=1)
            ]
            parts.append(
                "【相关业务知识】依据用户问题从业务知识库语义相似索引中检索到以下相关条目。"
                "仅在确实与问题相关时采用，作为指标口径、定义、业务规则与判断依据；与问题无关的内容请忽略，"
                "不要向用户暴露检索分数或索引细节：\n\n"
                + "\n\n".join(blocks)
            )
        else:
            parts.append(
                "【业务知识】当前问题未命中高相关业务知识条目；如回答涉及业务口径、定义或规则，"
                "可调用 search_agent_knowledge 工具进一步检索。"
            )
    return "\n\n".join(parts)
