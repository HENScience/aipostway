import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Bot, Download, Loader2, Send, Settings2, Sparkles } from 'lucide-react';
import { get, post } from '../api/client';
import { streamAgentTask } from '../api/stream';
import type { StreamStep } from '../api/stream';
import type { Agent } from '../api/types';
import { Badge, formatNumber, useToast } from '../components/ui';
import { StageTrace } from '../components/StageTrace';

type Run = {
  key: string;
  taskId: string;
  input: string;
  steps: StreamStep[];
  status: string;
  report: string | null;
  error: string | null;
  tokens: number;
  latency_ms: number;
};

export function AgentChatPage() {
  const { agentId = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const agent = (agents.data || []).find((a) => a.id === agentId);
  const [input, setInput] = useState('');
  const [runs, setRuns] = useState<Run[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [runs]);

  useEffect(() => () => controllerRef.current?.abort(), []);

  function patchRun(key: string, updater: (r: Run) => Run) {
    setRuns((prev) => prev.map((r) => (r.key === key ? updater(r) : r)));
  }

  async function send() {
    const text = input.trim();
    if (!text || !agent || submitting) return;
    setSubmitting(true);
    setInput('');
    const key = `${Date.now()}-${Math.random()}`;
    setRuns((prev) => [...prev, {
      key, taskId: '', input: text, steps: [], status: 'queued',
      report: null, error: null, tokens: 0, latency_ms: 0,
    }]);
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      const created = await post<{ id: string }>('/api/v1/agents/tasks', {
        agent_id: agent.id,
        input_text: text,
      });
      patchRun(key, (r) => ({ ...r, taskId: created.id, status: 'running' }));
      qc.invalidateQueries({ queryKey: ['stats'] });
      await streamAgentTask(created.id, {
        onStatus: (status) => patchRun(key, (r) => ({ ...r, status })),
        onStep: (step) => patchRun(key, (r) => ({
          ...r,
          steps: r.steps.some((x) => x.id === step.id) ? r.steps : [...r.steps, step],
        })),
        onDone: (done) => {
          patchRun(key, (r) => ({
            ...r,
            status: done.status,
            report: done.output_text,
            error: done.error_message,
            tokens: done.tokens,
            latency_ms: done.latency_ms,
          }));
          qc.invalidateQueries({ queryKey: ['stats'] });
          qc.invalidateQueries({ queryKey: ['audit-tasks-all'] });
        },
        onError: (message) => patchRun(key, (r) => ({ ...r, status: 'failed', error: message })),
        onTimeout: () => patchRun(key, (r) => ({ ...r, error: '连接超时，请前往设置与审计查看任务最终结果' })),
      }, controller.signal);
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        toast((e as Error).message, 'error');
        patchRun(key, (r) => ({ ...r, status: 'failed', error: (e as Error).message }));
      }
    } finally {
      setSubmitting(false);
      controllerRef.current = null;
    }
  }

  function downloadReport(run: Run) {
    if (!run.report) return;
    const blob = new Blob([run.report], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${run.taskId || 'report'}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="chat-shell">
      <div className="chat-header">
        <Link to="/agents" className="btn sm ghost"><ArrowLeft /> 返回列表</Link>
        <div className="chat-agent-icon">{agent?.type === 'general' ? <Sparkles size={18} /> : <Bot size={18} />}</div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div className="chat-agent-name">
            {agent?.name || '加载中…'}
            {agent && <Badge text={agent.type === 'general' ? '通用 Agent' : '自定义 Agent'} />}
          </div>
          <div className="chat-agent-sub">{agent?.description || agent?.model_name || ''}</div>
        </div>
        <Link to={`/agents/${agentId}/settings`} className="btn sm"><Settings2 /> 设置与审计</Link>
      </div>

      <div className="chat-stream" ref={scrollRef}>
        {!runs.length && (
          <div className="chat-welcome">
            <div className="chat-welcome-mark">{agent?.type === 'general' ? <Sparkles size={28} /> : <Bot size={28} />}</div>
            <h2>{agent?.name || 'Agent'} 已就绪</h2>
            <p>输入你的问题，智能体将自主规划、调用工具并流式输出推理过程与结果报告。</p>
            <div className="chat-suggestions">
              {[
                '分析上季度各业务线销售与毛利表现，识别异常并生成经营分析报告',
                '对比近三个月模型调用成本与成功率，给出优化建议',
                '汇总当前数据资源，设计一份月度经营复盘框架',
              ].map((s) => (
                <button key={s} className="chat-suggestion" onClick={() => setInput(s)}>{s}</button>
              ))}
            </div>
          </div>
        )}

        {runs.map((run) => (
          <div className="chat-run" key={run.key}>
            <div className="chat-user-line">
              <span className="chat-role">You</span>
              <span className="chat-user-text">{run.input}</span>
            </div>
            <div className="chat-assistant-line">
              <span className="chat-role assistant">Agent</span>
              <div className="chat-assistant-body">
                <div className="chat-status-line">
                  {run.status === 'running' || run.status === 'queued' ? (
                    <><Loader2 size={13} style={{ animation: 'spin 1s linear infinite' }} /> 正在推理与调用工具…</>
                  ) : (
                    <><Badge status={run.status} /> {formatNumber(run.tokens)} tok · {run.latency_ms} ms{run.taskId && ` · 任务 ${run.taskId.slice(0, 8)}`}</>
                  )}
                </div>
                <StageTrace steps={run.steps} activeStepId={run.status === 'running' ? run.steps[run.steps.length - 1]?.id : null} />
                {run.error && <div className="alert error" style={{ marginTop: 10 }}>{run.error}</div>}
                {run.report && (
                  <div className="chat-report">
                    <div className="chat-report-head">
                      <strong>分析报告</strong>
                      <button className="btn sm" onClick={() => downloadReport(run)}><Download /> 下载 Markdown</button>
                    </div>
                    <div className="report-md">{run.report}</div>
                  </div>
                )}
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="chat-composer">
        <textarea
          className="chat-input"
          rows={2}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
          placeholder={agent ? `向 ${agent.name} 提问，Enter 发送，Shift+Enter 换行…` : '请输入问题…'}
          disabled={!agent || submitting}
        />
        <button className="btn primary chat-send" onClick={() => void send()} disabled={!agent || submitting || !input.trim()}>
          <Send /> {submitting ? '执行中' : '发送'}
        </button>
      </div>
    </div>
  );
}
