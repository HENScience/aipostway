import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Send } from 'lucide-react';
import { ApiError, get, getAccessToken } from '../api/client';
import type { CallLog, ChatCompletion, Provider } from '../api/types';
import { Badge, Card, StateView, formatMoney, formatNumber, formatTime, useToast } from '../components/ui';

export function GatewayPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const [tab, setTab] = useState<'debug' | 'logs'>('debug');
  const providers = useQuery({ queryKey: ['providers'], queryFn: () => get<Provider[]>('/api/v1/providers') });
  const logs = useQuery({ queryKey: ['gateway-logs'], queryFn: () => get<CallLog[]>('/api/v1/gateway/logs?limit=100') });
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

  const selectedModel = model || models[0]?.model_name || 'mock-chat';

  async function send() {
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
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">模型在线调试</h1>
          <p className="page-desc">通过统一网关调试多厂商模型，计量 Token、成本与延迟并落库审计</p>
        </div>
      </div>
      <div className="tabs">
        <button className={`tab ${tab === 'debug' ? 'active' : ''}`} onClick={() => setTab('debug')}>在线调试</button>
        <button className={`tab ${tab === 'logs' ? 'active' : ''}`} onClick={() => setTab('logs')}>调用日志</button>
      </div>

      {tab === 'debug' ? (
        <div className="grid grid-side">
          <Card title="请求参数" sub="选择模型并输入 Prompt">
            <div className="form-field">
              <label>模型</label>
              <select className="select" value={selectedModel} onChange={(e) => setModel(e.target.value)}>
                {models.map((m) => <option key={m.id} value={m.model_name}>{m.model_name} · {m.provider_name}</option>)}
                {!models.length && <option value="mock-chat">mock-chat</option>}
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
              <button className="btn primary" onClick={send} disabled={loading}><Send /> {loading ? '请求中…' : '发送请求'}</button>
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
      ) : (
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
      )}
    </>
  );
}
