import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowLeft, Bot, Check, Copy, Download, Edit3, FileText, Loader2,
  MessageSquarePlus, RotateCcw, Send, Settings2, Sparkles, Trash2, X,
} from 'lucide-react';
import { apiText, del, get, post } from '../api/client';
import { streamAgentTask } from '../api/stream';
import type { StreamStep } from '../api/stream';
import type { Agent, AgentSession, SessionTask } from '../api/types';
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
  retryOfTaskId?: string | null;
};

const SUGGESTIONS = [
  '分析上季度各业务线销售与毛利表现，识别异常并生成经营分析报告',
  '对比近三个月模型调用成本与成功率，给出优化建议',
  '汇总当前数据资源，设计一份月度经营复盘框架',
];

function toRun(task: SessionTask): Run {
  return {
    key: task.id,
    taskId: task.id,
    input: task.input_text,
    steps: task.steps || [],
    status: task.status,
    report: task.output_text,
    reportStorage: task.report_storage,
    error: task.error_message,
    tokens: task.tokens,
    latency_ms: task.latency_ms,
    retryOfTaskId: task.retry_of_task_id,
  };
}

function formatTime(iso: string): string {
  try {
    const dt = new Date(iso);
    const now = new Date();
    const hhmm = `${String(dt.getHours()).padStart(2, '0')}:${String(dt.getMinutes()).padStart(2, '0')}`;
    if (dt.toDateString() === now.toDateString()) return `今天 ${hhmm}`;
    return `${dt.getMonth() + 1}-${dt.getDate()} ${hhmm}`;
  } catch {
    return '';
  }
}

export function AgentChatPage() {
  const { agentId = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const agent = (agents.data || []).find((a) => a.id === agentId);

  const sessions = useQuery({
    queryKey: ['agent-sessions', agentId],
    queryFn: () => get<AgentSession[]>(`/api/v1/agents/${agentId}/sessions`),
    enabled: Boolean(agentId),
  });

  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [input, setInput] = useState('');
  const [runs, setRuns] = useState<Run[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [draftText, setDraftText] = useState('');
  const [previewTaskId, setPreviewTaskId] = useState<string | null>(null);
  const [previewMd, setPreviewMd] = useState<string | null>(null);
  const [previewStorage, setPreviewStorage] = useState<'minio' | 'local'>('local');
  const [previewLoading, setPreviewLoading] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const timersRef = useRef<number[]>([]);

  const patchRun = useCallback((key: string, updater: (r: Run) => Run) => {
    setRuns((prev) => prev.map((r) => (r.key === key ? updater(r) : r)));
  }, []);

  const openPreview = useCallback(async (taskId: string, storage: 'minio' | 'local' = 'local') => {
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
  }, [toast]);

  const refreshSessionsAfterAnswer = useCallback(() => {
    timersRef.current.forEach((t) => window.clearTimeout(t));
    timersRef.current = [
      window.setTimeout(() => void qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] }), 800),
      window.setTimeout(() => void qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] }), 2500),
    ];
  }, [qc, agentId]);

  // 初始化：确保当前 Agent 至少有一个默认名为「新建会话」的会话
  useEffect(() => {
    let cancelled = false;
    setRuns([]);
    setPreviewTaskId(null);
    setPreviewMd(null);
    setActiveSessionId(null);
    setEditingKey(null);
    async function init() {
      if (!agentId) return;
      try {
        let list = await get<AgentSession[]>(`/api/v1/agents/${agentId}/sessions`);
        if (!list.length) {
          const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
          list = [created];
        }
        if (cancelled) return;
        setActiveSessionId(list[0].id);
        qc.setQueryData(['agent-sessions', agentId], list);
      } catch (e) {
        if (!cancelled) toast((e as Error).message, 'error');
      }
    }
    void init();
    return () => { cancelled = true; };
  }, [agentId, qc, toast]);

  // 切换会话时加载该会话的历史问答与执行轨迹
  useEffect(() => {
    if (!activeSessionId || !agentId) { setRuns([]); return; }
    let cancelled = false;
    get<SessionTask[]>(`/api/v1/agents/${agentId}/sessions/${activeSessionId}/tasks`)
      .then((tasks) => { if (!cancelled) setRuns(tasks.map(toRun)); })
      .catch((e) => { if (!cancelled) toast((e as Error).message, 'error'); });
    return () => { cancelled = true; };
  }, [activeSessionId, agentId, toast]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [runs]);

  useEffect(() => () => {
    controllerRef.current?.abort();
    timersRef.current.forEach((t) => window.clearTimeout(t));
  }, []);

  async function newSession() {
    if (submitting) return;
    try {
      const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
      setActiveSessionId(created.id);
      setRuns([]);
      setPreviewTaskId(null);
      setPreviewMd(null);
      setInput('');
      await qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] });
      toast('已新建会话「新建会话」', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function removeSession(sessionId: string, title: string) {
    if (submitting) return;
    if (!window.confirm(`确认删除会话「${title}」？任务审计记录仍会保留。`)) return;
    try {
      await del(`/api/v1/agents/${agentId}/sessions/${sessionId}`);
      const next = await qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] });
      void next;
      const remaining = await get<AgentSession[]>(`/api/v1/agents/${agentId}/sessions`);
      if (activeSessionId === sessionId) {
        if (remaining.length) setActiveSessionId(remaining[0].id);
        else {
          const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
          setActiveSessionId(created.id);
          setRuns([]);
        }
      }
      toast('会话已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function send(textOverride?: string, retryOfTaskId?: string) {
    const text = (textOverride ?? input).trim();
    if (!text || !agent || submitting) return;
    if (!agent.model_name) {
      toast('该 Agent 尚未绑定模型，请先在「模型配置」中添加并选择模型', 'error');
      return;
    }
    setSubmitting(true);
    setEditingKey(null);
    if (textOverride === undefined) setInput('');
    const key = `${Date.now()}-${Math.random()}`;
    setRuns((prev) => [...prev, {
      key, taskId: '', input: text, steps: [], status: 'queued',
      report: null, reportStorage: 'local', error: null, tokens: 0, latency_ms: 0,
      retryOfTaskId,
    }]);
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      let sid = activeSessionId;
      if (!sid) {
        const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
        sid = created.id;
        setActiveSessionId(sid);
      }
      const created = await post<{ id: string; session_id: string }>('/api/v1/agents/tasks', {
        agent_id: agent.id,
        input_text: text,
        session_id: sid,
        retry_of_task_id: retryOfTaskId || undefined,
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
          refreshSessionsAfterAnswer();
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

  async function copyText(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast('已复制问题内容', 'success');
    } catch {
      toast('复制失败，请手动选择文本', 'error');
    }
  }

  function startEdit(run: Run) {
    setEditingKey(run.key);
    setDraftText(run.input);
  }

  function downloadText(content: string, filename: string) {
    const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  const activeSession = (sessions.data || []).find((s) => s.id === activeSessionId);

  return (
    <div className="ac-layout">
      {/* 左侧：返回列表 → 新建会话 → 历史会话列表 */}
      <aside className="ac-sidebar">
        <div className="ac-sidebar-head">
          <Link to="/agents" className="ac-back"><ArrowLeft size={15} /> 返回 Agent 列表</Link>
        </div>
        <div className="ac-new-wrap">
          <button type="button" className="ac-new-btn" onClick={() => void newSession()} disabled={submitting}>
            <MessageSquarePlus size={15} /> 新建会话
          </button>
        </div>
        <div className="ac-sidebar-label">
          <span>历史会话</span>
          <span className="ac-count">{(sessions.data || []).length}</span>
        </div>
        <div className="ac-session-list">
          {(sessions.data || []).map((s) => (
            <div
              key={s.id}
              className={`ac-session-item ${s.id === activeSessionId ? 'active' : ''}`}
              onClick={() => { if (!submitting) setActiveSessionId(s.id); }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => { if (e.key === 'Enter' && !submitting) setActiveSessionId(s.id); }}
            >
              <div className="ac-session-title" title={s.title}>{s.title}</div>
              <div className="ac-session-meta">
                <span>{formatTime(s.last_active_at)}{s.task_count ? ` · ${s.task_count} 轮` : ' · 等待提问'}</span>
                <button
                  type="button"
                  className="ac-session-del"
                  title="删除会话"
                  onClick={(e) => { e.stopPropagation(); void removeSession(s.id, s.title); }}
                ><Trash2 size={12} /></button>
              </div>
            </div>
          ))}
          {!sessions.isLoading && !(sessions.data || []).length && (
            <div className="ac-empty">暂无历史会话</div>
          )}
        </div>
        <div className="ac-memory-card">
          <div className="ac-memory-title">长短期记忆已启用</div>
          <div className="ac-memory-desc">历史问答保留为短期上下文；历史工具结果不回灌模型；超出阈值自动压缩为会话摘要。</div>
          {activeSession && activeSession.compressed_task_count > 0 && (
            <div className="ac-memory-stat">已压缩 {activeSession.compressed_task_count} 轮历史问答</div>
          )}
        </div>
      </aside>

      {/* 中间：左右分置对话区（左模型回答 / 右用户提问） */}
      <main className="ac-main">
        <div className="ac-header">
          <div className="ac-header-icon">{agent?.type === 'general' ? <Sparkles size={15} /> : <Bot size={15} />}</div>
          <div className="ac-header-title">
            <span className="ac-header-name">{agent?.name || '加载中…'}</span>
            {agent && <Badge text={agent.type === 'general' ? '通用 Agent' : '自定义 Agent'} />}
            <span className="ac-header-sub">{agent?.model_name || agent?.description || ''}</span>
          </div>
          <div className="ac-header-tags">
            <span className="ac-tag">短期记忆 · 历史问答</span>
            <span className="ac-tag">工具结果仅本次</span>
            <span className="ac-tag">上下文自动压缩</span>
          </div>
          <button
            type="button"
            className="btn sm ghost"
            onClick={() => {
              if (previewTaskId) { setPreviewTaskId(null); return; }
              const last = [...runs].reverse().find((r) => r.taskId && r.status === 'succeeded');
              if (last?.taskId) void openPreview(last.taskId, last.reportStorage);
              else toast('暂无可预览的报告', 'error');
            }}
          ><FileText /> 报告预览</button>
          <Link to={`/agents/${agentId}/settings`} className="btn sm ghost"><Settings2 /> 设置</Link>
        </div>

        {agent && !agent.model_name && (
          <div className="cc-demo-banner">
            <span>该 Agent 尚未绑定模型，请先在「模型配置」中接入真实厂商并同步模型；</span>
            <Link to="/models">前往模型配置</Link>
          </div>
        )}

        <div className="ac-strip">
          上下文策略：仅将历史问答与压缩摘要投递给模型，历史调用工具的结果不会回灌；工具结果仅本次任务有效，避免 Token 超限。
        </div>

        <div className="ac-flow" ref={scrollRef}>
          {!runs.length && (
            <div className="ac-welcome">
              <div className="ac-welcome-mark">{agent?.type === 'general' ? <Sparkles size={24} /> : <Bot size={24} />}</div>
              <h2>{activeSession?.title || '新建会话'}</h2>
              <p>输入一个问题，我会自主规划、调用真实工具并生成报告；回答结束后将自动为会话命名。</p>
              <div className="ac-suggestions">
                {SUGGESTIONS.map((s) => (
                  <button key={s} type="button" className="ac-suggestion" onClick={() => setInput(s)}>{s}</button>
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
            const isEditing = editingKey === run.key;
            return (
              <div className="ac-turn" key={run.key}>
                {/* 右侧：用户输入的问题 */}
                <div className="ac-msg user">
                  {isEditing ? (
                    <div className="ac-edit-box">
                      <textarea
                        className="ac-edit-input"
                        value={draftText}
                        rows={3}
                        onChange={(e) => setDraftText(e.target.value)}
                        autoFocus
                      />
                      <div className="ac-edit-actions">
                        <button type="button" className="btn sm primary" disabled={!draftText.trim() || submitting}
                          onClick={() => void send(draftText, undefined)}>
                          <Send size={12} /> 保存并重新发送
                        </button>
                        <button type="button" className="btn sm ghost" onClick={() => setEditingKey(null)}>取消</button>
                      </div>
                    </div>
                  ) : (
                    <div className="ac-user-stack">
                      <div className="ac-user-bubble">{run.input}</div>
                      <div className="ac-user-actions">
                        <button type="button" onClick={() => void copyText(run.input)}><Copy size={11} /> 复制</button>
                        <button type="button" onClick={() => startEdit(run)}><Edit3 size={11} /> 编辑重发</button>
                      </div>
                    </div>
                  )}
                </div>

                {/* 左侧：模型任务回答 */}
                <div className="ac-msg assistant">
                  <div className="ac-status">
                    {running ? (
                      <>
                        <Loader2 size={13} className="cc-spin" />
                        <span>{currentAction}</span>
                        <span className="ac-status-detail">{toolCount ? ` · ${toolCount} 次工具调用` : ' · 正在准备'}</span>
                      </>
                    ) : run.status === 'failed' ? (
                      <><span className="cc-glyph danger">✕</span><span>执行失败</span></>
                    ) : (
                      <>
                        <Check size={14} className="cc-check" />
                        <span>完成</span>
                        <span className="ac-status-detail">
                          {` · ${toolCount} 次工具调用 · ${run.tokens.toLocaleString()} tok · ${elapsed}`}
                          {run.taskId && ` · #${run.taskId.slice(0, 8)}`}
                        </span>
                        {run.reportStorage === 'minio' && <span className="badge brand">MinIO</span>}
                      </>
                    )}
                  </div>

                  <StageTrace steps={run.steps} activeStepId={running ? lastStep?.id : null} hideReport />

                  {run.error && (
                    <div className="ac-error">
                      <div className="ac-error-text">{run.error}</div>
                      <button type="button" className="ac-retry-btn" onClick={() => void send(run.input, run.taskId)} disabled={submitting}>
                        <RotateCcw size={12} /> 重试
                      </button>
                    </div>
                  )}

                  {run.report && (
                    <div className="ac-answer">
                      <div className="ac-answer-head">
                        <span><Check size={13} className="cc-check" /> 最终答复</span>
                        <span className="inline-controls">
                          {run.taskId && <button type="button" className="cc-link" onClick={() => void openPreview(run.taskId, run.reportStorage)}>
                            <FileText size={12} /> 右侧预览
                          </button>}
                          <button type="button" className="cc-link" onClick={() => downloadText(run.report || '', `${run.taskId || 'report'}.md`)}>
                            <Download size={12} /> 下载 .md
                          </button>
                          <button type="button" className="cc-link" onClick={() => void copyText(run.report || '')}>
                            <Copy size={12} /> 复制答复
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

        <div className="ac-composer">
          <span className="cc-prompt ac-composer-prompt">❯</span>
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
      </main>

      {/* 右侧：MinIO 报告预览 */}
      {previewTaskId && (
        <aside className="cc-preview">
          <div className="cc-preview-head">
            <span className="cc-preview-title"><FileText size={14} /> 报告预览</span>
            <span className="inline-controls">
              <Badge text={previewStorage === 'minio' ? 'MinIO 对象存储' : '本地存储'} />
              <button type="button" className="btn sm ghost" onClick={() => void downloadText(previewMd || '', `${previewTaskId}.md`)} disabled={!previewMd}>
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
