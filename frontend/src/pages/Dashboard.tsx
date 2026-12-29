import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, RefreshCw } from 'lucide-react';
import { get } from '../api/client';
import type { AgentTask, CallLog, StatsOverview } from '../api/types';
import { RequestTrendChart, ShareBars } from '../components/Charts';
import { Badge, Card, KpiCard, StateView, formatCompact, formatMoney, formatNumber, formatTime } from '../components/ui';

export function DashboardPage() {
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [range, setRange] = useState('近 30 天');
  const stats = useQuery({ queryKey: ['stats'], queryFn: () => get<StatsOverview>('/api/v1/stats/overview'), refetchInterval: autoRefresh ? 5000 : false });
  const logs = useQuery({ queryKey: ['gateway-logs'], queryFn: () => get<CallLog[]>('/api/v1/gateway/logs?limit=100'), refetchInterval: autoRefresh ? 5000 : false });
  const tasks = useQuery({ queryKey: ['audit-tasks'], queryFn: () => get<AgentTask[]>('/api/v1/audit/tasks?limit=10'), refetchInterval: autoRefresh ? 5000 : false });

  const points = useMemo(() => {
    const buckets = new Map<string, { requests: number; tokens: number }>();
    for (const l of logs.data || []) {
      const d = new Date(l.created_at);
      const key = Number.isNaN(d.getTime()) ? '—' : `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:00`;
      const cur = buckets.get(key) || { requests: 0, tokens: 0 };
      cur.requests += 1;
      cur.tokens += l.total_tokens;
      buckets.set(key, cur);
    }
    return [...buckets.entries()]
      .sort((a, b) => a[0].localeCompare(b[0]))
      .slice(-12)
      .map(([label, v]) => ({ label, ...v }));
  }, [logs.data]);

  const k = stats.data?.kpis;
  const share = (stats.data?.model_share || []).map((m) => ({ name: m.model_name, value: m.requests, share: m.share }));

  function exportCsv() {
    const rows = [
      ['request_id', 'model', 'tokens', 'cost_cny', 'latency_ms', 'status', 'created_at'],
      ...(logs.data || []).map((l) => [l.request_id, l.model_name, String(l.total_tokens), String(l.cost_cny), String(l.latency_ms), l.status, l.created_at]),
    ];
    const csv = '\uFEFF' + rows.map((r) => r.join(',')).join('\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'aipostway-gateway-stats.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">平台概览</h1>
          <p className="page-desc">模型调用、Token 消耗、成本与 Agent 任务实时统计</p>
        </div>
        <div className="head-actions">
          <select className="select" value={range} onChange={(e) => setRange(e.target.value)}>
            <option>近 30 天</option>
            <option>近 7 天</option>
            <option>全部</option>
          </select>
          <button className="btn" onClick={() => { stats.refetch(); logs.refetch(); tasks.refetch(); }}>
            <RefreshCw /> 刷新
          </button>
          <button className={`btn ${autoRefresh ? 'primary' : ''}`} onClick={() => setAutoRefresh(!autoRefresh)}>
            自动刷新 {autoRefresh ? '已开启' : '已关闭'}
          </button>
          <button className="btn" onClick={exportCsv}><Download /> 导出报表</button>
        </div>
      </div>

      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <KpiCard label="累计请求数" value={formatNumber(k?.requests)} delta="网关统一计量" />
        <KpiCard label="累计 Token 消耗" value={formatCompact(k?.tokens)} delta="含 Prompt 与 Completion" />
        <KpiCard label="估算成本 (¥)" value={formatMoney(k?.cost_cny)} delta="按模型单价估算" />
        <KpiCard label="Agent 任务 / 成功率" value={`${k?.agent_tasks ?? 0} / ${(k?.agent_success_rate ?? 0).toFixed(0)}%`} delta={`平均延迟 ${Math.round(k?.avg_latency_ms ?? 0)} ms`} />
      </div>

      <div className="grid grid-side" style={{ marginBottom: 16 }}>
        <Card title="请求量与 Token 趋势" sub="基于最近调用日志按时间分桶（蓝色柱：请求数；绿色线：Token）">
          <StateView loading={logs.isLoading} error={logs.error}>
            <RequestTrendChart points={points} />
          </StateView>
        </Card>
        <Card title="模型调用占比" sub="按请求数统计">
          <StateView loading={stats.isLoading} error={stats.error}>
            <ShareBars items={share} />
          </StateView>
        </Card>
      </div>

      <div className="grid grid-2" style={{ marginBottom: 16 }}>
        <Card title="应用统计" sub="按应用维度的请求量、Token 与平均延迟">
          <StateView loading={stats.isLoading} error={stats.error} empty={!stats.data?.app_stats.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>应用</th><th>请求数</th><th>Token 消耗</th><th>平均延迟</th><th>状态</th></tr></thead>
                <tbody>
                  {(stats.data?.app_stats || []).map((a) => (
                    <tr key={a.app_id}>
                      <td><span className="mono">{a.app_id}</span></td>
                      <td>{formatNumber(a.requests)}</td>
                      <td>{formatCompact(a.tokens)}</td>
                      <td>{Math.round(a.avg_latency_ms)} ms</td>
                      <td><Badge status="active" text="正常" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
        <Card title="最新 Agent 任务" sub="最近执行的通用与自定义 Agent 任务">
          <StateView loading={tasks.isLoading} error={tasks.error} empty={!tasks.data?.length}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>任务</th><th>Agent</th><th>状态</th><th>Token</th><th>创建时间</th></tr></thead>
                <tbody>
                  {(tasks.data || []).slice(0, 6).map((t) => (
                    <tr key={t.id}>
                      <td className="mono">{t.id.slice(0, 8)}</td>
                      <td>{t.agent_name || t.agent_id.slice(0, 8)}</td>
                      <td><Badge status={t.status} /></td>
                      <td>{formatNumber(t.tokens)}</td>
                      <td>{formatTime(t.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </StateView>
        </Card>
      </div>

      <Card title="最近调用日志" sub="网关实时调用明细">
        <StateView loading={logs.isLoading} error={logs.error} empty={!logs.data?.length}>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Request ID</th><th>模型</th><th>Token</th><th>耗时</th><th>成本</th><th>状态</th><th>时间</th></tr></thead>
              <tbody>
                {(logs.data || []).slice(0, 8).map((l) => (
                  <tr key={l.id}>
                    <td className="mono">{l.request_id}</td>
                    <td>{l.model_name}</td>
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
    </>
  );
}
