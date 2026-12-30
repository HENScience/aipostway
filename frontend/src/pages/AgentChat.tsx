import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowDown, ArrowLeft, Bot, Check, Copy, Download, Edit3, ExternalLink, FileText, Loader2,
  MessageSquarePlus, RotateCcw, Send, Settings2, Share2, Sparkles, Trash2, X,
} from 'lucide-react';
import { apiText, del, get, post, reportFileUrl, withInline } from '../api/client';
import { streamAgentTask } from '../api/stream';
import type { StreamStep } from '../api/stream';
import type { Agent, AgentSession, SessionTask, ShareResult } from '../api/types';
import { ReportMarkdown } from '../components/ReportMarkdown';
import { Badge, useToast } from '../components/ui';
import { StageTrace } from '../components/StageTrace';

type Run = {
  key: string;
  taskId: string;
  input: string;
  steps: StreamStep[];
  status: string;
  report: string | null;
  reportUrl?: string | null;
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
    reportUrl: task.report_url,
    error: task.error_message,
    tokens: task.tokens,
    latency_ms: task.latency_ms,
    retryOfTaskId: task.retry_of_task_id,
  };
}

function friendlyTaskError(msg?: string | null): string {
  if (!msg) return '任务执行失败，可从此处重试';
  if (msg.includes('Recursion limit') || msg.includes('GRAPH_RECURSION_LIMIT')) {
    return '任务推理轮次超出上限，请调大 Agent「最大执行步骤数」或简化问题后重试';
  }
  return msg;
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
  const [previewReportUrl, setPreviewReportUrl] = useState<string | null>(null);
  const [previewMd, setPreviewMd] = useState<string | null>(null);
  const [previewShareUrl, setPreviewShareUrl] = useState('');
  const [previewShareExp, setPreviewShareExp] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const autoFollowRef = useRef(true);
  const controllerRef = useRef<AbortController | null>(null);
  const timersRef = useRef<number[]>([]);
  const [pinnedToBottom, setPinnedToBottom] = useState(true);
  const [detachedHint, setDetachedHint] = useState(false);

  const patchRun = useCallback((key: string, updater: (r: Run) => Run) => {
    setRuns((prev) => prev.map((r) => (r.key === key ? updater(r) : r)));
  }, []);

  const closePreview = useCallback(() => {
    setPreviewTaskId(null);
    setPreviewReportUrl(null);
    setPreviewMd(null);
    setPreviewShareUrl('');
    setPreviewShareExp('');
  }, []);

  const openPreview = useCallback(async (taskId: string, reportUrl?: string | null) => {
    setPreviewTaskId(taskId);
    setPreviewReportUrl(reportFileUrl(taskId, reportUrl));
    setPreviewMd(null);
    setPreviewShareUrl('');
    setPreviewShareExp('');
    setPreviewLoading(true);
    try {
      setPreviewMd(await apiText(withInline(reportFileUrl(taskId, reportUrl))));
      try {
        const share = await post<ShareResult>(`/api/v1/audit/tasks/${taskId}/share`);
        setPreviewShareUrl(share.url);
        setPreviewShareExp(share.expires_at);
      } catch {
        // 分享权限不可用时仍可正常预览与下载
      }
    } catch (e) {
      toast((e as Error).message, 'error');
      closePreview();
    } finally {
      setPreviewLoading(false);
    }
  }, [toast, closePreview]);

  const copyPreviewShare = useCallback(async () => {
    if (!previewShareUrl) return;
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${previewShareUrl}`);
      toast('公开只读分享链接已复制', 'success');
    } catch {
      toast('复制失败，请手动选中链接', 'error');
    }
  }, [previewShareUrl, toast]);

  const revokePreviewShare = useCallback(async () => {
    if (!previewTaskId) return;
    try {
      await del(`/api/v1/audit/tasks/${previewTaskId}/share`);
      setPreviewShareUrl('');
      toast('分享链接已撤销', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }, [previewTaskId, toast]);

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
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    setPreviewTaskId(null);
    setPreviewReportUrl(null);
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
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    let cancelled = false;
    get<SessionTask[]>(`/api/v1/agents/${agentId}/sessions/${activeSessionId}/tasks`)
      .then((tasks) => { if (!cancelled) setRuns(tasks.map(toRun)); })
      .catch((e) => { if (!cancelled) toast((e as Error).message, 'error'); });
    return () => { cancelled = true; };
  }, [activeSessionId, agentId, toast]);

  const jumpToLatest = useCallback(() => {
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, []);

  const lastScrollTopRef = useRef(0);
  const handleFlowScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const goingUp = el.scrollTop < lastScrollTopRef.current - 2;
    lastScrollTopRef.current = el.scrollTop;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 28;
    if (atBottom) {
      autoFollowRef.current = true;
      setPinnedToBottom(true);
      setDetachedHint(false);
    } else if (goingUp) {
      // 仅在用户主动向上滚动时解除自动跟随，避免平滑滚动动画误判
      autoFollowRef.current = false;
      setPinnedToBottom(false);
      if (runs.some((r) => r.status === 'running' || r.status === 'queued')) setDetachedHint(true);
    }
  }, [runs]);

  useEffect(() => {
    if (autoFollowRef.current) {
      scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
    }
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
      setPreviewReportUrl(null);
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
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    if (textOverride === undefined) setInput('');
    const key = `${Date.now()}-${Math.random()}`;
    const entry: Run = {
      key, taskId: '', input: text, steps: [], status: 'queued',
      report: null, reportUrl: null, error: null, tokens: 0, latency_ms: 0,
      retryOfTaskId,
    };
    setRuns((prev) => {
      // 从中间失败任务重试时，在该任务原位替换，保留后续问答的展示顺序
      const idx = retryOfTaskId ? prev.findIndex((r) => r.taskId === retryOfTaskId) : -1;
      if (idx < 0) return [...prev, entry];
      const next = [...prev];
      next[idx] = entry;
      return next;
    });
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
          steps: r.steps.some((x) => x.id === step.id)
            ? r.steps.map((x) => (x.id === step.id ? step : x))
            : [...r.steps, step],
        })),
        onDone: (done) => {
          patchRun(key, (r) => ({
            ...r,
            status: done.status,
            steps: done.steps?.length ? done.steps : r.steps,
            report: done.output_text,
            reportUrl: done.report_url,
            error: done.error_message,
            tokens: done.tokens,
            latency_ms: done.latency_ms,
          }));
          if (done.status === 'succeeded') {
            void openPreview(created.id, done.report_url);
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

  const activeSession = (sessions.data || []).find((s) => s.id === activeSessionId);
  const activeRun = [...runs].reverse().find((r) => r.status === 'running' || r.status === 'queued') || null;
  const activeLastStep = activeRun?.steps[activeRun.steps.length - 1];
  const activeAction = activeLastStep?.status === 'running'
    ? (activeLastStep.title || '正在推理…')
    : '正在推理…';
  const showLivePill = !pinnedToBottom && (Boolean(activeRun) || detachedHint);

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
              if (last?.taskId) void openPreview(last.taskId, last.reportUrl);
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

        <div className="ac-flow" ref={scrollRef} onScroll={handleFlowScroll}>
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
            const toolCount = run.steps.filter((s) => s.phase === 'Tool' || s.tool_name).length;
            const currentAction = lastStep?.status === 'running'
              ? (lastStep.title || '正在推理…')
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
                      <><span className="cc-glyph danger">✕</span><span>执行失败</span>{run.retryOfTaskId && <span className="ac-status-detail"> · 重试任务</span>}</>
                    ) : (
                      <>
                        <Check size={14} className="cc-check" />
                        <span>完成</span>
                        {run.retryOfTaskId && <Badge text="重试" />}
                        <span className="ac-status-detail">
                          {` · ${toolCount} 次工具调用 · ${run.tokens.toLocaleString()} tok · ${elapsed}`}
                          {run.taskId && ` · #${run.taskId.slice(0, 8)}`}
                        </span>
                      </>
                    )}
                  </div>

                  <StageTrace steps={run.steps} activeStepId={running && lastStep?.status === 'running' ? lastStep.id : null} hideReport finished={!running} />

                  {run.status === 'failed' && (
                    <div className="ac-error">
                      <div className="ac-error-text">{friendlyTaskError(run.error)}</div>
                      <button type="button" className="ac-retry-btn" onClick={() => void send(run.input, run.taskId)} disabled={submitting}>
                        <RotateCcw size={12} /> 从此处重试
                      </button>
                    </div>
                  )}

                  {run.report && (
                    <div className="ac-answer">
                      <div className="ac-answer-head">
                        <span><Check size={13} className="cc-check" /> 最终答复</span>
                        <span className="inline-controls">
                          {run.reportUrl && (
                            <a className="cc-link" href={withInline(run.reportUrl)} target="_blank" rel="noreferrer">
                              <ExternalLink size={12} /> 打开文件
                            </a>
                          )}
                          {run.taskId && <button type="button" className="cc-link" onClick={() => void openPreview(run.taskId, run.reportUrl)}>
                            <FileText size={12} /> 右侧预览
                          </button>}
                          {run.reportUrl && (
                            <a className="cc-link" href={run.reportUrl} download>
                              <Download size={12} /> 下载 .md
                            </a>
                          )}
                          <button type="button" className="cc-link" onClick={() => void copyText(run.report || '')}>
                            <Copy size={12} /> 复制答复
                          </button>
                        </span>
                      </div>
                      {run.reportUrl && (
                        <div className="ac-report-link">
                          <FileText size={13} />
                          <a href={withInline(run.reportUrl)} target="_blank" rel="noreferrer" title="在新页面打开报告文件">
                            报告文件链接
                          </a>
                          <span className="ac-report-link-hint">· 支持在线预览、下载与分享</span>
                        </div>
                      )}
                      <div className="cc-answer-body">
                        <ReportMarkdown>{run.report}</ReportMarkdown>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {showLivePill && (
          <div className={`ac-live-pill ${activeRun ? 'is-running' : 'is-done'}`} role="status" aria-live="polite">
            {activeRun ? (
              <>
                <Loader2 size={14} className="cc-spin" />
                <span className="ac-live-pill-text">任务执行中 · {activeAction}</span>
              </>
            ) : (
              <>
                <Check size={14} />
                <span className="ac-live-pill-text">任务已完成</span>
              </>
            )}
            <button type="button" className="ac-live-pill-jump" onClick={jumpToLatest}>
              <ArrowDown size={12} /> 回到最新
            </button>
          </div>
        )}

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

      {/* 右侧：报告文件预览 */}
      {previewTaskId && (
        <aside className="cc-preview">
          <div className="cc-preview-head">
            <span className="cc-preview-title"><FileText size={14} /> 报告预览</span>
            <span className="inline-controls">
              <a className="btn sm ghost" href={withInline(reportFileUrl(previewTaskId, previewReportUrl))} target="_blank" rel="noreferrer" title="在新页面打开报告文件">
                <ExternalLink size={12} /> 打开
              </a>
              <a className="btn sm ghost" href={reportFileUrl(previewTaskId, previewReportUrl)} download title="下载报告文件">
                <Download size={12} /> 下载
              </a>
              <button type="button" className="btn sm ghost" onClick={() => void copyPreviewShare()} disabled={!previewShareUrl} title="复制公开只读分享链接">
                <Share2 size={12} /> 分享
              </button>
              <button type="button" className="btn sm ghost" onClick={closePreview} title="关闭"><X size={14} /></button>
            </span>
          </div>
          <div className="cc-preview-meta">
            <a
              href={withInline(reportFileUrl(previewTaskId, previewReportUrl))}
              target="_blank"
              rel="noreferrer"
              title={reportFileUrl(previewTaskId, previewReportUrl)}
            >
              <FileText size={11} /> 报告文件 · {previewTaskId.slice(0, 8)}.md
            </a>
          </div>
          {previewShareUrl && (
            <div className="report-share-bar">
              <Share2 size={13} />
              <span style={{ flex: 1 }}>公开只读分享已开启 · 有效期至 {previewShareExp.slice(0, 10)}</span>
              <button type="button" className="btn sm ghost" onClick={() => void copyPreviewShare()} title="复制公开分享链接">复制</button>
              <button type="button" className="btn sm ghost" onClick={() => void revokePreviewShare()}>撤销</button>
            </div>
          )}
          <div className="cc-preview-body">
            {previewLoading ? (
              <div className="cc-preview-loading"><Loader2 size={16} className="cc-spin" /> 正在读取报告文件…</div>
            ) : previewMd ? (
              <div className="cc-answer-body"><ReportMarkdown>{previewMd}</ReportMarkdown></div>
            ) : (
              <div className="cc-preview-loading">暂无报告内容</div>
            )}
          </div>
        </aside>
      )}
    </div>
  );
}
