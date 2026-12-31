import { useEffect, useRef, useState } from 'react';
import {
  ChevronDown, ChevronLeft, ChevronRight, Code2, ExternalLink, Loader2, Table,
} from 'lucide-react';
import type { AgentStep } from '../api/types';
import { firstReportLink, renderLinkedText } from './ReportMarkdown';

const ROUND_TITLE_RE = /^第\s*\d+\s*轮推理\s*·\s*(.*)$/;
const LEGACY_TITLE_RE = /^(Python|Bash|Write|Read|List|Calc|Search|MCP|HTTP|Analyze|Skill)\s*·\s*(.*)$/;
const SQL_TOOLS = new Set(['generate_semantic_sql', 'query_dataset_sql']);
const RESULT_TABLE_TOOLS = new Set(['query_dataset_sql', 'query_data_table']);
const RESULT_PAGE_SIZE = 15;

type SqlTrace = { semantic: string; executable: string; dialect: string };
type ResultColumn = { name: string; label: string; description: string; dataType: string };
type QueryResult = {
  columns: ResultColumn[];
  rows: Record<string, unknown>[];
  count: number;
  truncated: boolean;
  rowsOmitted: number;
};

function parseToolJson(raw: string): Record<string, unknown> | null {
  const text = (raw || '').trim();
  if (!text) return null;
  const match = /^[A-Za-z0-9_]+\((\{[\s\S]*\})\)$/.exec(text);
  const body = match ? match[1] : text;
  if (!body.startsWith('{')) return null;
  try {
    const obj = JSON.parse(body);
    return obj && typeof obj === 'object' ? obj as Record<string, unknown> : null;
  } catch {
    return null;
  }
}

function toolNameOf(step: Pick<AgentStep, 'tool_name' | 'action'>): string {
  return step.tool_name || /^([A-Za-z0-9_]+)\(/.exec(step.action || '')?.[1] || '';
}

/** 从工具调用参数与执行结果中提取语义 SQL / 实际执行 SQL，供前端直接展示查询逻辑。 */
function extractSql(step: Pick<AgentStep, 'tool_name' | 'action' | 'observation'>): SqlTrace {
  const name = toolNameOf(step);
  if (!SQL_TOOLS.has(name)) return { semantic: '', executable: '', dialect: '' };
  const fromAction = parseToolJson(step.action || '') || {};
  const fromObs = parseToolJson(step.observation || '') || {};
  let dialect = String(fromObs.dialect || fromObs.dialect_label || fromObs.db_type || '').trim();
  // 第一阶段结果里的 targets 携带目标数据库类型与方言名称
  if (!dialect && Array.isArray(fromObs.targets)) {
    const first = fromObs.targets.find((t) => t && typeof t === 'object') as Record<string, unknown> | undefined;
    dialect = String(first?.dialect_label || first?.db_type || '').trim();
  }
  return {
    semantic: String(fromAction.semantic_sql || fromObs.semantic_sql || '').trim(),
    executable: String(fromAction.sql || fromObs.sql || '').trim(),
    dialect,
  };
}

/** 解析查数工具返回的表格结果；解析失败或执行出错时返回 null，由调用方降级展示原文。 */
function extractQueryResult(step: Pick<AgentStep, 'tool_name' | 'action' | 'observation' | 'status'>): QueryResult | null {
  const name = toolNameOf(step);
  if (!RESULT_TABLE_TOOLS.has(name) || step.status === 'error') return null;
  const obs = parseToolJson(step.observation || '');
  if (!obs || obs.error) return null;
  const rawRows = obs.rows;
  if (!Array.isArray(rawRows)) return null;

  const detailMap = new Map<string, Record<string, unknown>>();
  if (Array.isArray(obs.columns_detail)) {
    for (const item of obs.columns_detail) {
      if (item && typeof item === 'object') {
        const d = item as Record<string, unknown>;
        if (d.name !== undefined) detailMap.set(String(d.name), d);
      }
    }
  }

  let names: string[] = Array.isArray(obs.columns) ? obs.columns.map((c) => String(c)) : [];
  const rows: Record<string, unknown>[] = [];
  for (const raw of rawRows) {
    if (Array.isArray(raw)) {
      if (!names.length) names = raw.map((_, i) => `col_${i + 1}`);
      const row: Record<string, unknown> = {};
      names.forEach((n, i) => { row[n] = raw[i]; });
      rows.push(row);
    } else if (raw && typeof raw === 'object') {
      rows.push(raw as Record<string, unknown>);
    } else {
      rows.push({ value: raw });
    }
  }
  if (!names.length) {
    const keys: string[] = [];
    for (const row of rows.slice(0, 20)) {
      for (const k of Object.keys(row)) {
        if (!keys.includes(k)) keys.push(k);
      }
    }
    names = keys;
  }
  const columns: ResultColumn[] = names.map((name) => {
    const d = detailMap.get(name) || {};
    return {
      name,
      label: String(d.label_zh || ''),
      description: String(d.description || ''),
      dataType: String(d.data_type || ''),
    };
  });
  const rowsOmitted = typeof obs.rows_omitted === 'number' ? obs.rows_omitted : 0;
  return {
    columns,
    rows,
    count: typeof obs.count === 'number' && Number.isFinite(obs.count) ? obs.count : rows.length,
    truncated: Boolean(obs.truncated) || rowsOmitted > 0,
    rowsOmitted,
  };
}

function formatCell(value: unknown): { text: string; empty: boolean } {
  if (value === null || value === undefined || value === '') return { text: '—', empty: true };
  if (typeof value === 'number' || typeof value === 'boolean') return { text: String(value), empty: false };
  if (typeof value === 'object') {
    try {
      return { text: JSON.stringify(value), empty: false };
    } catch {
      return { text: String(value), empty: false };
    }
  }
  return { text: String(value), empty: false };
}

/** 查数结果表格：支持横向滚动、分页与空值标注，表头优先展示业务中文名并保留物理字段名。 */
function SqlResultTable({ result }: { result: QueryResult }) {
  const [page, setPage] = useState(0);
  const totalPages = Math.max(1, Math.ceil(result.rows.length / RESULT_PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);
  const rows = result.rows.slice(safePage * RESULT_PAGE_SIZE, (safePage + 1) * RESULT_PAGE_SIZE);

  useEffect(() => {
    setPage(0);
  }, [result.rows.length, result.count]);

  const truncNote = result.truncated
    ? (result.rowsOmitted > 0
      ? `平台仅保留前 ${result.rows.length} 行，省略 ${result.rowsOmitted} 行`
      : '结果已按行数上限截断')
    : '';

  return (
    <div className="cc-sql-result">
      {rows.length > 0 ? (
        <div className="cc-sql-result-scroll">
          <table>
            <thead>
              <tr>
                <th className="cc-sql-idx">#</th>
                {result.columns.map((c) => (
                  <th key={c.name} title={c.description || c.label || c.name}>
                    <span className="cc-sql-th-label">{c.label || c.name}</span>
                    {c.label && c.label !== c.name && <span className="cc-sql-th-name">{c.name}</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, idx) => (
                <tr key={idx}>
                  <td className="cc-sql-idx">{safePage * RESULT_PAGE_SIZE + idx + 1}</td>
                  {result.columns.map((c) => {
                    const cell = formatCell(row[c.name]);
                    return (
                      <td key={c.name} className={cell.empty ? 'is-empty' : ''} title={cell.text}>
                        {cell.text}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="cc-sql-result-empty">
          <Table size={13} /> 查询成功，但没有返回数据行
        </div>
      )}
      <div className="cc-sql-result-foot">
        <span className="cc-sql-result-meta">
          共 {result.count} 行{truncNote ? `（${truncNote}）` : ''}
          {totalPages > 1 ? ` · 第 ${safePage + 1}/${totalPages} 页` : ''}
        </span>
        {totalPages > 1 && (
          <div className="cc-sql-pager">
            <button
              type="button"
              onClick={() => setPage(Math.max(0, safePage - 1))}
              disabled={safePage <= 0}
            >
              <ChevronLeft size={12} /> 上一页
            </button>
            <button
              type="button"
              onClick={() => setPage(Math.min(totalPages - 1, safePage + 1))}
              disabled={safePage >= totalPages - 1}
            >
              下一页 <ChevronRight size={12} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

/** 把历史轨迹中的「第 N 轮推理」「工具名 · 参数」等机械标题归一化为自然动作短句。 */
export function phaseTitle(step: Pick<AgentStep, 'phase' | 'title' | 'tool_name' | 'action'>) {
  let text = step.title || step.tool_name || (/^([A-Za-z0-9_]+)/.exec(step.action || '')?.[1]) || step.phase;
  const round = ROUND_TITLE_RE.exec(text);
  if (round) {
    const rest = round[1].trim();
    return rest.includes('正在理解') || rest.includes('选择') ? '正在思考…' : rest || '正在思考…';
  }
  const legacy = LEGACY_TITLE_RE.exec(text);
  if (legacy) {
    const tag = legacy[1];
    const arg = legacy[2].trim();
    if (tag === 'Python') return `运行 Python 脚本 ${arg || 'main.py'}`;
    if (tag === 'Bash') return `执行命令 ${arg}`;
    if (tag === 'Write') return step.tool_name === 'save_report' ? `生成报告《${arg}》` : `写入文件 ${arg}`;
    if (tag === 'Read') return `读取 ${arg}`;
    if (tag === 'List') return arg === 'reports' || arg === '.' ? '查看报告文件列表' : `查看 ${arg === '.' ? '工作区' : arg} 目录`;
    if (tag === 'Calc') return `计算 ${arg}`;
    if (tag === 'Search') return `检索知识：${arg}`;
    if (tag === 'MCP') return `调用 MCP 能力 ${arg}`;
    if (tag === 'HTTP') return `请求 ${arg}`;
    if (tag === 'Analyze') return '分析文本内容';
    if (tag === 'Skill') return `查看 Skill 规范 ${arg}`;
  }
  return text;
}

/** Claude Code / WorkBuddy 风格：一行行轻量动作短句，不显示轮次编号与工具选择提示。 */
export function StageTrace({
  steps,
  activeStepId,
  allOpenInitial = false,
  hideReport = false,
  finished = false,
}: {
  steps: AgentStep[];
  activeStepId?: string | null;
  allOpenInitial?: boolean;
  hideReport?: boolean;
  finished?: boolean;
}) {
  const visible = hideReport ? steps.filter((s) => s.phase !== 'Report') : steps;
  const [openMap, setOpenMap] = useState<Record<string, boolean>>({});
  const [allOpen, setAllOpen] = useState<boolean | null>(allOpenInitial ? true : null);
  const prevActive = useRef<string | null>(null);

  useEffect(() => {
    if (activeStepId) {
      setOpenMap((prev) => (prev[activeStepId] ? prev : { ...prev, [activeStepId]: true }));
    } else if (prevActive.current) {
      setAllOpen(null);
      setOpenMap({});
    }
    prevActive.current = activeStepId ?? null;
  }, [activeStepId]);

  function isOpen(s: AgentStep) {
    if (allOpen !== null) return allOpen;
    if (openMap[s.id] !== undefined) return openMap[s.id];
    // SQL 步骤默认展开，方便用户核对语义 SQL、实际执行 SQL 与结果表格
    const sql = extractSql(s);
    return Boolean(sql.semantic || sql.executable || extractQueryResult(s));
  }

  function toggle(s: AgentStep) {
    setAllOpen(null);
    setOpenMap((prev) => ({ ...prev, [s.id]: !isOpen(s) }));
  }

  function toggleAll() {
    const next = !(allOpen === true);
    setAllOpen(next);
    setOpenMap({});
  }

  if (!visible.length) {
    return (
      <div className="cc-pending">
        <span className="cc-glyph think cc-pulse">✻</span>
        <span>正在思考…</span>
      </div>
    );
  }

  const expanded = allOpen === true || visible.some((s) => isOpen(s));

  return (
    <div className="cc-trace">
      <div className="cc-trace-bar">
        <button type="button" className="cc-link" onClick={toggleAll}>
          {expanded ? '收起明细' : '展开明细'}
        </button>
      </div>
      {visible.map((s) => {
        const isRunning = !finished && (s.status === 'running' || activeStepId === s.id);
        const isError = s.status === 'error';
        const isDone = !isRunning && !isError;
        const glyph = isError ? '✕' : isDone ? '✓' : '✻';
        const cls = isError ? 'error' : isDone ? 'done' : 'think';
        const open = isOpen(s);
        const sql = extractSql(s);
        const hasSql = Boolean(sql.semantic || sql.executable);
        const result = extractQueryResult(s);
        const reportLink = s.observation ? firstReportLink(s.observation) : null;

        return (
          <div
            key={s.id}
            className={`cc-step ${isRunning ? 'is-active is-running' : ''} ${isError ? 'is-error' : ''} ${isDone ? 'is-done' : ''}`}
          >
            <button
              type="button"
              className="cc-step-head"
              onClick={() => toggle(s)}
              aria-expanded={open}
            >
              <span className={`cc-glyph ${cls} ${isRunning ? 'cc-pulse' : ''}`}>
                {isRunning ? <Loader2 size={13} className="cc-spin" /> : glyph}
              </span>
              <span className="cc-step-title">{renderLinkedText(phaseTitle(s))}</span>
              {hasSql && <span className="cc-sql-tag">SQL</span>}
              {result && <span className="cc-sql-tag is-table">{result.count} 行</span>}
              {open ? <ChevronDown size={12} className="cc-caret" /> : <ChevronRight size={12} className="cc-caret" />}
            </button>
            {open && (
              <div className="cc-step-detail">
                {s.thought && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label">思考</div>
                    <div className="cc-thinking">{renderLinkedText(s.thought)}</div>
                  </div>
                )}
                {hasSql && (
                  <div className="cc-detail-block cc-sql-block">
                    <div className="cc-detail-label">
                      <span><Code2 size={12} /> SQL 语句{sql.dialect ? ` · ${sql.dialect}` : ''}</span>
                    </div>
                    {sql.semantic && (
                      <div className="cc-sql-item">
                        <div className="cc-sql-item-label">语义 SQL（业务口径）</div>
                        <pre className="cc-sql-code is-semantic">{sql.semantic}</pre>
                      </div>
                    )}
                    {sql.executable && (
                      <div className="cc-sql-item">
                        <div className="cc-sql-item-label">
                          实际执行 SQL{sql.dialect ? ` · ${sql.dialect}` : ''}（只读）
                        </div>
                        <pre className="cc-sql-code">{sql.executable}</pre>
                      </div>
                    )}
                  </div>
                )}
                {result ? (
                  <div className="cc-detail-block cc-sql-result-block">
                    <div className="cc-detail-label">
                      <span><Table size={12} /> 执行结果（{result.count} 行）</span>
                      {reportLink && (
                        <a className="cc-link" href={reportLink} target="_blank" rel="noreferrer">
                          <ExternalLink size={11} /> 打开报告文件
                        </a>
                      )}
                    </div>
                    <SqlResultTable result={result} />
                  </div>
                ) : s.observation ? (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label">
                      <span>执行结果</span>
                      {reportLink && (
                        <a className="cc-link" href={reportLink} target="_blank" rel="noreferrer">
                          <ExternalLink size={11} /> 打开报告文件
                        </a>
                      )}
                    </div>
                    <pre className={`cc-tool-output ${isError ? 'is-error' : ''}`}>{renderLinkedText(s.observation)}</pre>
                  </div>
                ) : isRunning && hasSql ? (
                  <div className="cc-detail-block">
                    <div className="cc-sql-pending">
                      <Loader2 size={12} className="cc-spin" /> 正在执行查询，等待结果…
                    </div>
                  </div>
                ) : null}
                {s.action && !hasSql && !result && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label">调用详情</div>
                    <div className="cc-tool-name">{renderLinkedText(s.action)}</div>
                  </div>
                )}
                {!s.thought && !s.action && !s.observation && isRunning && !hasSql && (
                  <div className="cc-detail-block"><div className="cc-thinking">正在等待执行结果…</div></div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
