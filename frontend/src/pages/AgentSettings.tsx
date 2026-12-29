import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ArrowLeft, BookOpen, Check, ChevronLeft, ChevronRight, Database, Download,
  FileSpreadsheet, FileText, Link2, MessageSquare, Pencil, Plus, RefreshCw, Save,
  Search, Settings2, Share2, ShieldCheck, Sparkles, Trash2, Upload, X,
} from 'lucide-react';
import { apiText, del, get, patch, post } from '../api/client';
import type {
  Agent, AgentKnowledge, AgentResource, AgentTask, AuditPageResult, Provider, ShareResult,
} from '../api/types';
import { Badge, Card, Modal, StateView, formatNumber, formatTime, useToast } from '../components/ui';
import { StageTrace } from '../components/StageTrace';

type Section = 'basic' | 'data' | 'knowledge' | 'audit';
type AuditFilters = {
  keyword: string;
  status: string;
  session_id: string;
  created_from: string;
  created_to: string;
};

const EMPTY_FILTERS: AuditFilters = {
  keyword: '', status: '', session_id: '', created_from: '', created_to: '',
};

const SECTIONS: Array<{ key: Section; label: string; icon: typeof Settings2; desc: string }> = [
  { key: 'basic', label: '基础配置', icon: Settings2, desc: '名称、描述、系统提示词与绑定模型' },
  { key: 'data', label: '数据接入', icon: Database, desc: '上传 Excel / CSV 数据文件并真实解析' },
  { key: 'knowledge', label: '知识库', icon: BookOpen, desc: '导入 PDF / MD 报告模板或手动输入知识' },
  { key: 'audit', label: '审计', icon: ShieldCheck, desc: '历史任务筛选、推理过程与报告分享' },
];

export function AgentSettingsPage() {
  const { agentId = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [section, setSection] = useState<Section>('basic');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [deletingTask, setDeletingTask] = useState<AgentTask | null>(null);
  const [reportTask, setReportTask] = useState<AgentTask | null>(null);
  const [reportMd, setReportMd] = useState('');
  const [reportLoading, setReportLoading] = useState(false);
  const [shareUrl, setShareUrl] = useState('');
  const [shareExp, setShareExp] = useState('');
  const [dbForm, setDbForm] = useState({ name: '', uri: '' });
  const [uploadingData, setUploadingData] = useState(false);
  const [uploadingKb, setUploadingKb] = useState(false);
  const [manualTitle, setManualTitle] = useState('');
  const [manualContent, setManualContent] = useState('');
  const [editingKb, setEditingKb] = useState<AgentKnowledge | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editContent, setEditContent] = useState('');
  const [filters, setFilters] = useState<AuditFilters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [draft, setDraft] = useState({
    name: '', description: '', system_prompt: '', model_name: '', max_steps: 8,
  });
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);

  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const models = (providers.data || []).flatMap((p) => p.models.filter((m) => m.enabled).map((m) => ({ ...m, provider_name: p.name })));
  const agent = (agents.data || []).find((a) => a.id === agentId);

  useEffect(() => {
    if (agent && !dirty) {
      setDraft({
        name: agent.name,
        description: agent.description || '',
        system_prompt: agent.system_prompt || '',
        model_name: agent.model_name || '',
        max_steps: Number(agent.config_json?.max_steps ?? 8),
      });
    }
  }, [agent, dirty]);

  useEffect(() => {
    setDirty(false);
    setSelectedId(null);
    setReportTask(null);
    setDeletingTask(null);
    setFilters(EMPTY_FILTERS);
    setPage(1);
  }, [agentId]);

  useEffect(() => {
    if (!selectedId && !reportTask) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setSelectedId(null);
        setReportTask(null);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selectedId, reportTask]);

  async function saveSettings() {
    if (!agent || !draft.name.trim()) {
      toast('请填写 Agent 名称', 'error');
      return;
    }
    if (!Number.isInteger(draft.max_steps) || draft.max_steps < 1 || draft.max_steps > 64) {
      toast('最大执行步骤数须为 1~64 之间的整数', 'error');
      return;
    }
    setSaving(true);
    try {
      await patch(`/api/v1/agents/${agentId}`, {
        name: draft.name.trim(),
        description: draft.description,
        system_prompt: draft.system_prompt,
        model_name: draft.model_name,
        config_json: { max_steps: draft.max_steps },
      });
      await qc.invalidateQueries({ queryKey: ['agents'] });
      setDirty(false);
      toast('Agent 配置已保存', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSaving(false);
    }
  }

  const resources = useQuery({
    queryKey: ['agent-resources', agentId],
    queryFn: () => get<AgentResource[]>(`/api/v1/agents/${agentId}/resources`),
    enabled: Boolean(agentId),
  });
  const knowledge = useQuery({
    queryKey: ['agent-knowledge', agentId],
    queryFn: () => get<AgentKnowledge[]>(`/api/v1/agents/${agentId}/knowledge`),
    enabled: Boolean(agentId),
  });

  const auditParams = new URLSearchParams({
    agent_id: agentId, page: String(page), page_size: String(pageSize),
  });
  if (filters.keyword.trim()) auditParams.set('keyword', filters.keyword.trim());
  if (filters.status) auditParams.set('status', filters.status);
  if (filters.session_id.trim()) auditParams.set('session_id', filters.session_id.trim());
  if (filters.created_from) auditParams.set('created_from', filters.created_from);
  if (filters.created_to) auditParams.set('created_to', filters.created_to);
  const tasks = useQuery({
    queryKey: ['agent-audit', agentId, filters, page, pageSize],
    queryFn: () => get<AuditPageResult>(`/api/v1/audit/tasks/paged?${auditParams.toString()}`),
    enabled: Boolean(agentId),
  });
  const detail = useQuery({
    queryKey: ['audit-task', selectedId],
    queryFn: () => get<AgentTask>(`/api/v1/audit/tasks/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  function updateFilters(next: Partial<AuditFilters>) {
    setFilters((prev) => ({ ...prev, ...next }));
    setPage(1);
  }

  function updateDraft<K extends keyof typeof draft>(key: K, value: (typeof draft)[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
    setDirty(true);
  }

  async function uploadDataFile(file: File) {
    setUploadingData(true);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await post<AgentResource>(`/api/v1/agents/${agentId}/resources/upload`, form);
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      toast(`已解析 ${res.name}：${res.rows ?? 0} 行 × ${res.columns ?? 0} 列`, 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setUploadingData(false);
    }
  }

  async function removeResource(r: AgentResource) {
    try {
      await del(`/api/v1/agents/${agentId}/resources/${r.id}`);
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      toast('数据资源已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function addDbResource() {
    if (!dbForm.name.trim()) return;
    try {
      await post(`/api/v1/agents/${agentId}/resources`, {
        resource_type: 'db', name: dbForm.name.trim(), uri: dbForm.uri.trim(), meta_json: {},
      });
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      setDbForm({ name: '', uri: '' });
      toast('只读库表连接已登记', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function uploadKnowledgeFile(file: File) {
    setUploadingKb(true);
    try {
      const form = new FormData();
      form.append('file', file);
      const res = await post<AgentKnowledge>(`/api/v1/agents/${agentId}/knowledge/upload`, form);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast(`已导入「${res.title}」，分块 ${res.chunk_count} 段`, 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setUploadingKb(false);
    }
  }

  async function addManualKnowledge() {
    if (!manualTitle.trim() || !manualContent.trim()) {
      toast('请填写知识标题与内容', 'error');
      return;
    }
    try {
      await post(`/api/v1/agents/${agentId}/knowledge`, {
        title: manualTitle.trim(), content: manualContent.trim(),
      });
      setManualTitle('');
      setManualContent('');
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast('知识已添加并可供 Agent 检索', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function saveKnowledgeEdit() {
    if (!editingKb) return;
    try {
      await patch(`/api/v1/agents/${agentId}/knowledge/${editingKb.id}`, {
        title: editTitle.trim(), content: editContent.trim(),
      });
      setEditingKb(null);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast('知识内容已更新', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function removeKnowledge(k: AgentKnowledge) {
    try {
      await del(`/api/v1/agents/${agentId}/knowledge/${k.id}`);
      await qc.invalidateQueries({ queryKey: ['agent-knowledge', agentId] });
      toast('知识条目已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function openReport(t: AgentTask) {
    setReportTask(t);
    setReportMd('');
    setShareUrl('');
    setShareExp('');
    setReportLoading(true);
    try {
      const [md, share] = await Promise.all([
        apiText(`/api/v1/audit/tasks/${t.id}/report`),
        post<ShareResult>(`/api/v1/audit/tasks/${t.id}/share`),
      ]);
      setReportMd(md);
      setShareUrl(share.url);
      setShareExp(share.expires_at);
    } catch (e) {
      toast((e as Error).message, 'error');
      setReportTask(null);
    } finally {
      setReportLoading(false);
    }
  }

  async function copyText(text: string, label = '已复制到剪贴板') {
    try {
      await navigator.clipboard.writeText(text);
      toast(label, 'success');
    } catch {
      toast('复制失败，请手动选中复制', 'error');
    }
  }

  async function revokeShare() {
    if (!reportTask) return;
    try {
      await del(`/api/v1/audit/tasks/${reportTask.id}/share`);
      setShareUrl('');
      toast('分享链接已撤销', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function downloadReport(t: AgentTask) {
    try {
      const md = await apiText(`/api/v1/audit/tasks/${t.id}/report`);
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${t.id}.md`;
      a.click();
      URL.revokeObjectURL(url);
      toast('报告已下载', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function confirmDeleteTask() {
    if (!deletingTask) return;
    const target = deletingTask;
    try {
      await del(`/api/v1/audit/tasks/${target.id}`);
      setDeletingTask(null);
      if (selectedId === target.id) setSelectedId(null);
      if (reportTask?.id === target.id) setReportTask(null);
      if (items.length === 1 && page > 1) setPage((p) => p - 1);
      else await tasks.refetch();
      toast('任务及其推理轨迹、报告已删除', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  const audit = tasks.data;
  const active = detail.data;
  const items = audit?.items || [];
  const dataRows = resources.data || [];
  const kbRows = knowledge.data || [];
  const totalPages = audit?.total_pages || 1;
  const pageNumbers = Array.from(
    { length: Math.min(5, totalPages) },
    (_, i) => Math.min(Math.max(1, page - 2), Math.max(1, totalPages - 4)) + i,
  ).filter((n) => n <= totalPages);

  return (
    <div className="agent-settings-layout">
      <aside className="settings-nav" aria-label="Agent 设置导航">
        <Link to="/agents" className="settings-back"><ArrowLeft /> 返回 Agent 列表</Link>
        <div className="settings-nav-title">Agent 设置</div>
        {SECTIONS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            className={`settings-nav-item ${section === key ? 'active' : ''}`}
            onClick={() => setSection(key)}
          >
            <Icon size={16} /> <span>{label}</span>
          </button>
        ))}
        <div className="settings-nav-note">
          <div className="settings-nav-note-title">数据与知识独立管理</div>
          <div className="settings-nav-note-body">
            上传的 Excel / CSV 自动解析表头与统计，供 Agent 工具直接读取；PDF / MD 模板与手动知识供推理检索。
          </div>
        </div>
      </aside>

      <div className="settings-main">
        <div className="settings-topbar">
          <div>
            <div className="settings-topbar-title">{agent?.name || 'Agent'} · 设置</div>
            <div className="settings-topbar-sub">{SECTIONS.find((s) => s.key === section)?.desc}</div>
          </div>
          <div className="head-actions">
            <button className="btn sm" onClick={() => {
              void tasks.refetch();
              void resources.refetch();
              void knowledge.refetch();
              if (selectedId) void detail.refetch();
            }}><RefreshCw /> 刷新</button>
            <Link to={`/agents/${agentId}`} className="btn primary"><MessageSquare /> 进入对话</Link>
          </div>
        </div>

        <div className="settings-body">
          {section === 'basic' && (
            <Card title="基础配置" sub={agent ? `${agent.type === 'general' ? '通用 Agent' : '自定义 Agent'} · ${agent.model_name || '未绑定模型'}` : ''}
              actions={agent && <Badge status={agent.status} />}>
              {agent ? (
                <>
                  <div className="form-row">
                    <div className="form-field"><label>Agent 名称</label>
                      <input className="input" value={draft.name} onChange={(e) => updateDraft('name', e.target.value)} placeholder="请输入 Agent 名称" />
                    </div>
                    <div className="form-field">
                      <label>绑定模型</label>
                      <select className="select" value={draft.model_name} onChange={(e) => updateDraft('model_name', e.target.value)}>
                        <option value="">请选择模型</option>
                        {models.map((m) => <option key={m.id} value={m.model_name}>{m.model_name} · {m.provider_name}</option>)}
                      </select>
                    </div>
                  </div>
                  <div className="form-field"><label>Agent 描述</label>
                    <textarea className="textarea" value={draft.description} onChange={(e) => updateDraft('description', e.target.value)} placeholder="描述该 Agent 的用途与适用场景" />
                  </div>
                  <div className="form-field"><label>System Prompt</label>
                    <textarea className="textarea" style={{ minHeight: 140 }} value={draft.system_prompt} onChange={(e) => updateDraft('system_prompt', e.target.value)} placeholder="定义角色、输出风格与约束条件" />
                  </div>
                  <div className="form-row">
                    <div className="form-field" style={{ maxWidth: 240 }}>
                      <label>最大执行步骤数（1~64）</label>
                      <input className="input" type="number" min={1} max={64} value={draft.max_steps}
                        onChange={(e) => updateDraft('max_steps', Number(e.target.value))} />
                    </div>
                    <div className="form-field" style={{ justifyContent: 'flex-end' }}>
                      <button className="btn primary" disabled={saving || !dirty}
                        onClick={() => void saveSettings()}><Save /> {saving ? '保存中…' : '保存配置'}</button>
                    </div>
                  </div>
                  {!dirty && (
                    <div className="inline-controls" style={{ marginTop: 4 }}>
                      {(agent.tool_refs || []).map((t) => <span className="badge brand" key={t}>{t}</span>)}
                    </div>
                  )}
                </>
              ) : <StateView loading={agents.isLoading} error={agents.error} empty emptyText="Agent 不存在" />}
            </Card>
          )}

          {section === 'data' && (
            <>
              <div className="settings-section-head">
                <h2>数据接入</h2>
                <p>上传 Excel / CSV 数据文件，后端真实解析表头、行数与数值统计并登记为 Agent 可读取资源</p>
              </div>
              <div className="settings-two-col">
                <Card title="上传数据文件" sub="支持 .xlsx / .xls / .csv / .tsv / .json / .txt，单文件最大 20MB">
                  <label className={`upload-drop ${uploadingData ? 'busy' : ''}`}>
                    <Upload size={28} />
                    <strong>{uploadingData ? '正在解析文件…' : '点击选择或拖拽 Excel / CSV 文件到此处'}</strong>
                    <span>解析后自动生成行数、列数、数值列统计与样本预览</span>
                    <input type="file" accept=".xlsx,.xls,.csv,.tsv,.json,.txt" hidden disabled={uploadingData}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void uploadDataFile(f);
                        e.target.value = '';
                      }} />
                  </label>
                  <div style={{ marginTop: 16 }}>
                    <StateView loading={resources.isLoading} error={resources.error} empty={!dataRows.length} emptyText="暂无已上传的数据文件">
                      <div className="table-wrap"><table>
                        <thead><tr><th>文件名</th><th>类型</th><th>行数 / 列数</th><th>解析摘要</th><th>操作</th></tr></thead>
                        <tbody>{dataRows.map((r) => (
                          <tr key={r.id}>
                            <td><FileSpreadsheet size={14} style={{ verticalAlign: -2, marginRight: 6 }} />{r.name}</td>
                            <td><Badge text={(r.format || r.resource_type).toUpperCase()} /></td>
                            <td>{r.rows ?? 0} 行 × {r.columns ?? 0} 列</td>
                            <td style={{ maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                              title={`字段：${(r.fields || []).join(', ')}`}>
                              {(r.fields || []).slice(0, 4).join('、') || r.uri}
                            </td>
                            <td><button className="btn sm danger" onClick={() => void removeResource(r)}><Trash2 /> 删除</button></td>
                          </tr>
                        ))}</tbody>
                      </table></div>
                    </StateView>
                  </div>
                </Card>
                <Card title="只读库表连接" sub="登记元数据连接（不执行任意 SQL）">
                  <div className="form-field"><label>连接名称</label>
                    <input className="input" value={dbForm.name} onChange={(e) => setDbForm({ ...dbForm, name: e.target.value })} placeholder="ERP 只读库" />
                  </div>
                  <div className="form-field"><label>连接 URI</label>
                    <input className="input" value={dbForm.uri} onChange={(e) => setDbForm({ ...dbForm, uri: e.target.value })} placeholder="postgresql://readonly@.../sales_orders" />
                  </div>
                  <button className="btn primary" disabled={!dbForm.name.trim()}
                    onClick={() => void addDbResource()}><Plus /> 登记连接</button>
                </Card>
              </div>
            </>
          )}

          {section === 'knowledge' && (
            <>
              <div className="settings-section-head">
                <h2>知识库</h2>
                <p>导入 PDF / MD 报告模板，或手动输入业务知识；Agent 推理时通过 search_agent_knowledge 工具检索</p>
              </div>
              <div className="settings-two-col">
                <Card title="导入报告模板" sub="支持 .pdf / .md / .txt，自动提取文本并分块索引">
                  <label className={`upload-drop ${uploadingKb ? 'busy' : ''}`}>
                    <FileText size={28} />
                    <strong>{uploadingKb ? '正在解析文档…' : '+ 导入 PDF / MD 报告模板'}</strong>
                    <span>PDF 文本提取与 Markdown 模板解析</span>
                    <input type="file" accept=".pdf,.md,.markdown,.txt" hidden disabled={uploadingKb}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) void uploadKnowledgeFile(f);
                        e.target.value = '';
                      }} />
                  </label>
                  <div className="form-field" style={{ marginTop: 16 }}><label>手动输入知识标题</label>
                    <input className="input" value={manualTitle} onChange={(e) => setManualTitle(e.target.value)} placeholder="如：Q2 报告口径说明" />
                  </div>
                  <div className="form-field"><label>知识内容</label>
                    <textarea className="textarea" style={{ minHeight: 100 }} value={manualContent}
                      onChange={(e) => setManualContent(e.target.value)} placeholder="输入业务口径、报告写作规范、常见问题…" />
                  </div>
                  <button className="btn primary" onClick={() => void addManualKnowledge()}><Plus /> 添加知识</button>
                </Card>
                <Card title="知识条目" sub={`共 ${kbRows.length} 条 · 已建立检索索引`}>
                  <StateView loading={knowledge.isLoading} error={knowledge.error} empty={!kbRows.length} emptyText="暂无知识条目，请先导入模板或手动添加">
                    <div className="knowledge-list">
                      {kbRows.map((k) => (
                        <div className="knowledge-item" key={k.id}>
                          <div className="knowledge-item-head">
                            <strong>{k.title}</strong>
                            <span className="badge brand">{k.source_type === 'pdf' ? 'PDF 导入' : k.source_type === 'md' ? 'MD 导入' : '手动输入'}</span>
                            <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>{k.chunk_count} 段 · {formatNumber(k.chars)} 字</span>
                          </div>
                          <div className="knowledge-item-content">{k.content.slice(0, 220)}{k.content.length > 220 ? '…' : ''}</div>
                          <div className="knowledge-item-actions">
                            <button className="btn sm ghost" onClick={() => {
                              setEditingKb(k); setEditTitle(k.title); setEditContent(k.content);
                            }}><Pencil /> 编辑</button>
                            <button className="btn sm danger" onClick={() => void removeKnowledge(k)}><Trash2 /> 删除</button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </StateView>
                </Card>
              </div>
            </>
          )}

          {section === 'audit' && (
            <Card title="审计" sub="按日期倒序展示历史任务，支持关键词、日期、会话 ID 与状态筛选，可查看推理过程与分享报告">
              <div className="audit-filters">
                <div className="form-field" style={{ flex: '2 1 220px' }}><label>关键词</label>
                  <div className="audit-search">
                    <Search size={14} />
                    <input className="input" value={filters.keyword} placeholder="搜索任务 ID、输入内容或会话 ID"
                      onChange={(e) => updateFilters({ keyword: e.target.value })} />
                  </div>
                </div>
                <div className="form-field"><label>开始日期</label>
                  <input className="input" type="date" value={filters.created_from}
                    onChange={(e) => updateFilters({ created_from: e.target.value })} />
                </div>
                <div className="form-field"><label>结束日期</label>
                  <input className="input" type="date" value={filters.created_to}
                    onChange={(e) => updateFilters({ created_to: e.target.value })} />
                </div>
                <div className="form-field"><label>会话 ID / Session ID</label>
                  <input className="input" value={filters.session_id} placeholder="输入完整或部分会话 ID"
                    onChange={(e) => updateFilters({ session_id: e.target.value })} />
                </div>
                <div className="form-field" style={{ flex: '0 1 140px' }}><label>状态</label>
                  <select className="select" value={filters.status} onChange={(e) => updateFilters({ status: e.target.value })}>
                    <option value="">全部状态</option>
                    <option value="queued">排队中</option>
                    <option value="running">运行中</option>
                    <option value="succeeded">成功</option>
                    <option value="failed">失败</option>
                  </select>
                </div>
                <button className="btn sm ghost" onClick={() => { setFilters(EMPTY_FILTERS); setPage(1); }}>重置筛选</button>
              </div>

              <StateView loading={tasks.isLoading} error={tasks.error} empty={!items.length} emptyText="没有符合条件的任务">
                <div className="table-wrap"><table>
                  <thead><tr><th>任务 ID</th><th>会话 ID</th><th>状态</th><th>输入摘要</th><th>Token</th><th>耗时</th><th>创建时间</th><th>操作</th></tr></thead>
                  <tbody>{items.map((t) => (
                    <tr key={t.id}>
                      <td className="mono">{t.id.slice(0, 8)}</td>
                      <td className="mono" title={t.session_id || ''}>{t.session_id ? t.session_id.slice(0, 12) : '—'}</td>
                      <td><Badge status={t.status} /></td>
                      <td style={{ maxWidth: 220, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={t.input_text}>{t.input_text}</td>
                      <td>{formatNumber(t.tokens)}</td>
                      <td>{t.latency_ms} ms</td>
                      <td>{formatTime(t.created_at)}</td>
                      <td>
                        <div className="audit-actions">
                          <button className="btn sm" onClick={() => setSelectedId(t.id)}>
                            <Sparkles /> 推理过程
                          </button>
                          <button className="btn sm" disabled={!t.has_report}
                            title={t.has_report ? '在线查看报告并分享' : '该任务暂无报告文件'}
                            onClick={() => void openReport(t)}>
                            <FileText /> 查看报告
                          </button>
                          <button className="btn sm danger" title="删除任务、推理轨迹与报告"
                            onClick={() => setDeletingTask(t)}>
                            <Trash2 /> 删除
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}</tbody>
                </table></div>
              </StateView>

              <div className="audit-pagination">
                <div className="audit-pagination-info">
                  共 <strong>{formatNumber(audit?.total || 0)}</strong> 条 · 按创建日期倒序 · 第 {page} / {totalPages} 页
                </div>
                <div className="audit-pagination-controls">
                  <label className="audit-page-size">每页
                    <select className="select" value={pageSize} onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); }}>
                      <option value={10}>10 条</option>
                      <option value={20}>20 条</option>
                      <option value={50}>50 条</option>
                    </select>
                  </label>
                  <button className="btn sm ghost" disabled={page <= 1} onClick={() => setPage(1)} title="首页">«</button>
                  <button className="btn sm ghost" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))} title="上一页"><ChevronLeft /></button>
                  {pageNumbers.map((n) => (
                    <button key={n} className={`btn sm ${n === page ? 'primary' : 'ghost'}`} onClick={() => setPage(n)}>{n}</button>
                  ))}
                  <button className="btn sm ghost" disabled={page >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))} title="下一页"><ChevronRight /></button>
                  <button className="btn sm ghost" disabled={page >= totalPages} onClick={() => setPage(totalPages)} title="末页">»</button>
                </div>
              </div>
            </Card>
          )}
        </div>
      </div>

      {active && (
        <div className="audit-modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) setSelectedId(null); }}>
          <div className="audit-modal" role="dialog" aria-modal="true" aria-label="任务推理过程">
            <div className="audit-modal-head">
              <div>
                <h3 className="card-title">推理过程 · 任务 {active.id.slice(0, 8)}</h3>
                <p className="card-sub">{active.input_text}</p>
              </div>
              <button className="btn sm ghost" onClick={() => setSelectedId(null)} aria-label="关闭"><X /></button>
            </div>
            <div className="audit-modal-meta">
              <Badge status={active.status} />
              <span>{formatNumber(active.tokens)} tok · {active.latency_ms} ms</span>
              <span>{formatTime(active.created_at)}</span>
              {active.session_id && <span className="mono">session: {active.session_id}</span>}
              {active.has_report && <span className="badge brand">{active.report_storage === 'minio' ? 'MinIO 报告' : '本地报告'}</span>}
              {active.error_message && <span className="badge danger">{active.error_message}</span>}
            </div>
            <div className="audit-modal-body">
              <StateView loading={detail.isLoading} error={detail.error} empty={!active.steps?.length} emptyText="该任务暂无推理步骤记录">
                <StageTrace steps={active.steps || []} allOpenInitial />
              </StateView>
              {active.output_text && (
                <div className="report-md" style={{ marginTop: 14 }}><ReactMarkdown remarkPlugins={[remarkGfm]}>{active.output_text}</ReactMarkdown></div>
              )}
            </div>
            <div className="audit-modal-foot">
              <button className="btn sm" disabled={!active.has_report} onClick={() => void downloadReport(active)}>
                <Download /> 下载报告
              </button>
              <button className="btn sm primary" onClick={() => setSelectedId(null)}>关闭</button>
            </div>
          </div>
        </div>
      )}

      {reportTask && (
        <div className="audit-modal-backdrop" onClick={(e) => { if (e.target === e.currentTarget) setReportTask(null); }}>
          <div className="audit-modal" role="dialog" aria-modal="true" aria-label="查看报告">
            <div className="audit-modal-head">
              <div>
                <h3 className="card-title">查看报告 · {reportTask.id.slice(0, 8)}</h3>
                <p className="card-sub">{reportTask.input_text}</p>
              </div>
              <div className="audit-actions">
                <button className="btn sm" disabled={!shareUrl}
                  onClick={() => void copyText(`${window.location.origin}${shareUrl}`, '公开链接已复制')}>
                  <Link2 /> 复制链接
                </button>
                <button className="btn sm primary" disabled={!shareUrl}
                  onClick={() => void copyText(`${window.location.origin}${shareUrl}`, '分享链接已复制，可发给同事查看')}>
                  <Share2 /> 分享报告
                </button>
                <button className="btn sm" disabled={!reportMd} onClick={() => void downloadReport(reportTask)}>
                  <Download /> 下载 .md
                </button>
                <button className="btn sm ghost" onClick={() => setReportTask(null)} aria-label="关闭"><X /></button>
              </div>
            </div>
            <div className="audit-modal-meta">
              <Badge status={reportTask.status} />
              <span>{formatNumber(reportTask.tokens)} tok · {reportTask.latency_ms} ms</span>
              <span>{formatTime(reportTask.created_at)}</span>
              {reportTask.has_report && <span className="badge brand">{reportTask.report_storage === 'minio' ? 'MinIO 对象存储' : '本地存储'}</span>}
            </div>
            {shareUrl && (
              <div className="report-share-bar">
                <Share2 size={14} />
                <span className="mono" style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  公开只读链接：{`${window.location.origin}${shareUrl}`} · 有效期至 {formatTime(shareExp)}
                </span>
                <button className="btn sm ghost" onClick={() => void revokeShare()}>撤销分享</button>
              </div>
            )}
            <div className="audit-modal-body">
              <StateView loading={reportLoading} empty={!reportMd} emptyText="报告内容为空">
                <div className="report-md"><ReactMarkdown remarkPlugins={[remarkGfm]}>{reportMd}</ReactMarkdown></div>
              </StateView>
            </div>
            <div className="audit-modal-foot">
              <button className="btn sm primary" onClick={() => setReportTask(null)}>关闭</button>
            </div>
          </div>
        </div>
      )}

      {editingKb && (
        <Modal title={`编辑知识 · ${editingKb.title}`} onClose={() => setEditingKb(null)}
          footer={<>
            <button className="btn" onClick={() => setEditingKb(null)}>取消</button>
            <button className="btn primary" onClick={() => void saveKnowledgeEdit()}><Check /> 保存</button>
          </>}>
          <div className="form-field"><label>标题</label>
            <input className="input" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
          </div>
          <div className="form-field"><label>知识内容</label>
            <textarea className="textarea" style={{ minHeight: 220 }} value={editContent} onChange={(e) => setEditContent(e.target.value)} />
          </div>
        </Modal>
      )}

      {deletingTask && (
        <Modal title="删除审计任务" onClose={() => setDeletingTask(null)}
          footer={<>
            <button className="btn" onClick={() => setDeletingTask(null)}>取消</button>
            <button className="btn danger" onClick={() => void confirmDeleteTask()}>确认删除</button>
          </>}>
          <div style={{ fontSize: 13, lineHeight: 1.7 }}>
            确认删除任务 <strong className="mono">{deletingTask.id.slice(0, 8)}</strong>（{formatTime(deletingTask.created_at)}）？
            <p style={{ color: 'var(--text-secondary)', marginTop: 10 }}>
              将一并删除该任务的推理轨迹、审计记录与 MinIO / 本地报告副本，操作不可恢复。
            </p>
          </div>
        </Modal>
      )}
    </div>
  );
}
