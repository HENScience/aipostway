import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Bot, Cpu, Plus, Save, Settings2, Sparkles, Wrench } from 'lucide-react';
import { get, post } from '../api/client';
import type { Agent, AgentTask, Provider } from '../api/types';
import { Badge, Modal, StateView, formatNumber, useToast } from '../components/ui';

export function AgentsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [filter, setFilter] = useState<'all' | 'general' | 'custom'>('all');
  const [createOpen, setCreateOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    type: 'custom' as 'general' | 'custom',
    name: '',
    description: '',
    model_name: '',
    system_prompt: '',
  });

  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const models = (providers.data || []).flatMap((p) => p.models.filter((m) => m.enabled).map((m) => ({ ...m, provider_name: p.name })));
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const tasks = useQuery({ queryKey: ['audit-tasks-all'], queryFn: () => get<AgentTask[]>('/api/v1/audit/tasks?limit=200') });
  const list = (agents.data || []).filter((a) => filter === 'all' || a.type === filter);
  const taskCount = (id: string) => (tasks.data || []).filter((t) => t.agent_id === id).length;

  async function createAgent() {
    if (!form.name.trim()) {
      toast('请填写 Agent 名称', 'error');
      return;
    }
    if (!form.model_name) {
      toast('请选择绑定模型，请先在「模型配置」中添加模型', 'error');
      return;
    }
    setSaving(true);
    try {
      await post('/api/v1/agents', {
        ...form,
        name: form.name.trim(),
        tool_refs: [],
        config_json: { max_steps: 8, timeout: 600 },
      });
      await qc.invalidateQueries({ queryKey: ['agents'] });
      setCreateOpen(false);
      setForm({ type: 'custom', name: '', description: '', model_name: '', system_prompt: '' });
      toast('Agent 已创建', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Agents</h1>
          <p className="page-desc">选择智能体开始对话，推理与工具调用过程实时流式展示；点击设置可查看该 Agent 的任务审计</p>
        </div>
        <div className="head-actions">
          <button className="btn primary" onClick={() => setCreateOpen(true)}><Plus /> 创建 Agent</button>
        </div>
      </div>

      <div className="tabs">
        {([['all', '全部 Agent'], ['general', '通用 Agent'], ['custom', '自定义 Agent']] as const).map(([key, label]) => (
          <button key={key} className={`tab ${filter === key ? 'active' : ''}`} onClick={() => setFilter(key)}>{label}</button>
        ))}
      </div>

      <StateView loading={agents.isLoading} error={agents.error} empty={!list.length} emptyText="该分类下暂无 Agent">
        <div className="agent-card-grid">
          {list.map((a) => (
            <div className="agent-card" key={a.id} onClick={() => navigate(`/agents/${a.id}`)} role="button" tabIndex={0}
              onKeyDown={(e) => e.key === 'Enter' && navigate(`/agents/${a.id}`)}>
              <div className="agent-card-top">
                <div className="agent-icon">{a.type === 'general' ? <Sparkles size={20} /> : <Bot size={20} />}</div>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="agent-card-name">{a.name}</div>
                  <div className="agent-card-type">{a.type === 'general' ? '通用 Agent' : '自定义 Agent'}</div>
                </div>
                <Badge status={a.status} />
              </div>
              <div className="agent-card-desc">{a.description || '暂无描述'}</div>
              <div className="agent-card-meta">
                <span><Cpu size={13} /> {a.model_name}</span>
                <span><Wrench size={13} /> {a.tool_refs?.length || 0} 工具</span>
                <span>历史任务 {formatNumber(taskCount(a.id))}</span>
              </div>
              <div className="agent-card-foot">
                <button className="btn sm primary" onClick={(e) => { e.stopPropagation(); navigate(`/agents/${a.id}`); }}>进入对话</button>
                <Link className="btn sm" to={`/agents/${a.id}/settings`} onClick={(e) => e.stopPropagation()}><Settings2 /> 设置与审计</Link>
              </div>
            </div>
          ))}
        </div>
      </StateView>

      {createOpen && (
        <Modal title="创建 Agent" onClose={() => setCreateOpen(false)}
          footer={<><button className="btn" onClick={() => setCreateOpen(false)}>取消</button><button className="btn primary" disabled={saving} onClick={createAgent}><Save /> 保存</button></>}>
          <div className="form-field">
            <label>Agent 类型</label>
            <select className="select" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as 'general' | 'custom' })}>
              <option value="custom">自定义 Agent（可绑定数据文件/只读库表）</option>
              <option value="general">通用 Agent（自主规划与多轮推理）</option>
            </select>
          </div>
          <div className="form-field"><label>名称</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如：销售经营分析助手" /></div>
          <div className="form-field"><label>绑定模型</label>
            <select className="select" value={form.model_name} onChange={(e) => setForm({ ...form, model_name: e.target.value })}>
              <option value="">请选择模型（先在模型配置中添加）</option>
              {models.map((m) => <option key={m.id} value={m.model_name}>{m.model_name} · {m.provider_name}</option>)}
            </select>
          </div>
          <div className="form-field"><label>描述</label><textarea className="textarea" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
          <div className="form-field"><label>System Prompt</label><textarea className="textarea" style={{ minHeight: 110 }} value={form.system_prompt} onChange={(e) => setForm({ ...form, system_prompt: e.target.value })} /></div>
        </Modal>
      )}
    </>
  );
}
