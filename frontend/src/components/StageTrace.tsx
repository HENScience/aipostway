import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Loader2 } from 'lucide-react';
import type { AgentStep } from '../api/types';

const PHASE_META: Record<string, { label: string; glyph: string; cls: string }> = {
  Think: { label: 'Thinking', glyph: '✻', cls: 'think' },
  Tool: { label: '调用工具', glyph: '●', cls: 'tool' },
  Report: { label: '最终答复', glyph: '✎', cls: 'report' },
  Plan: { label: '制定执行计划', glyph: '✻', cls: 'think' },
  Reflect: { label: '反思与证据校验', glyph: '✻', cls: 'think' },
};

export function phaseTitle(step: Pick<AgentStep, 'phase' | 'title'>) {
  return step.title || PHASE_META[step.phase]?.label || step.phase;
}

/** Claude Code 风格动态终端执行流：按模型真实决策渲染推理与工具调用，无固定阶段。 */
export function StageTrace({
  steps,
  activeStepId,
  allOpenInitial = false,
  hideReport = false,
}: {
  steps: AgentStep[];
  activeStepId?: string | null;
  allOpenInitial?: boolean;
  hideReport?: boolean;
}) {
  const visible = hideReport ? steps.filter((s) => s.phase !== 'Report') : steps;
  const [openMap, setOpenMap] = useState<Record<string, boolean>>({});
  const [allOpen, setAllOpen] = useState<boolean | null>(allOpenInitial ? true : null);
  const prevActive = useRef<string | null>(null);

  useEffect(() => {
    if (activeStepId) {
      setOpenMap((prev) => (prev[activeStepId] ? prev : { ...prev, [activeStepId]: true }));
    } else if (prevActive.current) {
      // 执行结束后自动收起明细，保持对话流清爽；点击任意行可随时展开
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
        <span>Thinking…</span>
      </div>
    );
  }

  const expanded = allOpen === true || visible.some((s) => isOpen(s.id));
  const toolCount = visible.filter((s) => s.phase === 'Tool').length;

  return (
    <div className="cc-trace">
      <div className="cc-trace-bar">
        <span>{toolCount ? `${toolCount} 次工具调用` : '正在理解任务'}</span>
        <button type="button" className="cc-link" onClick={toggleAll}>
          {expanded ? '收起明细' : '展开明细'}
        </button>
      </div>
      {visible.map((s) => {
        const meta = PHASE_META[s.phase] || { label: s.phase, glyph: '●', cls: 'tool' };
        const open = isOpen(s.id);
        const active = activeStepId === s.id;
        const preview = s.phase === 'Tool'
          ? (s.action || '').replace(/^[^(]+/, '').slice(0, 120)
          : (s.thought || s.observation || '').slice(0, 110).replace(/\s+/g, ' ');
        return (
          <div className={`cc-step ${active ? 'is-active' : ''}`} key={s.id}>
            <button
              type="button"
              className="cc-step-head"
              onClick={() => toggle(s.id)}
              aria-expanded={open}
            >
              <span className={`cc-glyph ${meta.cls} ${active ? 'cc-pulse' : ''}`}>
                {active ? <Loader2 size={13} className="cc-spin" /> : meta.glyph}
              </span>
              <span className="cc-step-title">{phaseTitle(s)}</span>
              {preview && !open && <span className="cc-step-preview">{preview}</span>}
              <span className="cc-step-meta">
                {s.latency_ms > 0 && `${s.latency_ms}ms`}
                {s.tokens > 0 && ` · ${s.tokens} tok`}
              </span>
              {open ? <ChevronDown size={13} className="cc-caret" /> : <ChevronRight size={13} className="cc-caret" />}
            </button>
            {open && (
              <div className="cc-step-detail">
                {s.thought && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label"><span className="cc-glyph think">✻</span> Thinking</div>
                    <div className="cc-thinking">{s.thought}</div>
                  </div>
                )}
                {s.action && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label"><span className="cc-glyph tool">●</span> Tool call</div>
                    <div className="cc-tool-name">{s.action}</div>
                  </div>
                )}
                {s.observation && (
                  <div className="cc-detail-block">
                    <div className="cc-detail-label"><span className="cc-glyph report">⎿</span> Tool result</div>
                    <pre className="cc-tool-output">{s.observation}</pre>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
