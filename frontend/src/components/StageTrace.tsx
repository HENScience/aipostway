import { useEffect, useRef, useState } from 'react';
import { ChevronDown, ChevronRight, Loader2 } from 'lucide-react';
import type { AgentStep } from '../api/types';

const PHASE_META: Record<string, { label: string; glyph: string; cls: string }> = {
  Plan: { label: '制定执行计划', glyph: '✻', cls: 'think' },
  Tool: { label: '调用工具与分析数据', glyph: '●', cls: 'tool' },
  Reflect: { label: '反思与证据校验', glyph: '✻', cls: 'think' },
  Report: { label: '生成分析报告', glyph: '✎', cls: 'report' },
};

export function phaseTitle(step: Pick<AgentStep, 'phase' | 'title'>) {
  return step.title || PHASE_META[step.phase]?.label || step.phase;
}

/** Claude Code 风格终端执行流：紧凑阶段行 + 可折叠推理/工具明细 */
export function StageTrace({
  steps,
  activeStepId,
  allOpenInitial = false,
}: {
  steps: AgentStep[];
  activeStepId?: string | null;
  allOpenInitial?: boolean;
}) {
  const [openMap, setOpenMap] = useState<Record<string, boolean>>({});
  const [allOpen, setAllOpen] = useState<boolean | null>(allOpenInitial ? true : null);
  const prevActive = useRef<string | null>(null);

  useEffect(() => {
    if (activeStepId) {
      setOpenMap((prev) => (prev[activeStepId] ? prev : { ...prev, [activeStepId]: true }));
    } else if (prevActive.current) {
      // 执行结束后自动收起明细，保持对话流清爽；点击阶段名可随时展开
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

  if (!steps.length) {
    return (
      <div className="cc-pending">
        <span className="cc-glyph think">✻</span>
        <span>正在理解任务并制定执行计划…</span>
      </div>
    );
  }

  const expanded = allOpen === true || steps.some((s) => isOpen(s.id));

  return (
    <div className="cc-trace">
      <div className="cc-trace-bar">
        <span>{steps.length} 个执行阶段</span>
        <button type="button" className="cc-link" onClick={toggleAll}>
          {expanded ? '全部折叠' : '展开明细'}
        </button>
      </div>
      {steps.map((s) => {
        const meta = PHASE_META[s.phase] || { label: s.phase, glyph: '●', cls: 'tool' };
        const open = isOpen(s.id);
        const active = activeStepId === s.id;
        return (
          <div className="cc-step" key={s.id}>
            <button
              type="button"
              className="cc-step-head"
              onClick={() => toggle(s.id)}
              aria-expanded={open}
            >
              <span className={`cc-glyph ${meta.cls}`}>
                {active ? <Loader2 size={13} style={{ animation: 'spin 1s linear infinite' }} /> : meta.glyph}
              </span>
              <span className="cc-step-title">{phaseTitle(s)}</span>
              {s.action && <span className="cc-step-action">{s.action}</span>}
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
