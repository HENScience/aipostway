import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Database, Download, FileUp, MessageSquare, RefreshCw, Save } from 'lucide-react';
import { apiText, get, patch, post } from '../api/client';
import type { Agent, AgentResource, AgentTask, Provider } from '../api/types';
import { Badge, Card, StateView, formatNumber, formatTime, useToast } from '../components/ui';
import { StageTrace } from '../components/StageTrace';

type AuditFilters = {
  status: string;
  session_id: string;
  created_from: string;
  created_to: string;
};

const EMPTY_FILTERS: AuditFilters = { status: '', session_id: '', created_from: '', created_to: '' };

export function AgentSettingsPage() {
  const { agentId = '' } = useParams();
  const qc = useQueryClient();
  const toast = useToast();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reportMd, setReportMd] = useState<string | null>(null);
  const [fileForm, setFileForm] = useState({ name: '', uri: '' });
  const [dbForm, setDbForm] = useState({ name: '', uri: '' });
  const [filters, setFilters] = useState<AuditFilters>(EMPTY_FILTERS);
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
    setReportMd(null);
    setFilters(EMPTY_FILTERS);
  }, [agentId]);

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
  const auditParams = new URLSearchParams({ agent_id: agentId, limit: '50' });
  if (filters.status) auditParams.set('status', filters.status);
  if (filters.session_id.trim()) auditParams.set('session_id', filters.session_id.trim());
  if (filters.created_from) auditParams.set('created_from', filters.created_from);
  if (filters.created_to) auditParams.set('created_to', filters.created_to);
  const tasks = useQuery({
    queryKey: ['agent-audit', agentId, filters],
    queryFn: () => get<AgentTask[]>(`/api/v1/audit/tasks?${auditParams.toString()}`),
    enabled: Boolean(agentId),
  });
  const detail = useQuery({
    queryKey: ['audit-task', selectedId],
    queryFn: () => get<AgentTask>(`/api/v1/audit/tasks/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  function updateDraft<K extends keyof typeof draft>(key: K, value: (typeof draft)[K]) {
    setDraft((prev) => ({ ...prev, [key]: value }));
    setDirty(true);
  }

  async function addResource(body: { resource_type: 'file' | 'db'; name: string; uri: string }) {
    try {
      await post(`/api/v1/agents/${agentId}/resources`, { ...body, meta_json: {} });
      await qc.invalidateQueries({ queryKey: ['agent-resources', agentId] });
      toast('数据资源已登记', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function previewReport(task: AgentTask) {
    try {
      setReportMd(await apiText(`/api/v1/audit/tasks/${task.id}/report`));
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function downloadReport(task: AgentTask) {
    const blob = new Blob([reportMd || task.output_text || ''], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${task.id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const active = detail.data;

  return (
    <>
      <div className="page-head">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <Link to={`/agents/${agentId}`} className="btn sm ghost"><ArrowLeft /> 返回对话</Link>
          <div>
            <h1 className="page-title">{agent?.name || 'Agent'} · 设置</h1>
            <p className="page-desc">配置 Agent 基础信息、绑定模型与最大执行步骤数，并查看该 Agent 的历史任务审计与结果文档</p>
          </div>
        </div>
        <div className="head-actions">
          <Link to={`/agents/${agentId}`} className="btn primary"><MessageSquare /> 进入对话</Link>
        </div>
      </div>

      <div className="grid grid-side">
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
                <textarea className="textarea" style={{ minHeight: 110 }} value={draft.system_prompt} onChange={(e) => updateDraft('system_prompt', e.target.value)} placeholder="定义角色、输出风格与约束条件" />
              </div>
              <div className="form-row">
                <div className="form-field" style={{ maxWidth: 220 }}>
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

        <Card title="数据文件与库表接入" sub="登记数据文件元数据或只读库表连接（不执行任意 SQL）">
          <div className="form-field"><label>上传数据文件</label>
            <input type="file" accept=".csv,.xlsx,.json,.txt,.md,.pdf" style={{ fontSize: 12, marginBottom: 8 }}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) setFileForm({ name: f.name, uri: `storage://uploads/${f.name}` });
              }} />
            <input className="input" value={fileForm.name} onChange={(e) => setFileForm({ ...fileForm, name: e.target.value })} placeholder="Q3_Sales.csv" />
          </div>
          <button className="btn sm" style={{ marginBottom: 16 }} disabled={!fileForm.name}
            onClick={() => { void addResource({ resource_type: 'file', ...fileForm }); setFileForm({ name: '', uri: '' }); }}>
            <FileUp /> 登记文件
          </button>
          <div className="form-field"><label>只读库表连接</label>
            <input className="input" value={dbForm.name} onChange={(e) => setDbForm({ ...dbForm, name: e.target.value })} placeholder="ERP 只读库" style={{ marginBottom: 6 }} />
            <input className="input" value={dbForm.uri} onChange={(e) => setDbForm({ ...dbForm, uri: e.target.value })} placeholder="postgresql://readonly@.../sales_orders" />
          </div>
          <button className="btn sm" disabled={!dbForm.name}
            onClick={() => { void addResource({ resource_type: 'db', ...dbForm }); setDbForm({ name: '', uri: '' }); }}>
            <Database /> 登记连接
          </button>
          <div style={{ marginTop: 16 }}>
            <StateView loading={resources.isLoading} error={resources.error} empty={!resources.data?.length} emptyText="暂无已登记的数据资源">
              <div className="table-wrap"><table>
                <thead><tr><th>类型</th><th>名称</th><th>URI / 路径</th></tr></thead>
                <tbody>{(resources.data || []).map((r) => (
                  <tr key={r.id}>
                    <td><Badge text={r.resource_type === 'file' ? '文件' : '只读库表'} /></td>
                    <td>{r.name}</td>
                    <td className="mono">{r.uri || '—'}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            </StateView>
          </div>
        </Card>
      </div>

      <div style={{ marginTop: 16 }}>
        <Card title="审计" sub="仅查询当前 Agent 的历史任务，支持按时间、会话 ID 与状态筛选，可回放执行阶段明细与结果文档"
          actions={
            <button className="btn sm" onClick={() => { void tasks.refetch(); if (selectedId) void detail.refetch(); }}><RefreshCw /> 刷新</button>
          }>
          <div className="audit-filters">
            <div className="form-field"><label>开始日期</label>
              <input className="input" type="date" value={filters.created_from}
                onChange={(e) => setFilters({ ...filters, created_from: e.target.value })} />
            </div>
            <div className="form-field"><label>结束日期</label>
              <input className="input" type="date" value={filters.created_to}
                onChange={(e) => setFilters({ ...filters, created_to: e.target.value })} />
            </div>
            <div className="form-field"><label>会话 ID / Session ID</label>
              <input className="input" value={filters.session_id} placeholder="输入完整或部分会话 ID"
                onChange={(e) => setFilters({ ...filters, session_id: e.target.value })} />
            </div>
            <div className="form-field"><label>状态</label>
              <select className="select" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
                <option value="">全部状态</option>
                <option value="queued">排队中</option>
                <option value="running">运行中</option>
                <option value="succeeded">成功</option>
                <option value="failed">失败</option>
              </select>
            </div>
            <button className="btn sm ghost" onClick={() => setFilters(EMPTY_FILTERS)}>重置筛选</button>
          </div>
          <StateView loading={tasks.isLoading} error={tasks.error} empty={!tasks.data?.length} emptyText="没有符合条件的任务">
            <div className="table-wrap"><table>
              <thead><tr><th>任务 ID</th><th>会话 ID</th><th>状态</th><th>输入摘要</th><th>Token</th><th>耗时</th><th>创建时间</th><th>操作</th></tr></thead>
              <tbody>{(tasks.data || []).map((t) => (
                <tr key={t.id}>
                  <td className="mono">{t.id.slice(0, 8)}</td>
                  <td className="mono" title={t.session_id || ''}>{t.session_id ? t.session_id.slice(0, 12) : '—'}</td>
                  <td><Badge status={t.status} /></td>
                  <td style={{ maxWidth: 240, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.input_text}</td>
                  <td>{formatNumber(t.tokens)}</td>
                  <td>{t.latency_ms} ms</td>
                  <td>{formatTime(t.created_at)}</td>
                  <td><button className={`btn sm ${selectedId === t.id ? 'primary' : ''}`}
                    onClick={() => { setSelectedId(t.id); setReportMd(null); }}>明细回放</button></td>
                </tr>
              ))}</tbody>
            </table></div>
          </StateView>

          {active && (
            <div style={{ marginTop: 18, paddingTop: 18, borderTop: '1px solid var(--border)' }}>
              <div className="card-head">
                <div>
                  <h3 className="card-title">执行明细 · {active.id.slice(0, 8)}</h3>
                  <p className="card-sub">{active.input_text}</p>
                </div>
                {active.status === 'succeeded' && (
                  <div className="inline-controls">
                    <button className="btn sm" onClick={() => void previewReport(active)}>在线预览</button>
                    <button className="btn sm primary" onClick={() => downloadReport(active)}><Download /> 下载报告</button>
                  </div>
                )}
              </div>
              <div style={{ marginBottom: 12, display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <Badge status={active.status} />
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{formatNumber(active.tokens)} tok · {active.latency_ms} ms</span>
                {active.session_id && <span className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)' }}>session: {active.session_id}</span>}
                {active.error_message && <span className="badge danger">{active.error_message}</span>}
              </div>
              <StateView loading={detail.isLoading} error={detail.error} empty={!active.steps?.length} emptyText="暂无阶段轨迹">
                <StageTrace steps={active.steps || []} allOpenInitial />
              </StateView>
              {reportMd && <div className="report-md" style={{ marginTop: 14 }}>{reportMd}</div>}
            </div>
          )}
        </Card>
      </div>
    </>
  );
}
