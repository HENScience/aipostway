import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, RefreshCw, Zap } from 'lucide-react';
import { del, get, patch, post } from '../api/client';
import type { ModelCatalogItem, Provider } from '../api/types';
import { Badge, Card, Modal, StateView, formatTime, useToast } from '../components/ui';

export function ModelsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const [selected, setSelected] = useState<string | null>(null);
  const [modal, setModal] = useState<'provider' | 'key' | 'model' | null>(null);
  const [editingModel, setEditingModel] = useState<ModelCatalogItem | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});

  const invalidate = () => qc.invalidateQueries({ queryKey: ['providers'] });
  const action = useMutation({
    mutationFn: async (fn: () => Promise<unknown>) => fn(),
    onSuccess: () => { invalidate(); },
    onError: (e: Error) => toast(e.message, 'error'),
  });

  const list = providers.data || [];
  const active = list.find((p) => p.id === selected) || list[0];
  const allModels = list.flatMap((p) => p.models.map((m) => ({ ...m, provider_name: p.name })));

  function openModal(kind: typeof modal, initial: Record<string, string> = {}) {
    setModal(kind);
    setForm(initial);
    setEditingModel(null);
  }

  function openEditModel(m: ModelCatalogItem) {
    setModal('model');
    setEditingModel(m);
    setForm({
      display_name: m.display_name,
      context_length: String(m.context_length),
      input_price_per_1k: String(m.input_price_per_1k),
      output_price_per_1k: String(m.output_price_per_1k),
    });
  }

  async function submitModal() {
    try {
      if (modal === 'provider') {
        await post('/api/v1/providers', {
          name: form.name,
          base_url: form.base_url,
          protocol: form.protocol || 'openai_compatible',
          config_json: {},
        });
        toast('厂商已创建', 'success');
      } else if (modal === 'key' && active) {
        await post(`/api/v1/providers/${active.id}/keys`, {
          api_key: form.api_key,
          weight: Number(form.weight || 1),
        });
        toast('API Key 已加密入库', 'success');
      } else if (modal === 'model' && editingModel) {
        await patch(`/api/v1/providers/models/${editingModel.id}`, {
          display_name: form.display_name,
          context_length: Number(form.context_length),
          input_price_per_1k: Number(form.input_price_per_1k),
          output_price_per_1k: Number(form.output_price_per_1k),
          enabled: form.enabled !== 'false',
        });
        toast('模型配置已更新', 'success');
      }
      setModal(null);
      invalidate();
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">模型厂商与密钥配置</h1>
          <p className="page-desc">配置多家模型厂商与多 Key 池，自动拉取模型目录并支持手工修改</p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => action.mutate(() => Promise.all(list.map((p) => post(`/api/v1/providers/${p.id}/sync-models`))))}>
            <RefreshCw /> 同步全部模型
          </button>
          <button className="btn primary" onClick={() => openModal('provider')}><Plus /> 新增厂商</button>
        </div>
      </div>

      <StateView loading={providers.isLoading} error={providers.error} empty={!list.length} emptyText="尚未配置模型厂商">
        <div className="grid grid-3" style={{ marginBottom: 16 }}>
          {list.map((p) => (
            <div
              key={p.id}
              className="card"
              onClick={() => setSelected(p.id)}
              style={{ cursor: 'pointer', borderColor: active?.id === p.id ? 'var(--brand)' : undefined, boxShadow: active?.id === p.id ? '0 0 0 3px rgba(38,99,235,0.1)' : undefined }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <strong style={{ fontSize: 15 }}>{p.name}</strong>
                <Badge status={p.status} />
              </div>
              <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)', margin: '8px 0 12px', wordBreak: 'break-all' }}>
                {p.base_url}
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                {p.keys.length} 个 Key · {p.models.length} 个模型 · {p.protocol}
              </div>
            </div>
          ))}
        </div>

        {active && (
          <Card
            title={`API Key 池 · ${active.name}`}
            sub="密钥加密落库，仅掩码展示；支持权重、禁用/启用与探活"
            actions={
              <div className="inline-controls">
                <button className="btn sm" onClick={() => action.mutate(() => post(`/api/v1/providers/${active.id}/sync-models`))}>
                  <RefreshCw /> 同步模型
                </button>
                <button className="btn sm" onClick={() => action.mutate(() => post(`/api/v1/providers/${active.id}/test`))}>
                  <Zap /> 探活测试
                </button>
                <button className="btn sm primary" onClick={() => openModal('key')}><Plus /> 添加 Key</button>
              </div>
            }
          >
            <div className="table-wrap">
              <table>
                <thead><tr><th>密钥标识</th><th>状态</th><th>权重</th><th>失败次数</th><th>最近使用</th><th>操作</th></tr></thead>
                <tbody>
                  {active.keys.map((k) => (
                    <tr key={k.id}>
                      <td className="mono">{k.masked_key}</td>
                      <td><Badge status={k.status} /></td>
                      <td>{k.weight}</td>
                      <td>{k.fail_count}</td>
                      <td>{formatTime(k.last_used_at)}</td>
                      <td>
                        <div className="inline-controls">
                          <button className="btn sm" onClick={() => action.mutate(() => post(`/api/v1/providers/keys/${k.id}/status?status=${k.status === 'active' ? 'disabled' : 'active'}`))}>
                            {k.status === 'active' ? '禁用' : '启用'}
                          </button>
                          <button className="btn sm danger" onClick={() => action.mutate(() => del(`/api/v1/providers/keys/${k.id}`))}>删除</button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {!active.keys.length && <tr><td colSpan={6} style={{ color: 'var(--text-secondary)', textAlign: 'center' }}>暂无 Key，请点击「添加 Key」</td></tr>}
                </tbody>
              </table>
            </div>
          </Card>
        )}

        <div style={{ marginTop: 16 }}>
          <Card title="模型目录（自动拉取 · 支持手工修改）">
            <div className="table-wrap">
              <table>
                <thead><tr><th>模型标识</th><th>显示名</th><th>厂商</th><th>上下文长度</th><th>输入单价 /1K</th><th>输出单价 /1K</th><th>默认</th><th>状态</th><th>操作</th></tr></thead>
                <tbody>
                  {allModels.map((m) => (
                    <tr key={m.id}>
                      <td className="mono">{m.model_name}</td>
                      <td>{m.display_name || '—'}</td>
                      <td>{m.provider_name}</td>
                      <td>{formatNumber(m.context_length)}</td>
                      <td>¥{m.input_price_per_1k}</td>
                      <td>¥{m.output_price_per_1k}</td>
                      <td>{m.is_default ? '是' : '否'}</td>
                      <td><Badge status={m.enabled ? 'active' : 'disabled'} /></td>
                      <td><button className="btn sm" onClick={() => openEditModel(m)}>修改</button></td>
                    </tr>
                  ))}
                  {!allModels.length && <tr><td colSpan={9} style={{ color: 'var(--text-secondary)', textAlign: 'center' }}>暂无模型，请先同步模型</td></tr>}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      </StateView>

      {modal && (
        <Modal
          title={modal === 'provider' ? '新增模型厂商' : modal === 'key' ? `为 ${active?.name} 添加 API Key` : '修改模型配置'}
          onClose={() => setModal(null)}
          footer={<><button className="btn" onClick={() => setModal(null)}>取消</button><button className="btn primary" onClick={submitModal}>保存</button></>}
        >
          {modal === 'provider' && (
            <>
              <div className="form-field"><label>厂商名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="如 DeepSeek 官方" /></div>
              <div className="form-field"><label>Base URL</label><input className="input" value={form.base_url || ''} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.deepseek.com/v1" /></div>
              <div className="form-field"><label>协议类型</label>
                <select className="select" value={form.protocol || 'openai_compatible'} onChange={(e) => setForm({ ...form, protocol: e.target.value })}>
                  <option value="openai_compatible">OpenAI 兼容</option>
                  <option value="anthropic">Anthropic</option>
                  <option value="mock">本地演示 (mock)</option>
                </select>
              </div>
            </>
          )}
          {modal === 'key' && (
            <>
              <div className="form-field"><label>API Key（仅创建时可见，加密落库）</label><input className="input" type="password" value={form.api_key || ''} onChange={(e) => setForm({ ...form, api_key: e.target.value })} placeholder="sk-..." /></div>
              <div className="form-field"><label>权重（1-100）</label><input className="input" type="number" min={1} max={100} value={form.weight || '1'} onChange={(e) => setForm({ ...form, weight: e.target.value })} /></div>
            </>
          )}
          {modal === 'model' && (
            <>
              <div className="form-field"><label>显示名称</label><input className="input" value={form.display_name || ''} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-field"><label>上下文长度</label><input className="input" type="number" value={form.context_length || ''} onChange={(e) => setForm({ ...form, context_length: e.target.value })} /></div>
                <div className="form-field"><label>启用状态</label><select className="select" value={form.enabled || 'true'} onChange={(e) => setForm({ ...form, enabled: e.target.value })}><option value="true">启用</option><option value="false">禁用</option></select></div>
              </div>
              <div className="form-row">
                <div className="form-field"><label>输入单价 /1K (¥)</label><input className="input" type="number" step="0.0001" value={form.input_price_per_1k || ''} onChange={(e) => setForm({ ...form, input_price_per_1k: e.target.value })} /></div>
                <div className="form-field"><label>输出单价 /1K (¥)</label><input className="input" type="number" step="0.0001" value={form.output_price_per_1k || ''} onChange={(e) => setForm({ ...form, output_price_per_1k: e.target.value })} /></div>
              </div>
            </>
          )}
        </Modal>
      )}
    </>
  );
}

function formatNumber(n: number) {
  return n.toLocaleString('zh-CN');
}
