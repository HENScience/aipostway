import { useEffect, useState } from 'react';
import { ChevronDown, ChevronRight, Wrench } from 'lucide-react';
import type { AgentStep } from '../api/types';

const PHASE_LABELS: Record<string, string> = {
  Plan: '制定执行计划',
  Tool: '调用工具与分析数据',
  Reflect: '反思与证据校验',
  Report: '生成分析报告',
};

export function phaseTitle(step: Pick<AgentStep, 'phase' | 'title'>) {
  return step.title || PHASE_LABELS[step.phase] || step.phase;
}

/** Claude Code / WorkBuddy 风格的可折叠阶段执行轨迹 */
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
  const [allOpen, setAllOpen] = useState(allOpenInitial);

  useEffect(() => {
    if (activeStepId) {
      setOpenMap((prev) => (prev[activeStepId] ? prev : { ...prev, [activeStepId]: true }));
    }
  }, [activeStepId]);

  function toggle(id: string) {
    setOpenMap((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  function toggleAll() {
    const next = !allOpen;
    setAllOpen(next);
    const map: Record<string, boolean> = {};
    steps.forEach((s) => { map[s.id] = next; });
    setOpenMap(map);
  }

  if (!steps.length) {
    return <div className="state-box">等待智能体开始推理…</div>;
  }

  return (
    <div className="stage-trace">
      <div className="stage-toolbar">
        <span className="stage-toolbar-title">执行轨迹 · {steps.length} 个阶段</span>
        <button className="btn ghost sm" onClick={toggleAll}>{allOpen ? '全部折叠' : '展开明细'}</button>
      </div>
      {steps.map((s) => {
        const isOpen = allOpen || Boolean(openMap[s.id]);
        return (
          <div className={`stage-item phase-${s.phase.toLowerCase()}`} key={s.id}>
            <button className="stage-head" onClick={() => toggle(s.id)} aria-expanded={isOpen}>
              <span className="stage-index">{String(s.step_no).padStart(2, '0')}</span>
              <span className="stage-name">{phaseTitle(s)}</span>
              <span className="stage-action"><Wrench size={11} /> {s.action}</span>
              <span className="stage-metrics">{s.tokens} tok · {s.latency_ms} ms</span>
              {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
            {isOpen && (
              <div className="stage-detail">
                {s.thought && (
                  <div className="stage-block">
                    <div className="stage-label">推理内容</div>
                    <div className="stage-text">{s.thought}</div>
                  </div>
                )}
                {s.action && (
                  <div className="stage-block">
                    <div className="stage-label">工具调用</div>
                    <div className="stage-code-inline">{s.action}</div>
                  </div>
                )}
                {s.observation && (
                  <div className="stage-block">
                    <div className="stage-label">工具调用结果</div>
                    <div className="stage-observation">{s.observation}</div>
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
