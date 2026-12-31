import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowDown, ArrowLeft, Bot, Check, Copy, Download, Edit3, ExternalLink,
  FileSpreadsheet, FileText, Loader2, MessageSquarePlus, PanelLeftOpen, Paperclip, Pause,
  Plug, RotateCcw, Send, Settings, Share2, Sparkles, Trash2, X,
} from 'lucide-react';
import { apiText, del, get, post, reportFileUrl, withInline } from '../api/client';
import { streamAgentTask } from '../api/stream';
import type { StreamStep } from '../api/stream';
import type {
  Agent, AgentSession, ChatAttachment, McpOption, SessionTask, ShareResult, SkillOption,
} from '../api/types';
import { ReportMarkdown } from '../components/ReportMarkdown';
import { Badge, Modal, useToast } from '../components/ui';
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
  mcpServerIds: string[];
  mcpServers: string[];
  attachments: ChatAttachment[];
  skillIds: string[];
  skills: Array<{ id: string; name: string; version?: string }>;
};

function loadStoredIds(key: string): string[] {
  try {
    const raw = localStorage.getItem(key);
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

function saveStoredIds(key: string, ids: string[]) {
  try {
    localStorage.setItem(key, JSON.stringify(ids));
  } catch {
    // 本地存储不可用时忽略，仅本次会话内生效
  }
}

function formatBytes(size: number): string {
  if (!size || size <= 0) return '';
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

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
    mcpServerIds: task.mcp_server_ids || [],
    mcpServers: task.mcp_servers || [],
    attachments: task.attachments || [],
    skillIds: task.skill_ids || [],
    skills: task.skills || [],
  };
}

function isTaskActive(r: Run): boolean {
  return r.status === 'running' || r.status === 'queued' || r.status === 'pausing';
}

function friendlyTaskError(msg?: string | null): string {
  if (msg && msg.includes('任务已手动暂停')) return '任务已手动暂停，可从此处继续重试';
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
  const [runsBySession, setRunsBySession] = useState<Record<string, Run[]>>({});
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
  const controllersRef = useRef<Map<string, AbortController>>(new Map());
  const sendingSessionsRef = useRef<Set<string>>(new Set());
  const activeSessionIdRef = useRef<string | null>(null);
  const timersRef = useRef<number[]>([]);
  const [pinnedToBottom, setPinnedToBottom] = useState(true);
  const [detachedHint, setDetachedHint] = useState(false);

  // 本轮引用的 MCP 服务：不写入 Agent 配置，只在输入框按次指定，后端执行时实时解析工具清单
  const mcpOptions = useQuery({
    queryKey: ['agent-mcp-options'],
    queryFn: () => get<McpOption[]>('/api/v1/agents/mcp-servers'),
    staleTime: 30_000,
  });
  const [selectedMcpIds, setSelectedMcpIds] = useState<string[]>([]);
  const [picker, setPicker] = useState<'mcp' | 'skill' | null>(null);
  const toolbarRef = useRef<HTMLDivElement>(null);
  const skipMcpPersistRef = useRef(true);
  const skipSkillPersistRef = useRef(true);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  // 本轮 Skill：按次指定，规范仅注入系统提示，不写入 Agent 配置
  const skillOptions = useQuery({
    queryKey: ['agent-skill-options'],
    queryFn: () => get<SkillOption[]>('/api/v1/agents/skills'),
    staleTime: 30_000,
  });
  const [selectedSkillIds, setSelectedSkillIds] = useState<string[]>([]);

  // 本轮上传附件：文件解析为上下文文本，发送时只携带附件 id，不写入数据资源
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  const [pendingFiles, setPendingFiles] = useState<Array<{ key: string; name: string; size: number }>>([]);
  const [dragActive, setDragActive] = useState(false);
  const dragDepthRef = useRef(0);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    skipMcpPersistRef.current = true;
    skipSkillPersistRef.current = true;
    setSelectedMcpIds(loadStoredIds(`aipostway:mcp:${agentId}`));
    setSelectedSkillIds(loadStoredIds(`aipostway:skill:${agentId}`));
    setPicker(null);
    setAttachments([]);
    setPendingFiles([]);
    setSidebarOpen(false);
  }, [agentId]);
  useEffect(() => {
    if (!agentId) return;
    if (skipMcpPersistRef.current) {
      skipMcpPersistRef.current = false;
      return;
    }
    saveStoredIds(`aipostway:mcp:${agentId}`, selectedMcpIds);
  }, [agentId, selectedMcpIds]);
  useEffect(() => {
    if (!agentId) return;
    if (skipSkillPersistRef.current) {
      skipSkillPersistRef.current = false;
      return;
    }
    saveStoredIds(`aipostway:skill:${agentId}`, selectedSkillIds);
  }, [agentId, selectedSkillIds]);
  useEffect(() => {
    if (!picker) return;
    function onDown(e: MouseEvent) {
      if (toolbarRef.current && !toolbarRef.current.contains(e.target as Node)) setPicker(null);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setPicker(null);
    }
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [picker]);
  const availableMcp = mcpOptions.data || [];
  const selectedMcp = selectedMcpIds
    .map((id) => availableMcp.find((s) => s.id === id))
    .filter((s): s is McpOption => Boolean(s));
  const effectiveMcpIds = selectedMcp.map((s) => s.id);
  const toggleMcp = useCallback((id: string) => {
    setSelectedMcpIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }, []);
  const availableSkills = skillOptions.data || [];
  const selectedSkills = selectedSkillIds
    .map((id) => availableSkills.find((s) => s.id === id))
    .filter((s): s is SkillOption => Boolean(s));
  const toggleSkill = useCallback((id: string) => {
    setSelectedSkillIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }, []);

  const [cancelPending, setCancelPending] = useState(false);
  const [appendConfirmText, setAppendConfirmText] = useState<string | null>(null);
  const [appendPending, setAppendPending] = useState(false);
  const runs = activeSessionId ? (runsBySession[activeSessionId] || []) : [];
  const activeRun = [...runs].reverse().find(isTaskActive) || null;
  const submitting = Boolean(activeRun) || (activeSessionId ? sendingSessionsRef.current.has(activeSessionId) : false);

  const patchRun = useCallback((sessionId: string, key: string, updater: (r: Run) => Run) => {
    setRunsBySession((prev) => ({
      ...prev,
      [sessionId]: (prev[sessionId] || []).map((r) => (r.key === key ? updater(r) : r)),
    }));
  }, []);

  const abortSessionStreams = useCallback((sessionId: string) => {
    for (const [key, controller] of controllersRef.current.entries()) {
      if (key.startsWith(`${sessionId}::`)) {
        controller.abort();
        controllersRef.current.delete(key);
      }
    }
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
    timersRef.current.push(
      window.setTimeout(() => void qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] }), 800),
      window.setTimeout(() => void qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] }), 2500),
    );
  }, [qc, agentId]);

  // 初始化：确保当前 Agent 至少有一个默认名为「新建会话」的会话
  useEffect(() => {
    let cancelled = false;
    controllersRef.current.forEach((c) => c.abort());
    controllersRef.current.clear();
    sendingSessionsRef.current.clear();
    setRunsBySession({});
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    setPreviewTaskId(null);
    setPreviewReportUrl(null);
    setPreviewMd(null);
    setActiveSessionId(null);
    activeSessionIdRef.current = null;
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
        activeSessionIdRef.current = list[0].id;
        qc.setQueryData(['agent-sessions', agentId], list);
      } catch (e) {
        if (!cancelled) toast((e as Error).message, 'error');
      }
    }
    void init();
    return () => { cancelled = true; };
  }, [agentId, qc, toast]);

  useEffect(() => {
    activeSessionIdRef.current = activeSessionId;
    closePreview();
    setEditingKey(null);
  }, [activeSessionId, closePreview]);

  // 切换会话时加载该会话的历史问答与执行轨迹；正在流式执行的任务保留本地实时状态
  useEffect(() => {
    if (!activeSessionId || !agentId) return;
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    let cancelled = false;
    const sid = activeSessionId;
    get<SessionTask[]>(`/api/v1/agents/${agentId}/sessions/${sid}/tasks`)
      .then((tasks) => {
        if (cancelled) return;
        setRunsBySession((prev) => {
          const loaded = tasks.map(toRun);
          const live = (prev[sid] || []).filter((r) => isTaskActive(r) || !r.taskId);
          for (const r of live) {
            const idx = r.taskId ? loaded.findIndex((x) => x.taskId === r.taskId) : -1;
            if (idx < 0) loaded.push(r);
            else if (loaded[idx].status !== 'succeeded' && loaded[idx].status !== 'failed') loaded[idx] = r;
          }
          return { ...prev, [sid]: loaded };
        });
      })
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
    controllersRef.current.forEach((c) => c.abort());
    controllersRef.current.clear();
    timersRef.current.forEach((t) => window.clearTimeout(t));
  }, []);

  async function newSession() {
    try {
      const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
      setActiveSessionId(created.id);
      activeSessionIdRef.current = created.id;
      setInput('');
      setAttachments([]);
      setPendingFiles([]);
      setPicker(null);
      setSidebarOpen(false);
      await qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] });
      toast('已新建会话「新建会话」', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function removeSession(sessionId: string, title: string) {
    if (!window.confirm(`确认删除会话「${title}」？任务审计记录仍会保留。`)) return;
    try {
      const hadRunning = (runsBySession[sessionId] || []).some(
        (r) => r.status === 'running' || r.status === 'queued'
      );
      await del(`/api/v1/agents/${agentId}/sessions/${sessionId}`);
      abortSessionStreams(sessionId);
      sendingSessionsRef.current.delete(sessionId);
      setRunsBySession((prev) => {
        const next = { ...prev };
        delete next[sessionId];
        return next;
      });
      await qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] });
      const remaining = await get<AgentSession[]>(`/api/v1/agents/${agentId}/sessions`);
      if (activeSessionIdRef.current === sessionId) {
        if (remaining.length) {
          setActiveSessionId(remaining[0].id);
          activeSessionIdRef.current = remaining[0].id;
        } else {
          const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
          setActiveSessionId(created.id);
          activeSessionIdRef.current = created.id;
        }
      }
      toast(hadRunning ? '会话已删除，后台任务仍将在审计中完成' : '会话已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function removeAttachment(id: string) {
    setAttachments((prev) => prev.filter((a) => a.id !== id));
  }

  async function uploadFiles(files: File[]) {
    if (!files.length || !agent) return;
    const room = 6 - attachments.length - pendingFiles.length;
    if (room <= 0) {
      toast('单次最多上传 6 个附件，请先发送或移除已有附件', 'error');
      return;
    }
    if (files.length > room) toast(`单次最多 6 个附件，已选取前 ${room} 个`, 'error');
    for (const file of files.slice(0, room)) {
      if (file.size > 20 * 1024 * 1024) {
        toast(`${file.name} 超过 20MB 上限，已跳过`, 'error');
        continue;
      }
      const key = `${Date.now()}-${Math.random()}`;
      setPendingFiles((prev) => [...prev, { key, name: file.name, size: file.size }]);
      try {
        const fd = new FormData();
        fd.append('file', file);
        const meta = await post<ChatAttachment>('/api/v1/agents/attachments', fd);
        setAttachments((prev) => [...prev, meta]);
      } catch (e) {
        toast((e as Error).message || `${file.name} 上传失败`, 'error');
      } finally {
        setPendingFiles((prev) => prev.filter((p) => p.key !== key));
      }
    }
    setPicker(null);
  }

  async function send(
    textOverride?: string,
    retryOfTaskId?: string,
    mcpOverride?: string[],
    attachmentOverride?: ChatAttachment[],
    skillOverride?: Array<{ id: string; name: string; version?: string }>,
  ) {
    const attList = attachmentOverride ?? attachments;
    const attIds = attList.map((a) => a.id);
    const rawText = (textOverride ?? input).trim();
    const text = rawText || (attIds.length ? '请分析我上传的附件' : '');
    if (!text || !agent) return;
    const mcpIds = mcpOverride ?? effectiveMcpIds;
    const mcpNames = mcpIds
      .map((id) => availableMcp.find((s) => s.id === id)?.name || '')
      .filter((n) => Boolean(n));
    const skillList = skillOverride ?? selectedSkills.map((s) => ({ id: s.id, name: s.name, version: s.version }));
    const skillIds = skillList.map((s) => s.id);
    const fromComposer = textOverride === undefined;
    let sid = activeSessionIdRef.current || activeSessionId;
    if (!sid) {
      try {
        const created = await post<AgentSession>(`/api/v1/agents/${agentId}/sessions`, { title: '新建会话' });
        sid = created.id;
        setActiveSessionId(sid);
        activeSessionIdRef.current = sid;
        await qc.invalidateQueries({ queryKey: ['agent-sessions', agentId] });
      } catch (e) {
        toast((e as Error).message, 'error');
        return;
      }
    }
    if (sendingSessionsRef.current.has(sid)) return;
    if ((runsBySession[sid] || []).some(isTaskActive)) return;
    if (!agent.model_name) {
      toast('该 Agent 尚未绑定模型，请先在「模型配置」中添加并选择模型', 'error');
      return;
    }
    sendingSessionsRef.current.add(sid);
    setEditingKey(null);
    autoFollowRef.current = true;
    setPinnedToBottom(true);
    setDetachedHint(false);
    if (fromComposer) {
      setInput('');
      setAttachments([]);
      setPendingFiles([]);
      setPicker(null);
    }
    const key = `${sid}::${Date.now()}-${Math.random()}`;
    const entry: Run = {
      key, taskId: '', input: text, steps: [], status: 'queued',
      report: null, reportUrl: null, error: null, tokens: 0, latency_ms: 0,
      retryOfTaskId,
      mcpServerIds: mcpIds,
      mcpServers: mcpNames,
      attachments: attList,
      skillIds,
      skills: skillList,
    };
    setRunsBySession((prev) => {
      const list = prev[sid] || [];
      // 从中间失败任务重试时，在该任务原位替换，保留后续问答的展示顺序
      const idx = retryOfTaskId ? list.findIndex((r) => r.taskId === retryOfTaskId) : -1;
      if (idx < 0) return { ...prev, [sid]: [...list, entry] };
      const next = [...list];
      next[idx] = entry;
      return { ...prev, [sid]: next };
    });
    const controller = new AbortController();
    controllersRef.current.set(key, controller);
    try {
      const created = await post<{ id: string; session_id: string }>('/api/v1/agents/tasks', {
        agent_id: agent.id,
        input_text: text,
        session_id: sid,
        retry_of_task_id: retryOfTaskId || undefined,
        mcp_server_ids: mcpIds,
        attachments: attIds,
        skill_ids: skillIds,
      });
      patchRun(sid, key, (r) => ({ ...r, taskId: created.id, status: 'running' }));
      qc.invalidateQueries({ queryKey: ['stats'] });
      await streamAgentTask(created.id, {
        onStatus: (status) => patchRun(sid, key, (r) => ({ ...r, status })),
        onStep: (step) => patchRun(sid, key, (r) => ({
          ...r,
          steps: r.steps.some((x) => x.id === step.id)
            ? r.steps.map((x) => (x.id === step.id ? step : x))
            : [...r.steps, step],
        })),
        onDone: (done) => {
          patchRun(sid, key, (r) => ({
            ...r,
            status: done.status,
            steps: done.steps?.length ? done.steps : r.steps,
            report: done.output_text,
            reportUrl: done.report_url,
            error: done.error_message,
            tokens: done.tokens,
            latency_ms: done.latency_ms,
          }));
          if (done.status === 'succeeded' && activeSessionIdRef.current === sid) {
            void openPreview(created.id, done.report_url);
          }
          refreshSessionsAfterAnswer();
          qc.invalidateQueries({ queryKey: ['stats'] });
          qc.invalidateQueries({ queryKey: ['audit-tasks-all'] });
        },
        onError: (message) => patchRun(sid, key, (r) => ({ ...r, status: 'failed', error: message })),
        onTimeout: () => patchRun(sid, key, (r) => ({ ...r, error: '连接超时，请前往设置查看任务最终结果' })),
      }, controller.signal);
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        toast((e as Error).message, 'error');
        patchRun(sid, key, (r) => ({ ...r, status: 'failed', error: (e as Error).message }));
      }
    } finally {
      sendingSessionsRef.current.delete(sid);
      controllersRef.current.delete(key);
    }
  }

  async function pauseTask() {
    const target = activeRun;
    const sid = activeSessionId;
    if (!target?.taskId || !sid || target.status === 'pausing' || cancelPending) return;
    setCancelPending(true);
    try {
      const res = await post<{ status?: string; cancelled?: boolean }>(
        `/api/v1/agents/tasks/${target.taskId}/cancel`,
        {},
      );
      if (res?.status === 'failed') {
        // 执行进程已失联（如服务重启）：后端已直接收束为暂停，无需等待步骤边界
        patchRun(sid, target.key, (r) => ({ ...r, status: 'failed', error: '任务已手动暂停' }));
        toast('任务已暂停', 'success');
      } else {
        patchRun(sid, target.key, (r) => ({ ...r, status: 'pausing' }));
        toast('已发送暂停指令，正在收束当前步骤…', 'success');
      }
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setCancelPending(false);
    }
  }

  function handleComposerSubmit() {
    const text = input.trim();
    if ((!text && !attachments.length) || !agent) return;
    if (pendingFiles.length) {
      toast('附件正在上传解析，请稍候再发送', 'error');
      return;
    }
    if (activeRun?.taskId && isTaskActive(activeRun)) {
      if (attachments.length) {
        toast('当前任务执行中，附件请在本轮完成后的下一次提问中上传', 'error');
        return;
      }
      setAppendConfirmText(text);
      return;
    }
    void send();
  }

  async function confirmAppend() {
    const text = appendConfirmText;
    const target = activeRun;
    if (!text || !target?.taskId) return;
    setAppendPending(true);
    try {
      await post(`/api/v1/agents/tasks/${target.taskId}/append`, { instruction: text });
      setInput('');
      setAppendConfirmText(null);
      autoFollowRef.current = true;
      setPinnedToBottom(true);
      setDetachedHint(false);
      toast('已追加到当前任务，Agent 将在后续推理中纳入该要求', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setAppendPending(false);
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
  const activeLastStep = activeRun?.steps[activeRun.steps.length - 1];
  const activeAction = activeLastStep?.status === 'running'
    ? (activeLastStep.title || '正在推理…')
    : '正在推理…';
  const showLivePill = !pinnedToBottom && (Boolean(activeRun) || detachedHint);

  return (
    <div className={`ac-layout${sidebarOpen ? ' is-sidebar-open' : ''}`}>
      {/* 左侧：返回列表 → 新建会话 → 历史会话列表 */}
      <aside className="ac-sidebar" aria-label="会话列表">
        <div className="ac-sidebar-head">
          <Link to="/agents" className="ac-back"><ArrowLeft size={15} /> 返回 Agent 列表</Link>
          <button
            type="button"
            className="ac-sidebar-close"
            onClick={() => setSidebarOpen(false)}
            aria-label="收起会话列表"
          ><X size={15} /></button>
        </div>
        <div className="ac-new-wrap">
          <button type="button" className="ac-new-btn" onClick={() => void newSession()}>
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
              onClick={() => { setActiveSessionId(s.id); setSidebarOpen(false); }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => { if (e.key === 'Enter') { setActiveSessionId(s.id); setSidebarOpen(false); } }}
            >
              <div className="ac-session-title" title={s.title}>
                {(runsBySession[s.id] || []).some(isTaskActive) && (
                  <Loader2 size={11} className="cc-spin ac-session-spin" />
                )}
                {s.title}
              </div>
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
        <div className="ac-sidebar-foot">
          <Link
            to={`/agents/${agentId}/settings`}
            className="ac-settings-btn"
            title="Agent 设置"
            aria-label="Agent 设置"
          ><Settings size={16} /></Link>
        </div>
      </aside>
      <div className="ac-sidebar-scrim" onClick={() => setSidebarOpen(false)} />

      {/* 中间：左右分置对话区（左模型回答 / 右用户提问） */}
      <main
        className="ac-main"
        onDragEnter={(e) => {
          if (!e.dataTransfer.types.includes('Files')) return;
          e.preventDefault();
          dragDepthRef.current += 1;
          setDragActive(true);
        }}
        onDragOver={(e) => {
          if (!e.dataTransfer.types.includes('Files')) return;
          e.preventDefault();
          e.dataTransfer.dropEffect = 'copy';
        }}
        onDragLeave={(e) => {
          if (!e.dataTransfer.types.includes('Files')) return;
          dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
          if (dragDepthRef.current === 0) setDragActive(false);
        }}
        onDrop={(e) => {
          if (!e.dataTransfer.files?.length) return;
          e.preventDefault();
          dragDepthRef.current = 0;
          setDragActive(false);
          void uploadFiles(Array.from(e.dataTransfer.files));
        }}
      >
        {dragActive && (
          <div className="ac-drop-mask" role="status">
            <div className="ac-drop-card">
              <Paperclip size={22} />
              <strong>释放以上传附件</strong>
              <span>支持 PDF / Word / Excel / CSV / 文本，单文件 ≤ 20MB，最多 6 个</span>
            </div>
          </div>
        )}
        <div className="ac-header">
          <button
            type="button"
            className="ac-sidebar-toggle"
            onClick={() => setSidebarOpen(true)}
            aria-label="展开会话列表"
            title="会话列表"
          ><PanelLeftOpen size={16} /></button>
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
            const running = isTaskActive(run);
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
                          onClick={() => void send(draftText, undefined, run.mcpServerIds, run.attachments, run.skills)}>
                          <Send size={12} /> 保存并重新发送
                        </button>
                        <button type="button" className="btn sm ghost" onClick={() => setEditingKey(null)}>取消</button>
                      </div>
                    </div>
                  ) : (
                    <div className="ac-user-stack">
                      <div className="ac-user-bubble">{run.input}</div>
                      {(run.attachments?.length || 0) > 0 && (
                        <div className="ac-user-files" title="本条消息上传的附件">
                          {run.attachments.map((a) => (
                            <span key={a.id} className="ac-file-tag" title={`${a.name} · ${a.summary}`}>
                              {a.kind === 'table' ? <FileSpreadsheet size={11} /> : <FileText size={11} />}
                              <span className="ac-file-tag-name">{a.name}</span>
                            </span>
                          ))}
                        </div>
                      )}
                      {((run.mcpServers?.length || 0) > 0 || (run.skills?.length || 0) > 0) && (
                        <div className="ac-user-mcp" title="本条消息引用的能力">
                          {run.skills?.map((s) => (
                            <span key={s.id} className="ac-mcp-tag is-skill"><Sparkles size={10} /> {s.name}</span>
                          ))}
                          {run.mcpServers?.map((name) => (
                            <span key={name} className="ac-mcp-tag"><Plug size={10} /> {name}</span>
                          ))}
                        </div>
                      )}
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
                        <span>{run.status === 'pausing' ? '正在暂停…' : currentAction}</span>
                        <span className="ac-status-detail">{toolCount ? ` · ${toolCount} 次工具调用` : ' · 正在准备'}</span>
                      </>
                    ) : run.status === 'failed' ? (
                      run.error === '任务已手动暂停' ? (
                        <><Pause size={13} className="ac-status-pause" /><span>已暂停</span>{run.retryOfTaskId && <span className="ac-status-detail"> · 重试任务</span>}</>
                      ) : (
                        <><span className="cc-glyph danger">✕</span><span>执行失败</span>{run.retryOfTaskId && <span className="ac-status-detail"> · 重试任务</span>}</>
                      )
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
                      <button type="button" className="ac-retry-btn" onClick={() => void send(run.input, run.taskId, run.mcpServerIds, run.attachments, run.skills)} disabled={submitting}>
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
                <span className="ac-live-pill-text">
                  {activeRun.status === 'pausing' ? '正在暂停任务…' : `任务执行中 · ${activeAction}`}
                </span>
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

        <div className={`ac-composer${dragActive ? ' is-drag' : ''}`}>
          <div className="ac-composer-shell">
            {(attachments.length > 0 || pendingFiles.length > 0 || selectedMcp.length > 0 || selectedSkills.length > 0) && (
              <div className="ac-composer-chips">
                {attachments.map((a) => (
                  <span key={a.id} className="ac-chip ac-chip-file" title={`${a.name} · ${a.summary}`}>
                    {a.kind === 'table' ? <FileSpreadsheet size={13} /> : <FileText size={13} />}
                    <span className="ac-chip-text">
                      <strong>{a.name}</strong>
                      <em>{a.summary || formatBytes(a.size)}</em>
                    </span>
                    <button type="button" onClick={() => removeAttachment(a.id)} aria-label={`移除 ${a.name}`}>
                      <X size={12} />
                    </button>
                  </span>
                ))}
                {pendingFiles.map((p) => (
                  <span key={p.key} className="ac-chip ac-chip-file is-uploading">
                    <Loader2 size={13} className="cc-spin" />
                    <span className="ac-chip-text">
                      <strong>{p.name}</strong>
                      <em>上传解析中… {formatBytes(p.size)}</em>
                    </span>
                  </span>
                ))}
                {selectedMcp.map((s) => (
                  <span
                    key={s.id}
                    className="ac-chip ac-chip-mcp"
                    title={`${s.status === 'online' ? '在线' : '离线'} · ${s.tool_count} 个工具${s.tools.length ? '：' + s.tools.slice(0, 10).join('、') : ''}`}
                  >
                    <span className={`ac-mcp-dot ${s.status === 'online' ? 'is-on' : 'is-off'}`} />
                    <span className="ac-chip-label">{s.name}</span>
                    <button type="button" onClick={() => toggleMcp(s.id)} aria-label={`移除 ${s.name}`}>
                      <X size={11} />
                    </button>
                  </span>
                ))}
                {selectedSkills.map((s) => (
                  <span key={s.id} className="ac-chip ac-chip-skill" title={s.description || s.name}>
                    <Sparkles size={11} />
                    <span className="ac-chip-label">{s.name}</span>
                    <button type="button" onClick={() => toggleSkill(s.id)} aria-label={`移除 ${s.name}`}>
                      <X size={11} />
                    </button>
                  </span>
                ))}
              </div>
            )}
            <textarea
              className="ac-textarea"
              rows={2}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleComposerSubmit();
                }
              }}
              placeholder={agent
                ? (activeRun
                  ? '任务执行中，可补充新要求，Enter 追加到当前任务…'
                  : `向 ${agent.name} 提问，可拖入文件或点击左下角上传附件，Enter 发送…`)
                : '请输入问题…'}
              disabled={!agent}
            />
            <div className="ac-composer-bar">
              <div className="ac-composer-tools" ref={toolbarRef}>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  hidden
                  accept=".pdf,.docx,.txt,.md,.markdown,.csv,.tsv,.xlsx,.xls,.json,.log,.py,.sql,.js,.ts,.tsx,.yaml,.yml,.xml,.html,.css"
                  onChange={(e) => {
                    void uploadFiles(Array.from(e.target.files || []));
                    e.target.value = '';
                  }}
                />
                <button
                  type="button"
                  className="ac-tool-btn"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={!agent || attachments.length + pendingFiles.length >= 6}
                  title="上传附件：支持 PDF / Word / Excel / CSV / 文本，单文件 ≤ 20MB，最多 6 个"
                >
                  <Paperclip size={14} /><span>上传文件</span>
                </button>
                <button
                  type="button"
                  className={`ac-tool-btn${picker === 'mcp' ? ' is-active' : ''}`}
                  onClick={() => setPicker((v) => (v === 'mcp' ? null : 'mcp'))}
                  title="引用 MCP 服务：不写入 Agent 配置，仅本条消息生效，执行时实时解析工具清单"
                >
                  <Plug size={14} /><span>MCP</span>
                  {selectedMcp.length > 0 && <span className="ac-tool-badge">{selectedMcp.length}</span>}
                </button>
                <button
                  type="button"
                  className={`ac-tool-btn${picker === 'skill' ? ' is-active' : ''}`}
                  onClick={() => setPicker((v) => (v === 'skill' ? null : 'skill'))}
                  title="引用 Skill：仅本条消息生效，规范注入系统提示"
                >
                  <Sparkles size={14} /><span>Skill</span>
                  {selectedSkills.length > 0 && <span className="ac-tool-badge">{selectedSkills.length}</span>}
                </button>

                {picker === 'mcp' && (
                  <div className="ac-popover" role="dialog" aria-label="选择 MCP 服务">
                    <div className="ac-popover-head">
                      <div className="ac-popover-heading">
                        <span className="ac-popover-icon"><Plug size={15} /></span>
                        <div>
                          <strong>引用 MCP 服务</strong>
                          <span>仅本条消息生效，执行时实时读取 tools/list，第三方函数变更无需改配置</span>
                        </div>
                      </div>
                      <button type="button" className="ac-popover-close" onClick={() => setPicker(null)} aria-label="关闭">
                        <X size={14} />
                      </button>
                    </div>
                    <div className="ac-popover-body">
                      {mcpOptions.isLoading ? (
                        <div className="ac-popover-empty"><Loader2 size={14} className="cc-spin" /> 正在加载 MCP 服务…</div>
                      ) : mcpOptions.error ? (
                        <div className="ac-popover-empty is-error">加载失败：{(mcpOptions.error as Error).message}</div>
                      ) : availableMcp.length === 0 ? (
                        <div className="ac-popover-empty">尚未登记 MCP Server，请先前往「MCP 与 Skill」添加。</div>
                      ) : (
                        <div className="ac-option-list">
                          {availableMcp.map((s) => {
                            const checked = selectedMcpIds.includes(s.id);
                            return (
                              <label key={s.id} className={`ac-option-card${checked ? ' is-checked' : ''}`}>
                                <input type="checkbox" checked={checked} onChange={() => toggleMcp(s.id)} />
                                <span className={`ac-mcp-dot ${s.status === 'online' ? 'is-on' : 'is-off'}`} />
                                <span className="ac-option-main">
                                  <span className="ac-option-title">
                                    <span className="ac-option-name">{s.name}</span>
                                    <span className={`ac-option-pill ${s.status === 'online' ? 'is-on' : 'is-off'}`}>
                                      {s.status === 'online' ? '在线' : '离线'}
                                    </span>
                                  </span>
                                  <span className="ac-option-meta">
                                    {s.tool_count} 个工具
                                    {s.tools.length > 0 ? ` · ${s.tools.slice(0, 6).join(' / ')}${s.tools.length > 6 ? ' …' : ''}` : ''}
                                  </span>
                                </span>
                                <span className="ac-option-check">{checked && <Check size={12} />}</span>
                              </label>
                            );
                          })}
                        </div>
                      )}
                    </div>
                    <div className="ac-popover-foot">
                      <span>已选 {selectedMcp.length} 个 MCP 服务</span>
                      <span className="inline-controls">
                        <button type="button" className="btn sm ghost" onClick={() => setSelectedMcpIds([])} disabled={!selectedMcp.length}>清空</button>
                        <button type="button" className="btn sm primary" onClick={() => setPicker(null)}>完成</button>
                      </span>
                    </div>
                  </div>
                )}

                {picker === 'skill' && (
                  <div className="ac-popover" role="dialog" aria-label="选择 Skill">
                    <div className="ac-popover-head">
                      <div className="ac-popover-heading">
                        <span className="ac-popover-icon is-skill"><Sparkles size={15} /></span>
                        <div>
                          <strong>引用 Skill 规范</strong>
                          <span>仅本条消息生效，Skill 的流程与输出规范会注入本轮系统提示</span>
                        </div>
                      </div>
                      <button type="button" className="ac-popover-close" onClick={() => setPicker(null)} aria-label="关闭">
                        <X size={14} />
                      </button>
                    </div>
                    <div className="ac-popover-body">
                      {skillOptions.isLoading ? (
                        <div className="ac-popover-empty"><Loader2 size={14} className="cc-spin" /> 正在加载 Skill…</div>
                      ) : skillOptions.error ? (
                        <div className="ac-popover-empty is-error">加载失败：{(skillOptions.error as Error).message}</div>
                      ) : availableSkills.length === 0 ? (
                        <div className="ac-popover-empty">尚未登记 Skill，请先前往「MCP 与 Skill」添加。</div>
                      ) : (
                        <div className="ac-option-list">
                          {availableSkills.map((s) => {
                            const checked = selectedSkillIds.includes(s.id);
                            return (
                              <label key={s.id} className={`ac-option-card${checked ? ' is-checked' : ''}`}>
                                <input type="checkbox" checked={checked} onChange={() => toggleSkill(s.id)} />
                                <span className="ac-option-skill-icon"><Sparkles size={13} /></span>
                                <span className="ac-option-main">
                                  <span className="ac-option-title">
                                    <span className="ac-option-name">{s.name}</span>
                                    <span className="ac-option-pill is-version">v{s.version || '1.0.0'}</span>
                                  </span>
                                  <span className="ac-option-meta">{s.description || '未填写 Skill 说明'}</span>
                                </span>
                                <span className="ac-option-check">{checked && <Check size={12} />}</span>
                              </label>
                            );
                          })}
                        </div>
                      )}
                    </div>
                    <div className="ac-popover-foot">
                      <span>已选 {selectedSkills.length} 个 Skill</span>
                      <span className="inline-controls">
                        <button type="button" className="btn sm ghost" onClick={() => setSelectedSkillIds([])} disabled={!selectedSkills.length}>清空</button>
                        <button type="button" className="btn sm primary" onClick={() => setPicker(null)}>完成</button>
                      </span>
                    </div>
                  </div>
                )}
              </div>
              <div className="ac-composer-actions">
                <span className="ac-composer-hint">
                  {pendingFiles.length
                    ? '附件上传解析中…'
                    : activeRun
                      ? '可继续输入以追加要求'
                      : 'Enter 发送 · Shift+Enter 换行'}
                </span>
                {activeRun && Boolean(input.trim()) && (
                  <button
                    type="button"
                    className="cc-pause-icon"
                    onClick={() => void pauseTask()}
                    disabled={cancelPending}
                    title="暂停任务"
                    aria-label="暂停任务"
                  >{cancelPending ? <Loader2 size={14} className="cc-spin" /> : <Pause size={14} />}</button>
                )}
                <button
                  type="button"
                  className={`ac-send-btn ${activeRun && !input.trim() ? 'is-pause' : ''}`}
                  onClick={() => void (activeRun && input.trim() ? handleComposerSubmit() : activeRun ? pauseTask() : send())}
                  disabled={!agent || pendingFiles.length > 0 || (!activeRun && (submitting || (!input.trim() && !attachments.length))) || cancelPending}
                >
                  {activeRun ? (
                    input.trim() ? <Send size={15} /> : (cancelPending ? <Loader2 size={15} className="cc-spin" /> : <Pause size={15} />)
                  ) : (
                    pendingFiles.length ? <Loader2 size={15} className="cc-spin" />
                      : (submitting ? <Loader2 size={15} className="cc-spin" /> : <Send size={15} />)
                  )}
                  {activeRun
                    ? (input.trim() ? '追加要求' : (cancelPending ? '暂停中' : '暂停任务'))
                    : (pendingFiles.length ? '上传中' : (submitting ? '执行中' : '发送'))}
                </button>
              </div>
            </div>
          </div>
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

      {appendConfirmText && (
        <Modal
          title="追加新要求到当前任务"
          onClose={() => setAppendConfirmText(null)}
          footer={<>
            <button type="button" className="btn sm" onClick={() => setAppendConfirmText(null)}>取消</button>
            <button type="button" className="btn sm primary" onClick={() => void confirmAppend()} disabled={appendPending}>
              {appendPending ? <Loader2 size={14} className="cc-spin" /> : <Send size={14} />}
              确认追加
            </button>
          </>}
        >
          <div style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--text-secondary)' }}>
            当前任务正在执行。确认后会把以下新要求注入当前任务的后续推理，Agent 将在接下来的步骤与最终答复中一并考虑，不会新建任务或打断已完成的步骤。
          </div>
          <div className="ac-append-preview">{appendConfirmText}</div>
        </Modal>
      )}
    </div>
  );
}
