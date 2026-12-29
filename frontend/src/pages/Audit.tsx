import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, RefreshCw } from 'lucide-react';
import { apiText, get } from '../api/client';
import type { AgentTask } from '../api/types';
import { Badge, Card, StateView, formatNumber, formatTime, useToast } from '../components/ui';

const PHASE_LABELS: Record<string, string> = { Plan: '规划', Tool: '工具调用', Reflect: '观察与反思', Report: '生成报告' };

export function AuditPage() {
  const toast = useToast();
  const [status, setStatus] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reportMd, setReportMd] = useState<string | null>(null);
  const tasks = useQuery({
    queryKey: ['audit-tasks', status],
    queryFn: () => get<AgentTask[]>(`/api/v1/audit/tasks?limit=50${status ? `&status=${status}` : ''}`),
  });
  const detail = useQuery({
    queryKey: ['audit-task', selectedId],
    queryFn: () => get<AgentTask>(`/api/v1/audit/tasks/${selectedId}`),
    enabled: Boolean(selectedId),
  });

  const list = tasks.data || [];
  const active = detail.data;

  async function preview(t: AgentTask) {
    try {
      setReportMd(await apiText(`/api/v1/audit/tasks/${t.id}/report`));
    } catch (e) {
      toast((e as Error).message, 'error');
    }
  }

  function download(t: AgentTask) {
    const blob = new Blob([reportMd || t.output_text || ''], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${t.id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Agent 任务审计与回放</h1>
          <p className="page-desc">查看历史任务执行步骤、Token 与耗时，在线预览并下载结果文档</p>
        </div>
        <div className="head-actions">
          <select className="select" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">全部状态</option>
            <option value="queued">排队中</option>
            <option value="running">运行中</option>
            <option value="succeeded">成功</option>
            <option value="failed">失败</option>
          </select>
          <button className="btn" onClick={() => { tasks.refetch(); if (selectedId) detail.refetch(); }}><RefreshCw /> 刷新</button>
        </div>
      </div>

      <Card title="历史任务" sub="仅追加审计记录，不可篡改">
        <StateView loading={tasks.isLoading} error={tasks.error} empty={!list.length} emptyText="暂无任务记录">
          <div className="table-wrap">
            <table>
              <thead><tr><th>任务 ID</th><th>Agent</th><th>状态</th><th>输入摘要</th><th>Token</th><th>耗时</th><th>创建时间</th><th>操作</th></tr></thead>
              <tbody>
                {list.map((t) => (
                  <tr key={t.id}>
                    <td className="mono">{t.id.slice(0, 8)}</td>
                    <td>{t.agent_name || t.agent_id.slice(0, 8)}</td>
                    <td><Badge status={t.status} /></td>
                    <td style={{ maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t.input_text}</td>
                    <td>{formatNumber(t.tokens)}</td>
                    <td>{t.latency_ms} ms</td>
                    <td>{formatTime(t.created_at)}</td>
                    <td><button className={`btn sm ${selectedId === t.id ? 'primary' : ''}`} onClick={() => { setSelectedId(t.id); setReportMd(null); }}>回放</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </StateView>
      </Card>

      {active && (
        <div style={{ marginTop: 16 }}>
          <Card
            title={`执行过程回放 · ${active.id.slice(0, 8)}`}
            sub={active.input_text}
            actions={
              active.status === 'succeeded' ? (
                <div className="inline-controls">
                  <button className="btn sm" onClick={() => preview(active)}>在线预览</button>
                  <button className="btn sm primary" onClick={() => download(active)}><Download /> 下载报告</button>
                </div>
              ) : undefined
            }
          >
            <div style={{ marginBottom: 14, display: 'flex', gap: 12, alignItems: 'center' }}>
              <Badge status={active.status} />
              <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{formatNumber(active.tokens)} tok · {active.latency_ms} ms</span>
              {active.error_message && <span className="badge danger">{active.error_message}</span>}
            </div>
            <StateView loading={detail.isLoading} error={detail.error} empty={!active.steps?.length} emptyText="暂无步骤轨迹">
              {(active.steps || []).map((s) => (
                <div className="step-card" key={s.id}>
                  <div className="step-top">
                    <span className="step-no">{String(s.step_no).padStart(2, '0')}</span>
                    <strong>{PHASE_LABELS[s.phase] || s.phase}</strong>
                    <span className="step-action">{s.action}</span>
                    <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--text-secondary)' }}>{s.tokens} tok · {s.latency_ms} ms</span>
                  </div>
                  <div className="step-body">{s.thought}</div>
                  <div className="step-body" style={{ marginTop: 4 }}>{s.observation}</div>
                </div>
              ))}
            </StateView>
            {reportMd && <div className="report-md" style={{ marginTop: 14 }}>{reportMd}</div>}
          </Card>
        </div>
      )}
    </>
  );
}
