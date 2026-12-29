import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Database, FileUp, Play, Plus, Save } from 'lucide-react';
import { get, post } from '../api/client';
import { useTaskPolling } from '../api/useTask';
import type { Agent, AgentResource } from '../api/types';
import { Badge, Card, Modal, StateView, useToast } from '../components/ui';

export function CustomAgentPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const custom = (agents.data || []).filter((a) => a.type === 'custom');
  const [selected, setSelected] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [createForm, setCreateForm] = useState({ name: '', description: '', model_name: 'mock-analyst', system_prompt: '' });
  const [fileForm, setFileForm] = useState({ name: '', uri: '' });
  const [dbForm, setDbForm] = useState({ name: '', uri: '' });
  const [trialInput, setTrialInput] = useState('基于已授权数据，分析销售与毛利表现并给出改进建议。');
  const [taskId, setTaskId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const active = custom.find((a) => a.id === selected) || custom[0];
  const resources = useQuery({
    queryKey: ['agent-resources', active?.id],
    queryFn: () => get<AgentResource[]>(`/api/v1/agents/${active?.id}/resources`),
    enabled: Boolean(active?.id),
  });
  const { task } = useTaskPolling(taskId);

  async function createAgent() {
    try {
      await post('/api/v1/agents', {
        type: 'custom',
        name: createForm.name,
        description: createForm.description,
        model_name: createForm.model_name,
        system_prompt: createForm.system_prompt,
        tool_refs: [],
        config_json: { max_steps: 8, timeout: 600 },
      });
      setCreateOpen(false);
      setCreateForm({ name: '', description: '', model_name: 'mock-analyst', system_prompt: '' });
      qc.invalidateQueries({ queryKey: ['agents'] });
      toast('自定义 Agent 已创建', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  async function addResource(body: { resource_type: 'file' | 'db'; name: string; uri: string }) {
    if (!active) return;
    try {
      await post(`/api/v1/agents/${active.id}/resources`, { ...body, meta_json: {} });
      qc.invalidateQueries({ queryKey: ['agent-resources', active.id] });
      toast('数据资源已登记', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function onFilePick(file: File) {
    setFileForm({ name: file.name, uri: `storage://uploads/${file.name}` });
  }

  async function trialRun() {
    if (!active) return;
    setSubmitting(true);
    try {
      const res = await post<{ id: string }>('/api/v1/agents/tasks', { agent_id: active.id, input_text: trialInput });
      setTaskId(res.id);
      qc.invalidateQueries({ queryKey: ['stats'] });
      toast('试运行任务已提交', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">自定义 Agent 配置</h1>
          <p className="page-desc">配置模型、提示词、工具授权与数据文件/只读库表，分析数据并生成报告</p>
        </div>
        <div className="head-actions">
          <button className="btn primary" onClick={() => setCreateOpen(true)}><Plus /> 创建 Agent</button>
        </div>
      </div>

      <div className="grid grid-side">
        <div>
          <Card title="基础配置" sub={active ? `${active.name} · ${active.model_name}` : '尚未创建自定义 Agent'} actions={active && <Badge status={active.status} />}>
            {active ? (
              <>
                <div className="form-row">
                  <div className="form-field"><label>Agent 名称</label><input className="input" value={active.name} readOnly /></div>
                  <div className="form-field"><label>绑定模型</label><input className="input" value={active.model_name} readOnly /></div>
                </div>
                <div className="form-field"><label>Agent 描述</label><textarea className="textarea" value={active.description} readOnly /></div>
                <div className="form-field"><label>System Prompt</label><textarea className="textarea" style={{ minHeight: 110 }} value={active.system_prompt} readOnly /></div>
                <div className="inline-controls" style={{ marginBottom: 14 }}>
                  <span className="badge">temperature 0.3</span>
                  <span className="badge">max_steps {String(active.config_json?.max_steps ?? 8)}</span>
                  <span className="badge">timeout 600s</span>
                </div>
                <div className="form-field">
                  <label>工具与能力授权</label>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {(active.tool_refs || []).length ? active.tool_refs.map((t) => <span className="badge brand" key={t}>{t}</span>) : <span style={{ color: 'var(--text-secondary)', fontSize: 12 }}>未绑定工具，可在 MCP 与 Skill 中心登记后授权</span>}
                  </div>
                </div>
              </>
            ) : (
              <StateView empty emptyText="点击「创建 Agent」开始配置" />
            )}
          </Card>

          <div style={{ marginTop: 16 }}>
            <Card title="数据文件与库表接入" sub="登记数据文件元数据或只读库表连接（不执行任意 SQL）">
              <div className="form-row" style={{ marginBottom: 16 }}>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}><FileUp size={14} /> 上传数据文件</div>
                  <input type="file" accept=".csv,.xlsx,.json,.txt,.md,.pdf" onChange={(e) => e.target.files?.[0] && onFilePick(e.target.files[0])} style={{ fontSize: 12, marginBottom: 8 }} />
                  <div className="form-field"><label>文件标识</label><input className="input" value={fileForm.name} onChange={(e) => setFileForm({ ...fileForm, name: e.target.value })} placeholder="Q3_Sales.csv" /></div>
                  <button className="btn sm" disabled={!active || !fileForm.name} onClick={() => addResource({ resource_type: 'file', ...fileForm })}>登记文件</button>
                </div>
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}><Database size={14} /> 数据库表连接（只读）</div>
                  <div className="form-field"><label>连接名称</label><input className="input" value={dbForm.name} onChange={(e) => setDbForm({ ...dbForm, name: e.target.value })} placeholder="ERP 只读库" /></div>
                  <div className="form-field"><label>表白名单 / URI</label><input className="input" value={dbForm.uri} onChange={(e) => setDbForm({ ...dbForm, uri: e.target.value })} placeholder="postgresql://readonly@.../sales_orders" /></div>
                  <button className="btn sm" disabled={!active || !dbForm.name} onClick={() => addResource({ resource_type: 'db', ...dbForm })}>登记连接</button>
                </div>
              </div>
              <StateView loading={resources.isLoading} error={resources.error} empty={!resources.data?.length} emptyText="暂无已登记的数据资源">
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>类型</th><th>名称</th><th>URI / 路径</th></tr></thead>
                    <tbody>
                      {(resources.data || []).map((r) => (
                        <tr key={r.id}>
                          <td><Badge text={r.resource_type === 'file' ? '文件' : '只读库表'} /></td>
                          <td>{r.name}</td>
                          <td className="mono">{r.uri || '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </StateView>
            </Card>
          </div>
        </div>

        <div>
          <Card title="试运行与调试" sub="提交任务后复用统一任务审计">
            <div className="form-field"><label>当前 Agent</label><select className="select" value={active?.id || ''} onChange={(e) => setSelected(e.target.value)}>
              {custom.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select></div>
            <div className="form-field"><label>分析输入</label><textarea className="textarea" style={{ minHeight: 100 }} value={trialInput} onChange={(e) => setTrialInput(e.target.value)} /></div>
            <button className="btn primary" disabled={!active || submitting} onClick={trialRun}><Play /> {submitting ? '提交中…' : '保存并试运行'}</button>
            {task && (
              <div className="alert" style={{ marginTop: 16 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                  <strong>任务 {task.id.slice(0, 8)}</strong><Badge status={task.status} />
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{task.tokens} tok · {task.latency_ms} ms</div>
                <Link to="/audit" style={{ fontSize: 12, display: 'inline-block', marginTop: 8 }}>前往任务审计查看完整回放 →</Link>
              </div>
            )}
          </Card>
        </div>
      </div>

      {createOpen && (
        <Modal title="创建自定义 Agent" onClose={() => setCreateOpen(false)} footer={<><button className="btn" onClick={() => setCreateOpen(false)}>取消</button><button className="btn primary" onClick={createAgent}><Save /> 保存</button></>}>
          <div className="form-field"><label>Agent 名称</label><input className="input" value={createForm.name} onChange={(e) => setCreateForm({ ...createForm, name: e.target.value })} /></div>
          <div className="form-field"><label>绑定模型</label><input className="input" value={createForm.model_name} onChange={(e) => setCreateForm({ ...createForm, model_name: e.target.value })} /></div>
          <div className="form-field"><label>Agent 描述</label><textarea className="textarea" value={createForm.description} onChange={(e) => setCreateForm({ ...createForm, description: e.target.value })} /></div>
          <div className="form-field"><label>System Prompt</label><textarea className="textarea" value={createForm.system_prompt} onChange={(e) => setCreateForm({ ...createForm, system_prompt: e.target.value })} /></div>
        </Modal>
      )}
    </>
  );
}
