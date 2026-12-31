import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Loader2, Plus, RefreshCw, Search, Send, Trash2, Zap } from 'lucide-react';
import { ApiError, del, get, getAccessToken, patch, post } from '../api/client';
import type { CallLog, ChatCompletion, ModelCatalogItem, Provider } from '../api/types';
import { Badge, Card, Modal, StateView, formatMoney, formatNumber, formatTime, useToast } from '../components/ui';

type ModalKind = 'provider' | 'key' | 'model' | 'add-model' | 'delete-model' | null;

const SOURCE_LABELS: Record<string, string> = {
  upstream: '上游元数据',
  preset: '内置规格',
  default: '默认值',
  manual: '手动设置',
};

function sourceLabel(source?: string) {
  return SOURCE_LABELS[source || 'default'] || '默认值';
}

export function ModelsPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const [tab, setTab] = useState<'config' | 'debug' | 'logs'>('config');
  const [selected, setSelected] = useState<string | null>(null);
  const [modal, setModal] = useState<ModalKind>(null);
  const [editingModel, setEditingModel] = useState<ModelCatalogItem | null>(null);
  const [deletingModel, setDeletingModel] = useState<(ModelCatalogItem & { provider_name: string }) | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [modelPage, setModelPage] = useState(1);
  const [modelPageSize, setModelPageSize] = useState(10);
  const [detecting, setDetecting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const invalidate = () => qc.invalidateQueries({ queryKey: ['providers'] });
  async function runBusy(key: string, fn: () => Promise<unknown>) {
    if (busyKey) return;
    setBusyKey(key);
    try {
      const res = await fn();
      invalidate();
      if (res && typeof res === 'object' && 'message' in res) toast(String(res.message), 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setBusyKey(null);
    }
  }

  const list = providers.data || [];
  const active = list.find((p) => p.id === selected) || list[0];
  const allModels = list.flatMap((p) => p.models.map((m) => ({ ...m, provider_name: p.name })));
  const modelTotalPages = Math.max(1, Math.ceil(allModels.length / modelPageSize));
  const modelPageNumbers = Array.from(
    { length: Math.min(5, modelTotalPages) },
    (_, i) => Math.min(Math.max(1, modelPage - 2), Math.max(1, modelTotalPages - 4)) + i,
  );
  const pagedModels = allModels.slice((modelPage - 1) * modelPageSize, modelPage * modelPageSize);

  useEffect(() => {
    if (modelPage > modelTotalPages) setModelPage(modelTotalPages);
  }, [modelPage, modelTotalPages]);

  function openModal(kind: ModalKind, initial: Record<string, string> = {}) {
    setModal(kind);
    setForm(initial);
    setEditingModel(null);
    setDeletingModel(null);
    setDetecting(false);
  }

  function openEditModel(m: ModelCatalogItem) {
    setModal('model');
    setEditingModel(m);
    setForm({
      display_name: m.display_name,
      context_length: String(m.context_length),
      max_output_tokens: String(m.max_output_tokens ?? 8192),
      input_price_per_1k: String(m.input_price_per_1k),
      output_price_per_1k: String(m.output_price_per_1k),
      enabled: m.enabled ? 'true' : 'false',
      is_default: m.is_default ? 'true' : 'false',
    });
  }

  async function submitModal() {
    if (submitting) return;
    setSubmitting(true);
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
          ...(form.context_length ? { context_length: Number(form.context_length) } : {}),
          ...(form.max_output_tokens ? { max_output_tokens: Number(form.max_output_tokens) } : {}),
          input_price_per_1k: Number(form.input_price_per_1k),
          output_price_per_1k: Number(form.output_price_per_1k),
          enabled: form.enabled !== 'false',
          is_default: form.is_default === 'true',
        });
        toast('模型配置已更新', 'success');
      } else if (modal === 'add-model') {
        await post('/api/v1/providers/models', {
          provider_id: form.provider_id || active?.id,
          model_name: form.model_name,
          display_name: form.display_name || form.model_name,
          ...(form.context_length ? { context_length: Number(form.context_length) } : {}),
          ...(form.max_output_tokens ? { max_output_tokens: Number(form.max_output_tokens) } : {}),
          input_price_per_1k: Number(form.input_price_per_1k || 0),
          output_price_per_1k: Number(form.output_price_per_1k || 0),
        });
        toast('模型已添加', 'success');
      } else if (modal === 'delete-model' && deletingModel) {
        await del(`/api/v1/providers/models/${deletingModel.id}`);
        toast(`模型 ${deletingModel.model_name} 已删除`, 'success');
      }
      setModal(null);
      invalidate();
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSubmitting(false);
    }
  }

  async function detectSpec() {
    const providerId = form.provider_id || active?.id;
    if (!providerId || !form.model_name?.trim()) {
      toast('请先选择厂商并填写模型标识', 'error');
      return;
    }
    setDetecting(true);
    try {
      const spec = await post<{
        context_length: number;
        max_output_tokens: number;
        context_source: string;
        output_source: string;
      }>('/api/v1/providers/models/detect', {
        provider_id: providerId,
        model_name: form.model_name.trim(),
      });
      setForm((prev) => ({
        ...prev,
        context_length: String(spec.context_length),
        max_output_tokens: String(spec.max_output_tokens),
      }));
      toast(
        `已探测：上下文 ${formatNumber(spec.context_length)}（${sourceLabel(spec.context_source)}）· 输出 ${formatNumber(spec.max_output_tokens)}（${sourceLabel(spec.output_source)}）`,
        'success',
      );
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setDetecting(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">模型配置</h1>
          <p className="page-desc">配置模型厂商与密钥、管理模型目录，并通过统一网关在线调试与查看调用日志</p>
        </div>
        {tab === 'config' && (
          <div className="head-actions">
            <button className="btn" disabled={Boolean(busyKey)}
              onClick={() => void runBusy('sync-all', () => Promise.all(list.map((p) => post(`/api/v1/providers/${p.id}/sync-models`))))}>
              {busyKey === 'sync-all' ? <Loader2 className="spin" /> : <RefreshCw />}
              {busyKey === 'sync-all' ? '同步中…' : '同步全部模型'}
            </button>
            <button className="btn primary" onClick={() => openModal('provider')}><Plus /> 新增厂商</button>
          </div>
        )}
      </div>

      <div className="tabs">
        <button className={`tab ${tab === 'config' ? 'active' : ''}`} onClick={() => setTab('config')}>厂商与模型目录</button>
        <button className={`tab ${tab === 'debug' ? 'active' : ''}`} onClick={() => setTab('debug')}>模型调用调试</button>
        <button className={`tab ${tab === 'logs' ? 'active' : ''}`} onClick={() => setTab('logs')}>调用日志</button>
      </div>

      {tab === 'config' && (
        <StateView loading={providers.isLoading} error={providers.error} empty={!list.length} emptyText="尚未配置模型厂商，请先新增厂商并添加 API Key">
          <div className="grid grid-3" style={{ marginBottom: 16 }}>
            {list.map((p) => (
              <div
                key={p.id}
                className={`card pick-card ${active?.id === p.id ? 'is-active' : ''}`}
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
                  <button className="btn sm" disabled={Boolean(busyKey)}
                    onClick={() => void runBusy(`sync:${active.id}`, () => post(`/api/v1/providers/${active.id}/sync-models`))}>
                    {busyKey === `sync:${active.id}` ? <Loader2 className="spin" /> : <RefreshCw />}
                    {busyKey === `sync:${active.id}` ? '同步中…' : '同步模型'}
                  </button>
                  <button className="btn sm" disabled={Boolean(busyKey)}
                    onClick={() => void runBusy(`test:${active.id}`, () => post(`/api/v1/providers/${active.id}/test`))}>
                    {busyKey === `test:${active.id}` ? <Loader2 className="spin" /> : <Zap />}
                    {busyKey === `test:${active.id}` ? '测试中…' : '探活测试'}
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
                            <button className="btn sm" disabled={Boolean(busyKey)}
                              onClick={() => void runBusy(`key-status:${k.id}`, () => post(`/api/v1/providers/keys/${k.id}/status?status=${k.status === 'active' ? 'disabled' : 'active'}`))}>
                              {busyKey === `key-status:${k.id}` ? '处理中…' : (k.status === 'active' ? '禁用' : '启用')}
                            </button>
                            <button className="btn sm danger" disabled={Boolean(busyKey)}
                              onClick={() => void runBusy(`key-del:${k.id}`, () => del(`/api/v1/providers/keys/${k.id}`))}>
                              {busyKey === `key-del:${k.id}` ? '删除中…' : '删除'}
                            </button>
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
            <Card
              title="模型目录"
              actions={<button className="btn sm primary" onClick={() => openModal('add-model', { provider_id: active?.id || '' })}><Plus /> 新增模型</button>}
            >
              <div className="table-wrap">
                <table>
                  <thead><tr><th>模型标识</th><th>显示名</th><th>厂商</th><th>上下文长度</th><th>最大输出长度</th><th>输入单价 /1K</th><th>输出单价 /1K</th><th>默认</th><th>状态</th><th>操作</th></tr></thead>
                  <tbody>
                    {pagedModels.map((m) => (
                      <tr key={m.id}>
                        <td className="mono">{m.model_name}</td>
                        <td>{m.display_name || '—'}</td>
                        <td>{m.provider_name}</td>
                        <td>{formatNumber(m.context_length)}</td>
                        <td>{formatNumber(m.max_output_tokens)}</td>
                        <td>¥{m.input_price_per_1k}</td>
                        <td>¥{m.output_price_per_1k}</td>
                        <td>{m.is_default ? '是' : '否'}</td>
                        <td><Badge status={m.enabled ? 'active' : 'disabled'} /></td>
                        <td>
                          <div className="inline-controls">
                            <button className="btn sm" onClick={() => openEditModel(m)}>修改</button>
                            <button className="btn sm danger" onClick={() => { setDeletingModel(m); setModal('delete-model'); }}><Trash2 /> 删除</button>
                          </div>
                        </td>
                      </tr>
                    ))}
                    {!allModels.length && <tr><td colSpan={10} style={{ color: 'var(--text-secondary)', textAlign: 'center' }}>暂无模型，请先同步模型或点击「新增模型」</td></tr>}
                  </tbody>
                </table>
              </div>
              <div className="audit-pagination">
                <div className="audit-pagination-info">
                  共 <strong>{formatNumber(allModels.length)}</strong> 个模型 · 第 {modelPage} / {modelTotalPages} 页
                </div>
                <div className="audit-pagination-controls">
                  <label className="audit-page-size">每页
                    <select className="select" value={modelPageSize} onChange={(e) => { setModelPageSize(Number(e.target.value)); setModelPage(1); }}>
                      <option value={10}>10 条</option>
                      <option value={20}>20 条</option>
                      <option value={50}>50 条</option>
                    </select>
                  </label>
                  <button className="btn sm ghost" disabled={modelPage <= 1} onClick={() => setModelPage(1)} title="首页">«</button>
                  <button className="btn sm ghost" disabled={modelPage <= 1} onClick={() => setModelPage((p) => Math.max(1, p - 1))} title="上一页"><ChevronLeft /></button>
                  {modelPageNumbers.map((n) => (
                    <button key={n} className={`btn sm ${n === modelPage ? 'primary' : 'ghost'}`} onClick={() => setModelPage(n)}>{n}</button>
                  ))}
                  <button className="btn sm ghost" disabled={modelPage >= modelTotalPages} onClick={() => setModelPage((p) => Math.min(modelTotalPages, p + 1))} title="下一页"><ChevronRight /></button>
                  <button className="btn sm ghost" disabled={modelPage >= modelTotalPages} onClick={() => setModelPage(modelTotalPages)} title="末页">»</button>
                </div>
              </div>
            </Card>
          </div>
        </StateView>
      )}

      {tab === 'debug' && <GatewayDebugPanel />}
      {tab === 'logs' && <GatewayLogsPanel />}

      {modal && (
        <Modal
          title={
            modal === 'provider' ? '新增模型厂商'
              : modal === 'key' ? `为 ${active?.name} 添加 API Key`
                : modal === 'model' ? '修改模型配置'
                  : modal === 'add-model' ? '新增模型'
                    : '删除模型'
          }
          onClose={() => setModal(null)}
          footer={<>
            <button className="btn" disabled={submitting} onClick={() => setModal(null)}>取消</button>
            <button className={`btn ${modal === 'delete-model' ? 'danger' : 'primary'}`} disabled={submitting} onClick={submitModal}>
              {submitting ? <Loader2 className="spin" /> : null}
              {submitting ? '保存中…' : (modal === 'delete-model' ? '确认删除' : '保存')}
            </button>
          </>}
        >
          {modal === 'provider' && (
            <>
              <div className="form-field"><label>厂商名称</label><input className="input" value={form.name || ''} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="如 DeepSeek 官方" /></div>
              <div className="form-field"><label>Base URL</label><input className="input" value={form.base_url || ''} onChange={(e) => setForm({ ...form, base_url: e.target.value })} placeholder="https://api.deepseek.com/v1" /></div>
              <div className="form-field"><label>协议类型</label>
                <select className="select" value={form.protocol || 'openai_compatible'} onChange={(e) => setForm({ ...form, protocol: e.target.value })}>
                  <option value="openai_compatible">OpenAI 兼容</option>
                  <option value="anthropic">Anthropic</option>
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
              <div className="mono" style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 12 }}>{editingModel?.model_name}</div>
              <div className="form-field"><label>显示名称</label><input className="input" value={form.display_name || ''} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-field"><label>上下文长度</label><input className="input" type="number" min={512} value={form.context_length || ''} onChange={(e) => setForm({ ...form, context_length: e.target.value })} /></div>
                <div className="form-field"><label>最大输出长度（tokens，控制单次回复/报告上限）</label><input className="input" type="number" min={128} max={128000} value={form.max_output_tokens || ''} onChange={(e) => setForm({ ...form, max_output_tokens: e.target.value })} /></div>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: -4 }}>
                当前来源：上下文 {sourceLabel(editingModel?.context_source)} · 最大输出 {sourceLabel(editingModel?.output_source)}（手动修改后标记为手动设置，同步模型不会覆盖）
              </div>
              <div className="form-field"><label>启用状态</label><select className="select" value={form.enabled || 'true'} onChange={(e) => setForm({ ...form, enabled: e.target.value })}><option value="true">启用</option><option value="false">禁用</option></select></div>
              <div className="form-row">
                <div className="form-field"><label>输入单价 /1K (¥)</label><input className="input" type="number" step="0.0001" value={form.input_price_per_1k || ''} onChange={(e) => setForm({ ...form, input_price_per_1k: e.target.value })} /></div>
                <div className="form-field"><label>输出单价 /1K (¥)</label><input className="input" type="number" step="0.0001" value={form.output_price_per_1k || ''} onChange={(e) => setForm({ ...form, output_price_per_1k: e.target.value })} /></div>
              </div>
              <div className="form-field"><label>设为默认模型</label><select className="select" value={form.is_default || 'false'} onChange={(e) => setForm({ ...form, is_default: e.target.value })}><option value="false">否</option><option value="true">是</option></select></div>
            </>
          )}
          {modal === 'add-model' && (
            <>
              <div className="form-field"><label>所属厂商</label>
                <select className="select" value={form.provider_id || active?.id || ''} onChange={(e) => setForm({ ...form, provider_id: e.target.value })}>
                  {list.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              </div>
              <div className="form-field"><label>模型标识（与上游一致）</label><input className="input" value={form.model_name || ''} onChange={(e) => setForm({ ...form, model_name: e.target.value })} placeholder="如 deepseek-chat" /></div>
              <div className="form-field"><label>显示名称</label><input className="input" value={form.display_name || ''} onChange={(e) => setForm({ ...form, display_name: e.target.value })} /></div>
              <div className="form-row">
                <div className="form-field"><label>上下文长度（留空自动探测）</label><input className="input" type="number" min={512} value={form.context_length || ''} onChange={(e) => setForm({ ...form, context_length: e.target.value })} placeholder="留空自动探测，获取不到用默认 8192" /></div>
                <div className="form-field"><label>最大输出长度（留空自动探测）</label><input className="input" type="number" min={128} max={128000} value={form.max_output_tokens || ''} onChange={(e) => setForm({ ...form, max_output_tokens: e.target.value })} placeholder="留空自动探测，获取不到用默认 8192" /></div>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, fontSize: 12, color: 'var(--text-secondary)' }}>
                <span>依据上游元数据 / 内置规格设置，获取不到时使用默认值</span>
                <button className="btn sm" type="button" onClick={detectSpec} disabled={detecting}>
                  {detecting ? <Loader2 className="spin" /> : <Search />} {detecting ? '探测中…' : '自动探测'}
                </button>
              </div>
              <div className="form-row">
                <div className="form-field"><label>输入单价 /1K (¥)</label><input className="input" type="number" step="0.0001" value={form.input_price_per_1k || '0'} onChange={(e) => setForm({ ...form, input_price_per_1k: e.target.value })} /></div>
                <div className="form-field"><label>输出单价 /1K (¥)</label><input className="input" type="number" step="0.0001" value={form.output_price_per_1k || '0'} onChange={(e) => setForm({ ...form, output_price_per_1k: e.target.value })} /></div>
              </div>
            </>
          )}
          {modal === 'delete-model' && deletingModel && (
            <div style={{ fontSize: 13, lineHeight: 1.7 }}>
              确认删除模型 <strong className="mono">{deletingModel.model_name}</strong>（{deletingModel.provider_name}）？
              <p style={{ color: 'var(--text-secondary)', marginTop: 10 }}>
                删除后该模型将从目录移除，引用它的 Agent 会被解除模型绑定，需要重新选择模型；历史调用日志保留。
              </p>
            </div>
          )}
        </Modal>
      )}
    </>
  );
}

function GatewayDebugPanel() {
  const qc = useQueryClient();
  const toast = useToast();
  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const models = (providers.data || []).flatMap((p) => p.models.filter((m) => m.enabled).map((m) => ({ ...m, provider_name: p.name })));
  const [model, setModel] = useState('');
  const [system, setSystem] = useState('你是企业内部 AI 助手，回答需准确、简洁，并注明数据来源。');
  const [user, setUser] = useState('请总结本季度企业模型网关的调用趋势，并识别异常流量与优化建议。');
  const [temperature, setTemperature] = useState('0.7');
  const [maxTokens, setMaxTokens] = useState('2048');
  const [stream, setStream] = useState(true);
  const [loading, setLoading] = useState(false);
  const [answer, setAnswer] = useState('');
  const [metrics, setMetrics] = useState<{ request_id?: string; cost_cny?: number; latency_ms?: number; usage?: ChatCompletion['usage'] } | null>(null);

  const selectedModel = model || models[0]?.model_name || '';

  useEffect(() => {
    const picked = models.find((m) => m.model_name === selectedModel);
    if (picked) setMaxTokens(String(picked.max_output_tokens ?? 8192));
    // 仅在模型选择或模型目录变化时同步默认输出长度
  }, [selectedModel, providers.data]);

  async function send() {
    if (!selectedModel) {
      toast('请先在「厂商与模型目录」中配置模型', 'error');
      return;
    }
    setLoading(true);
    setAnswer('');
    setMetrics(null);
    const started = performance.now();
    try {
      const body = {
        model: selectedModel,
        messages: [
          ...(system ? [{ role: 'system', content: system }] : []),
          { role: 'user', content: user },
        ],
        temperature: Number(temperature),
        max_tokens: Number(maxTokens),
        stream,
      };
      const token = getAccessToken();
      const res = await fetch('/api/v1/gateway/chat/completions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        credentials: 'include',
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        let err = { code: 'UNKNOWN', message: `请求失败 (${res.status})` };
        try { err = await res.json(); } catch { /* ignore */ }
        throw new ApiError(res.status, err);
      }
      if (stream) {
        const reader = res.body?.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let out = '';
        if (reader) {
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            const parts = buffer.split('\n\n');
            buffer = parts.pop() || '';
            for (const part of parts) {
              const line = part.split('\n').find((l) => l.startsWith('data: '));
              if (!line) continue;
              const data = line.slice(6);
              if (data === '[DONE]') continue;
              try {
                const chunk = JSON.parse(data);
                out += chunk.choices?.[0]?.delta?.content || '';
                setAnswer(out);
              } catch { /* ignore malformed chunk */ }
            }
          }
        }
        setMetrics({ request_id: res.headers.get('x-request-id') || undefined, latency_ms: Math.round(performance.now() - started) });
      } else {
        const data = (await res.json()) as ChatCompletion & { aipostway?: { request_id?: string; cost_cny?: number; latency_ms?: number } };
        const meta = data.aipostway || data;
        setAnswer(data.choices?.[0]?.message?.content || '');
        setMetrics({
          request_id: meta.request_id,
          cost_cny: meta.cost_cny,
          latency_ms: meta.latency_ms,
          usage: data.usage,
        });
      }
      qc.invalidateQueries({ queryKey: ['gateway-logs'] });
      qc.invalidateQueries({ queryKey: ['stats'] });
      toast('模型调用成功', 'success');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid grid-side">
      <Card title="请求参数" sub="选择已配置的模型并输入 Prompt">
        <div className="form-field">
          <label>模型</label>
          <select className="select" value={selectedModel} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => <option key={m.id} value={m.model_name}>{m.model_name} · {m.provider_name}</option>)}
            {!models.length && <option value="">暂无可用模型</option>}
          </select>
        </div>
        <div className="form-field"><label>System Prompt</label><textarea className="textarea" value={system} onChange={(e) => setSystem(e.target.value)} /></div>
        <div className="form-field"><label>User Message</label><textarea className="textarea" style={{ minHeight: 120 }} value={user} onChange={(e) => setUser(e.target.value)} /></div>
        <div className="form-row">
          <div className="form-field"><label>temperature</label><input className="input" type="number" step="0.1" min="0" max="2" value={temperature} onChange={(e) => setTemperature(e.target.value)} /></div>
          <div className="form-field"><label>max_tokens</label><input className="input" type="number" min="1" value={maxTokens} onChange={(e) => setMaxTokens(e.target.value)} /></div>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 6 }}>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-secondary)' }}>
            <input type="checkbox" checked={stream} onChange={(e) => setStream(e.target.checked)} /> 流式输出 (SSE)
          </label>
          <button className="btn primary" onClick={send} disabled={loading || !models.length}>
            {loading ? <Loader2 className="spin" /> : <Send />} {loading ? '请求中…' : '发送请求'}
          </button>
        </div>
      </Card>

      <Card title="响应结果" sub="模型输出与计量明细">
        <div className="form-row" style={{ marginBottom: 14 }}>
          <div><div className="kpi-label">Prompt</div><strong>{formatNumber(metrics?.usage?.prompt_tokens)} tok</strong></div>
          <div><div className="kpi-label">Completion</div><strong>{formatNumber(metrics?.usage?.completion_tokens)} tok</strong></div>
          <div><div className="kpi-label">耗时</div><strong>{metrics?.latency_ms ?? 0} ms</strong></div>
          <div><div className="kpi-label">成本</div><strong>{formatMoney(metrics?.cost_cny)}</strong></div>
        </div>
        {metrics?.request_id && <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)', marginBottom: 10 }}>request_id: {metrics.request_id}</div>}
        <div className="report-md">{answer || '响应内容将显示在这里…'}</div>
      </Card>
    </div>
  );
}

function GatewayLogsPanel() {
  const logs = useQuery({ queryKey: ['gateway-logs'], queryFn: () => get<CallLog[]>('/api/v1/gateway/logs?limit=100') });
  return (
    <Card title="最近调用日志" sub="按时间与状态检索网关调用记录">
      <StateView loading={logs.isLoading} error={logs.error} empty={!logs.data?.length}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Request ID</th><th>模型</th><th>Prompt</th><th>Completion</th><th>Token</th><th>耗时</th><th>成本</th><th>状态</th><th>时间</th></tr></thead>
            <tbody>
              {(logs.data || []).map((l) => (
                <tr key={l.id}>
                  <td className="mono">{l.request_id}</td>
                  <td>{l.model_name}</td>
                  <td>{formatNumber(l.prompt_tokens)}</td>
                  <td>{formatNumber(l.completion_tokens)}</td>
                  <td>{formatNumber(l.total_tokens)}</td>
                  <td>{l.latency_ms} ms</td>
                  <td>{formatMoney(l.cost_cny)}</td>
                  <td><Badge status={l.status} /></td>
                  <td>{formatTime(l.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </StateView>
    </Card>
  );
}
