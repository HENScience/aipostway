import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, ExternalLink, Loader2 } from 'lucide-react';
import type { AgentStep } from '../api/types';
import { firstReportLink, renderLinkedText } from './ReportMarkdown';

const ROUND_TITLE_RE = /^第\s*\d+\s*轮推理\s*·\s*(.*)$/;
const LEGACY_TITLE_RE = /^(Python|Bash|Write|Read|List|Calc|Search|MCP|HTTP|Analyze|Skill)\s*·\s*(.*)$/;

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

  function isOpen(id: string) {
    return allOpen === null ? Boolean(openMap[id]) : allOpen;
  }

  function toggle(id: string) {
    setAllOpen(null);
    setOpenMap((prev) => ({ ...prev, [id]: !isOpen(id) }));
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

  const expanded = allOpen === true || visible.some((s) => isOpen(s.id));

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
        const open = isOpen(s.id);

        return (
          <div
            key={s.id}
            className={`cc-step ${isRunning ? 'is-active is-running' : ''} ${isError ? 'is-error' : ''} ${isDone ? 'is-done' : ''}`}
          >
            <button
              type="button"
              className="cc-step-head"
              onClick={() => toggle(s.id)}
              aria-expanded={open}
            >
              <span className={`cc-glyph ${cls} ${isRunning ? 'cc-pulse' : ''}`}>
                {isRunning ? <Loader2 size={13} className="cc-spin" /> : glyph}
              </span>
              <span className="cc-step-title">{renderLinkedText(phaseTitle(s))}</span>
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
                {s.action && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label">调用详情</div>
                    <div className="cc-tool-name">{renderLinkedText(s.action)}</div>
                  </div>
                )}
                {s.observation && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label">
                      <span>执行结果</span>
                      {firstReportLink(s.observation) && (
                        <a className="cc-link" href={firstReportLink(s.observation)!} target="_blank" rel="noreferrer">
                          <ExternalLink size={11} /> 打开报告文件
                        </a>
                      )}
                    </div>
                    <pre className={`cc-tool-output ${isError ? 'is-error' : ''}`}>{renderLinkedText(s.observation)}</pre>
                  </div>
                )}
                {!s.thought && !s.action && !s.observation && isRunning && (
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
