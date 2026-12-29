import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, RefreshCw } from 'lucide-react';
import { get, post } from '../api/client';
import type { McpServer, Skill } from '../api/types';
import { Badge, Card, Modal, StateView, useToast } from '../components/ui';

export function CapabilitiesPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const mcps = useQuery({ queryKey: ['mcp-servers'], queryFn: () => get<McpServer[]>('/api/v1/capabilities/mcp-servers') });
  const skills = useQuery({ queryKey: ['skills'], queryFn: () => get<Skill[]>('/api/v1/capabilities/skills') });
  const [modal, setModal] = useState<'mcp' | 'skill' | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [tools, setTools] = useState<Array<Record<string, unknown>>>([]);
  const [toolsOf, setToolsOf] = useState<string | null>(null);

  const invalidate = () => { qc.invalidateQueries({ queryKey: ['mcp-servers'] }); qc.invalidateQueries({ queryKey: ['skills'] }); };
  const fetchTools = useMutation({
    mutationFn: (id: string) => post<{ tools: Array<Record<string, unknown>> }>(`/api/v1/capabilities/mcp-servers/${id}/fetch-tools`),
    onSuccess: (data, id) => { setTools(data.tools || []); setToolsOf(id); invalidate(); toast('工具列表已拉取', 'success'); },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  async function submit() {
    try {
      if (modal === 'mcp') {
        await post('/api/v1/capabilities/mcp-servers', {
          name: form.name,
          transport: form.transport || 'streamable HTTP',
          endpoint: form.endpoint,
          tools_json: [],
        });
      } else {
        await post('/api/v1/capabilities/skills', {
          name: form.name,
          version: form.version || '1.0.0',
          description: form.description || '',
          spec_json: {},
        });
      }
      setModal(null);
      invalidate();
      toast('登记成功', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">MCP 与 Skill 能力中心</h1>
          <p className="page-desc">登记 MCP Server 与 Skill 能力包，按工具粒度授权给 Agent 使用</p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => { setModal('mcp'); setForm({}); }}><Plus /> 登记 MCP Server</button>
          <button className="btn primary" onClick={() => { setModal('skill'); setForm({}); }}><Plus /> 上传 Skill</button>
        </div>
      </div>

      <Card title={`MCP Server · 已登记 ${mcps.data?.length || 0} 个`} sub="支持 stdio 与 streamable HTTP 传输方式" style={{ marginBottom: 16 }}>
        <StateView loading={mcps.isLoading} error={mcps.error} empty={!mcps.data?.length}>
          <div className="table-wrap">
            <table>
              <thead><tr><th>名称</th><th>传输方式</th><th>Endpoint</th><th>工具数</th><th>状态</th><th>操作</th></tr></thead>
              <tbody>
                {(mcps.data || []).map((m) => (
                  <tr key={m.id}>
                    <td><strong>{m.name}</strong></td>
                    <td>{m.transport}</td>
                    <td className="mono">{m.endpoint}</td>
                    <td>{(m.tools_json || []).length}</td>
                    <td><Badge status={m.status} /></td>
                    <td><button className="btn sm" onClick={() => fetchTools.mutate(m.id)}><RefreshCw /> 拉取工具</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </StateView>
      </Card>

      <div className="grid grid-2">
        <Card title="工具清单" sub={toolsOf ? `来自 Server ${toolsOf.slice(0, 8)} · 可按工具粒度授权给 Agent` : '点击上方「拉取工具」展示工具与参数 schema'}>
          <StateView loading={fetchTools.isPending} empty={!tools.length} emptyText="尚未拉取工具">
            <div className="table-wrap">
              <table>
                <thead><tr><th>工具名称</th><th>说明</th></tr></thead>
                <tbody>
                  {tools.map((t, i) => (
                    <tr key={String(t.name || i)}>
                      <td className="mono">{String(t.name || `tool_${i}`)}</td>
                      <td style={{ color: 'var(--text-secondary)' }}>{String(t.description || '—')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>

        <Card title={`Skill 能力包 · ${skills.data?.length || 0} 个`} sub="支持参数 schema 与版本管理">
          <StateView loading={skills.isLoading} error={skills.error} empty={!skills.data?.length}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {(skills.data || []).map((s) => (
                <div key={s.id} className="step-card" style={{ marginBottom: 0 }}>
                  <div className="step-top">
                    <strong>{s.name}</strong>
                    <span className="badge brand">v{s.version}</span>
                    <Badge status={s.status} />
                  </div>
                  <div className="step-body">{s.description || '暂无描述'}</div>
                </div>
              ))}
            </div>
          </StateView>
        </Card>
      </div>

      {modal && (
        <Modal
          title={modal === 'mcp' ? '登记 MCP Server' : '登记 Skill 能力包'}
          onClose={() => setModal(null)}
          footer={<><button className="btn" onClick={() => setModal(null)}>取消</button><button className="btn primary" onClick={submit}>保存</button></>}
        >
          <div className="form-field"><label>名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          {modal === 'mcp' ? (
            <>
              <div className="form-field"><label>传输方式</label><select className="select" value={form.transport || 'streamable HTTP'} onChange={(e) => setForm({ ...form, transport: e.target.value })}><option>streamable HTTP</option><option>stdio</option></select></div>
              <div className="form-field"><label>Endpoint</label><input className="input" value={form.endpoint || ''} onChange={(e) => setForm({ ...form, endpoint: e.target.value })} placeholder="https://mcp.corp.local/crm" /></div>
            </>
          ) : (
            <>
              <div className="form-field"><label>版本</label><input className="input" value={form.version || '1.0.0'} onChange={(e) => setForm({ ...form, version: e.target.value })} /></div>
              <div className="form-field"><label>描述</label><textarea className="textarea" value={form.description || ''} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}
