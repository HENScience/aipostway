import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { ArrowLeft, Bot, Check, Download, FileText, Loader2, Send, Settings2, Sparkles, X } from 'lucide-react';
import { apiText, get, post } from '../api/client';
import { streamAgentTask } from '../api/stream';
import type { StreamStep } from '../api/stream';
import type { Agent } from '../api/types';
import { Badge, useToast } from '../components/ui';
import { StageTrace } from '../components/StageTrace';

type Run = {
  key: string;
  taskId: string;
  input: string;
  steps: StreamStep[];
  status: string;
  report: string | null;
  reportStorage?: 'minio' | 'local';
  error: string | null;
  tokens: number;
  latency_ms: number;
};

function getSessionId(agentId: string): string {
  const key = `aipostway:session:${agentId}`;
  let sid = sessionStorage.getItem(key);
  if (!sid) {
    sid = typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `s-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    sessionStorage.setItem(key, sid);
  }
  return sid;
}

const SUGGESTIONS = [
  '分析上季度各业务线销售与毛利表现，识别异常并生成经营分析报告',
  '对比近三个月模型调用成本与成功率，给出优化建议',
  '汇总当前数据资源，设计一份月度经营复盘框架',
];

export function AgentChatPage() {
  const { agentId = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const agent = (agents.data || []).find((a) => a.id === agentId);
  const [input, setInput] = useState('');
  const [runs, setRuns] = useState<Run[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [previewTaskId, setPreviewTaskId] = useState<string | null>(null);
  const [previewMd, setPreviewMd] = useState<string | null>(null);
  const [previewStorage, setPreviewStorage] = useState<'minio' | 'local'>('local');
  const [previewLoading, setPreviewLoading] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [runs]);

  useEffect(() => () => controllerRef.current?.abort(), []);

  useEffect(() => {
    setRuns([]);
    setPreviewTaskId(null);
    setPreviewMd(null);
  }, [agentId]);

  function patchRun(key: string, updater: (r: Run) => Run) {
    setRuns((prev) => prev.map((r) => (r.key === key ? updater(r) : r)));
  }

  async function openPreview(taskId: string, storage: 'minio' | 'local' = 'local') {
    setPreviewTaskId(taskId);
    setPreviewStorage(storage);
    setPreviewMd(null);
    setPreviewLoading(true);
    try {
      setPreviewMd(await apiText(`/api/v1/audit/tasks/${taskId}/report`));
    } catch (e) {
      toast((e as Error).message, 'error');
      setPreviewTaskId(null);
    } finally {
      setPreviewLoading(false);
    }
  }

  async function send() {
    const text = input.trim();
    if (!text || !agent || submitting) return;
    if (!agent.model_name) {
      toast('该 Agent 尚未绑定模型，请先在「模型配置」中添加并选择模型', 'error');
      return;
    }
    setSubmitting(true);
    setInput('');
    const key = `${Date.now()}-${Math.random()}`;
    setRuns((prev) => [...prev, {
      key, taskId: '', input: text, steps: [], status: 'queued',
      report: null, reportStorage: 'local', error: null, tokens: 0, latency_ms: 0,
    }]);
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      const created = await post<{ id: string }>('/api/v1/agents/tasks', {
        agent_id: agent.id,
        input_text: text,
        session_id: getSessionId(agent.id),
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
            reportStorage: done.report_storage || 'local',
            error: done.error_message,
            tokens: done.tokens,
            latency_ms: done.latency_ms,
          }));
          if (done.status === 'succeeded') {
            void openPreview(created.id, done.report_storage || 'local');
          }
          qc.invalidateQueries({ queryKey: ['stats'] });
          qc.invalidateQueries({ queryKey: ['audit-tasks-all'] });
        },
        onError: (message) => patchRun(key, (r) => ({ ...r, status: 'failed', error: message })),
        onTimeout: () => patchRun(key, (r) => ({ ...r, error: '连接超时，请前往设置查看任务最终结果' })),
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

  function downloadPreview() {
    if (!previewMd) return;
    const blob = new Blob([previewMd], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${previewTaskId || 'report'}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="cc-layout">
      <div className="cc-shell">
        <div className="cc-header">
          <Link to="/agents" className="btn sm ghost"><ArrowLeft /> 返回列表</Link>
          <div className="cc-header-icon">{agent?.type === 'general' ? <Sparkles size={16} /> : <Bot size={16} />}</div>
          <div className="cc-header-title">
            <span className="cc-header-name">{agent?.name || '加载中…'}</span>
            {agent && <Badge text={agent.type === 'general' ? '通用 Agent' : '自定义 Agent'} />}
            <span className="cc-header-sub">{agent?.model_name || agent?.description || ''}</span>
          </div>
          <button type="button" className="btn sm ghost" onClick={() => {
            if (previewTaskId) { setPreviewTaskId(null); return; }
            const last = [...runs].reverse().find((r) => r.taskId && r.status === 'succeeded');
            if (last?.taskId) void openPreview(last.taskId, last.reportStorage);
            else toast('暂无可预览的报告', 'error');
          }}><FileText /> 报告预览</button>
          <Link to={`/agents/${agentId}/settings`} className="btn sm ghost"><Settings2 /> 设置</Link>
        </div>

        {agent && !agent.model_name && (
          <div className="cc-demo-banner">
            <span>该 Agent 尚未绑定模型，请先在「模型配置」中接入真实厂商并同步模型；</span>
            <Link to="/models">前往模型配置</Link>
          </div>
        )}

        <div className="cc-stream" ref={scrollRef}>
          {!runs.length && (
            <div className="cc-welcome">
              <div className="cc-welcome-mark">{agent?.type === 'general' ? <Sparkles size={26} /> : <Bot size={26} />}</div>
              <h1>{agent?.name || 'Agent'}</h1>
              <p>输入一个问题，我会自主规划、调用工具并生成报告。</p>
              <div className="cc-suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s} type="button" className="cc-suggestion" onClick={() => setInput(s)}>
                    <span className="cc-prompt">❯</span>
                    <span>{s}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {runs.map((run) => {
            const running = run.status === 'running' || run.status === 'queued';
            const elapsed = run.latency_ms >= 1000
              ? `${(run.latency_ms / 1000).toFixed(1)}s`
              : `${run.latency_ms}ms`;
            const lastStep = run.steps[run.steps.length - 1];
            const toolCount = run.steps.filter((s) => s.phase === 'Tool').length;
            const currentAction = lastStep?.phase === 'Tool'
              ? `调用 ${lastStep.title || '工具'}…`
              : '正在推理…';
            return (
              <div className="cc-run" key={run.key}>
                <div className="cc-user">
                  <span className="cc-prompt">❯</span>
                  <div className="cc-user-text">{run.input}</div>
                </div>

                <div className="cc-assistant">
                  <div className="cc-status">
                    {running ? (
                      <>
                        <Loader2 size={13} className="cc-spin" />
                        <span>{currentAction}</span>
                        <span className="cc-status-detail">
                          {toolCount ? ` · ${toolCount} 次工具调用` : ' · 正在准备'}
                        </span>
                      </>
                    ) : run.status === 'failed' ? (
                      <><span className="cc-glyph danger">✕</span><span>执行失败</span></>
                    ) : (
                      <>
                        <Check size={14} className="cc-check" />
                        <span>完成</span>
                        <span className="cc-status-detail">
                          {` · ${toolCount} 次工具调用 · ${run.tokens.toLocaleString()} tok · ${elapsed}`}
                          {run.taskId && ` · #${run.taskId.slice(0, 8)}`}
                        </span>
                        {run.reportStorage === 'minio' && <span className="badge brand">MinIO</span>}
                      </>
                    )}
                  </div>

                  <StageTrace
                    steps={run.steps}
                    activeStepId={running ? lastStep?.id : null}
                    hideReport
                  />

                  {run.error && <div className="cc-error">{run.error}</div>}

                  {run.report && (
                    <div className="cc-answer">
                      <div className="cc-answer-head">
                        <span><Check size={13} className="cc-check" /> 最终答复</span>
                        <span className="inline-controls">
                          {run.taskId && <button type="button" className="cc-link" onClick={() => void openPreview(run.taskId, run.reportStorage)}>
                            <FileText size={12} /> 右侧预览
                          </button>}
                          <button type="button" className="cc-link" onClick={() => downloadReport(run)}>
                            <Download size={12} /> 下载 .md
                          </button>
                        </span>
                      </div>
                      <div className="cc-answer-body">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{run.report}</ReactMarkdown>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        <div className="cc-composer">
          <span className="cc-prompt cc-composer-prompt">❯</span>
          <textarea
            className="cc-input"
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
          <button type="button" className="cc-send" onClick={() => void send()} disabled={!agent || submitting || !input.trim()}>
            {submitting ? <Loader2 size={15} className="cc-spin" /> : <Send size={15} />}
            {submitting ? '执行中' : '发送'}
          </button>
        </div>
      </div>

      {previewTaskId && (
        <aside className="cc-preview">
          <div className="cc-preview-head">
            <span className="cc-preview-title"><FileText size={14} /> 报告预览</span>
            <span className="inline-controls">
              <Badge text={previewStorage === 'minio' ? 'MinIO 对象存储' : '本地存储'} />
              <button type="button" className="btn sm ghost" onClick={() => void downloadPreview()} disabled={!previewMd}>
                <Download size={12} />
              </button>
              <button type="button" className="btn sm ghost" onClick={() => setPreviewTaskId(null)}><X size={14} /></button>
            </span>
          </div>
          <div className="cc-preview-meta mono">task: {previewTaskId}</div>
          <div className="cc-preview-body">
            {previewLoading ? (
              <div className="cc-preview-loading"><Loader2 size={16} className="cc-spin" /> 正在从存储读取报告…</div>
            ) : previewMd ? (
              <div className="cc-answer-body"><ReactMarkdown remarkPlugins={[remarkGfm]}>{previewMd}</ReactMarkdown></div>
            ) : (
              <div className="cc-preview-loading">暂无报告内容</div>
            )}
          </div>
        </aside>
      )}
    </div>
  );
}
