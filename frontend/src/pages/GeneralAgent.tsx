import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Play, Plus } from 'lucide-react';
import { apiText, get, post } from '../api/client';
import { useTaskPolling } from '../api/useTask';
import type { Agent, AgentTask } from '../api/types';
import { Badge, Card, StateView, formatNumber, useToast } from '../components/ui';

const CAPABILITIES = ['模型推理', 'MCP 工具', 'Skill 技能', '数据检索', '报告生成'];
const PHASE_LABELS: Record<string, string> = { Plan: '规划', Tool: '工具调用', Reflect: '观察与反思', Report: '生成报告' };

export function GeneralAgentPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const agents = useQuery({ queryKey: ['agents'], queryFn: () => get<Agent[]>('/api/v1/agents') });
  const general = (agents.data || []).filter((a) => a.type === 'general');
  const [agentId, setAgentId] = useState('');
  const [input, setInput] = useState('分析上季度各业务线的销售与毛利表现，识别异常波动，并生成一份含改进建议的经营分析报告。');
  const [taskId, setTaskId] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [reportMd, setReportMd] = useState<string | null>(null);
  const { task, error } = useTaskPolling(taskId);

  const selected = agentId || general[0]?.id || '';

  async function startTask() {
    if (!selected || !input.trim()) {
      toast('请选择 Agent 并填写任务输入', 'error');
      return;
    }
    setSubmitting(true);
    setReportMd(null);
    try {
      const res = await post<{ id: string }>('/api/v1/agents/tasks', { agent_id: selected, input_text: input.trim() });
      setTaskId(res.id);
      toast('任务已提交，开始自主分析', 'success');
      qc.invalidateQueries({ queryKey: ['stats'] });
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally {
      setSubmitting(false);
    }
  }

  async function loadReport(t: AgentTask) {
    try {
      const md = await apiText(`/api/v1/audit/tasks/${t.id}/report`);
      setReportMd(md);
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
          <h1 className="page-title">通用 Agent · 一句话生成报告</h1>
          <p className="page-desc">自主规划 → 多轮工具与思考 → 生成结构化报告，全过程写入任务审计</p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => { setTaskId(null); setReportMd(null); setInput(''); }}><Plus /> 新建任务</button>
        </div>
      </div>

      <div className="grid grid-side">
        <Card title="任务输入" sub="选择通用 Agent 并描述分析目标">
          <div className="form-field">
            <label>执行 Agent</label>
            <select className="select" value={selected} onChange={(e) => setAgentId(e.target.value)}>
              {general.map((a) => <option key={a.id} value={a.id}>{a.name} · {a.model_name}</option>)}
              {!general.length && <option value="">暂无通用 Agent</option>}
            </select>
          </div>
          <div className="form-field">
            <label>目标描述</label>
            <textarea className="textarea" style={{ minHeight: 120 }} value={input} onChange={(e) => setInput(e.target.value)} />
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
            {CAPABILITIES.map((c) => <span key={c} className="badge brand">{c}</span>)}
          </div>
          <button className="btn primary" onClick={startTask} disabled={submitting}><Play /> {submitting ? '提交中…' : '开始自主分析'}</button>
        </Card>

        <Card title="执行过程" sub={task ? `任务 ${task.id.slice(0, 8)} · ${task.status}` : '提交任务后展示实时步骤轨迹'}>
          <StateView loading={!task && submitting} error={error} empty={!task} emptyText="等待任务开始">
            {task && (
              <>
                <div style={{ marginBottom: 14, display: 'flex', gap: 10, alignItems: 'center' }}>
                  <Badge status={task.status} />
                  <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    {formatNumber(task.tokens)} tok · {task.latency_ms} ms
                  </span>
                </div>
                {(task.steps || []).map((s) => (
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
              </>
            )}
          </StateView>
        </Card>
      </div>

      {task && task.status === 'succeeded' && (
        <div style={{ marginTop: 16 }}>
          <Card
            title="结果文档"
            sub="已归档至任务审计，支持在线预览与 Markdown 下载"
            actions={
              <>
                <button className="btn sm" onClick={() => loadReport(task)}>在线预览</button>
                <button className="btn sm primary" onClick={() => download(task)}><Download /> 下载报告</button>
              </>
            }
          >
            {reportMd ? <div className="report-md">{reportMd}</div> : <div className="state-box">点击「在线预览」查看完整报告，或点击「下载报告」保存 Markdown 文档</div>}
          </Card>
        </div>
      )}
      {task && task.status === 'failed' && (
        <div className="alert error" style={{ marginTop: 16 }}>任务执行失败：{task.error_message || '未知错误'}</div>
      )}
    </>
  );
}
