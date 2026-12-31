import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Boxes, Plus, RefreshCw, Server, X } from 'lucide-react';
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
  const [toolsOf, setToolsOf] = useState<McpServer | null>(null);

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ['mcp-servers'] });
    qc.invalidateQueries({ queryKey: ['skills'] });
  };
  const fetchTools = useMutation({
    mutationFn: (m: McpServer) =>
      post<{ tools: Array<Record<string, unknown>> }>(`/api/v1/capabilities/mcp-servers/${m.id}/fetch-tools`),
    onSuccess: (data, m) => {
      setTools(data.tools || []);
      setToolsOf(m);
      invalidate();
      toast(`已拉取 ${m.name} 的 ${(data.tools || []).length} 个工具`, 'success');
    },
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
      setForm({});
      invalidate();
      toast('登记成功', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function paramNames(t: Record<string, unknown>): string {
    const schema = (t.inputSchema || t.input_schema || {}) as Record<string, unknown>;
    const props = (schema.properties || {}) as Record<string, unknown>;
    const keys = Object.keys(props);
    return keys.length ? keys.join(', ') : '无参数';
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">能力中心</h1>
          <p className="page-desc">MCP Server 与 Skill 能力包分区管理；MCP 不固化进 Agent 配置，在对话输入框按次引用并在执行时实时解析工具清单</p>
        </div>
      </div>

      {/* 分区一：MCP Server */}
      <section className="cap-section">
        <div className="cap-section-head">
          <div className="cap-section-title-row">
            <div className="cap-section-icon"><Server size={20} /></div>
            <div>
              <div className="cap-section-title">
                MCP Server
                <span className="cap-count">{mcps.data?.length || 0}</span>
              </div>
              <div className="cap-section-desc">
                接入外部工具服务，支持 stdio 与 streamable HTTP 传输；拉取工具后可按工具粒度授权
              </div>
            </div>
          </div>
          <button className="btn primary" onClick={() => { setModal('mcp'); setForm({}); }}>
            <Plus /> 登记 MCP Server
          </button>
        </div>

        {mcps.isLoading || mcps.error || !mcps.data?.length ? (
          <Card>
            <StateView loading={mcps.isLoading} error={mcps.error} empty={!mcps.data?.length} emptyText="尚未登记 MCP Server" />
          </Card>
        ) : (
          <div className="cap-grid">
            {mcps.data.map((m) => (
              <div key={m.id} className={`cap-item ${toolsOf?.id === m.id ? 'is-selected' : ''}`}>
                <div className="cap-item-head">
                  <div className="cap-item-name">{m.name}</div>
                  <Badge status={m.status} />
                </div>
                <div className="cap-item-meta">
                  <div className="cap-item-row">
                    <span className="cap-item-label">传输方式</span>
                    <span className="cap-item-value">{m.transport}</span>
                  </div>
                  <div className="cap-item-row">
                    <span className="cap-item-label">Endpoint</span>
                    <span className="cap-item-value mono" title={m.endpoint}>{m.endpoint}</span>
                  </div>
                  <div className="cap-item-row">
                    <span className="cap-item-label">已登记工具</span>
                    <span className="cap-item-value">{(m.tools_json || []).length} 个</span>
                  </div>
                </div>
                <div className="cap-item-foot">
                  <span className="cap-item-hint">从服务端实时同步工具清单</span>
                  <button
                    className="btn sm"
                    disabled={fetchTools.isPending}
                    onClick={() => fetchTools.mutate(m)}
                  >
                    <RefreshCw /> 拉取工具
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {toolsOf && (
          <Card
            className="cap-tools-panel"
            title="工具清单"
            sub={`来自 ${toolsOf.name} · 可按工具粒度授权给 Agent`}
            actions={
              <button className="btn ghost sm" onClick={() => { setToolsOf(null); setTools([]); }} aria-label="收起工具清单">
                <X size={15} /> 收起
              </button>
            }
          >
            <StateView loading={fetchTools.isPending} empty={!tools.length} emptyText="该服务暂无可用工具">
              <div className="table-wrap">
                <table>
                  <thead><tr><th>工具名称</th><th>说明</th><th>参数</th></tr></thead>
                  <tbody>
                    {tools.map((t, i) => (
                      <tr key={String(t.name || i)}>
                        <td className="mono">{String(t.name || `tool_${i}`)}</td>
                        <td style={{ color: 'var(--text-secondary)' }}>{String(t.description || '—')}</td>
                        <td className="mono" style={{ color: 'var(--text-secondary)', fontSize: 12 }}>{paramNames(t)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </StateView>
          </Card>
        )}
      </section>

      {/* 分区二：Skill 能力包 */}
      <section className="cap-section">
        <div className="cap-section-head">
          <div className="cap-section-title-row">
            <div className="cap-section-icon"><Boxes size={20} /></div>
            <div>
              <div className="cap-section-title">
                Skill 能力包
                <span className="cap-count">{skills.data?.length || 0}</span>
              </div>
              <div className="cap-section-desc">
                沉淀可复用的任务规范与参数 Schema，支持版本管理并在 Agent 配置中绑定
              </div>
            </div>
          </div>
          <button className="btn" onClick={() => { setModal('skill'); setForm({}); }}>
            <Plus /> 上传 Skill
          </button>
        </div>

        {skills.isLoading || skills.error || !skills.data?.length ? (
          <Card>
            <StateView loading={skills.isLoading} error={skills.error} empty={!skills.data?.length} emptyText="尚未登记 Skill 能力包" />
          </Card>
        ) : (
          <div className="cap-grid">
            {skills.data.map((s) => {
              const schema = (s.schema_json || {}) as Record<string, unknown>;
              const props = (schema.properties || {}) as Record<string, unknown>;
              const paramCount = Object.keys(props).length;
              return (
                <div key={s.id} className="cap-item">
                  <div className="cap-item-head">
                    <div className="cap-item-name">{s.name}</div>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      <span className="badge brand">v{s.version}</span>
                      <Badge status={s.status} />
                    </div>
                  </div>
                  <div className="cap-item-desc">{s.description || '暂无描述'}</div>
                  <div className="cap-item-foot">
                    <span className="cap-item-hint">参数 Schema：{paramCount} 项</span>
                    <span className="cap-item-hint mono" title={s.id}>{s.id.slice(0, 8)}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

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
