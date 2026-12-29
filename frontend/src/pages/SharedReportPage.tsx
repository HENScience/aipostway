import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy, FileText, Lock, Share2 } from 'lucide-react';
import { get } from '../api/client';
import type { SharedReport } from '../api/types';
import { StateView, formatNumber, formatTime, useToast } from '../components/ui';
import { useQuery } from '@tanstack/react-query';

export function SharedReportPage() {
  const { token = '' } = useParams();
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const report = useQuery({
    queryKey: ['shared-report', token],
    queryFn: () => get<SharedReport>(`/api/v1/share/${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    retry: false,
  });

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      toast('链接已复制', 'success');
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast('复制失败，请手动复制地址栏链接', 'error');
    }
  }

  const data = report.data;
  return (
    <div className="share-page">
      <header className="share-topbar">
        <div className="share-brand">
          <div className="brand-mark">A</div>
          <div>
            <strong>AIPostway</strong>
            <span className="share-brand-sub">企业 AI 大模型网关与 Agent 平台</span>
          </div>
        </div>
        <div className="share-actions">
          <span className="badge brand"><Lock size={11} /> 公开只读分享</span>
          <button className="btn sm" onClick={() => void copyLink()}>
            {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? '已复制' : '复制链接'}
          </button>
          <Link to="/login" className="btn sm ghost">登录平台</Link>
        </div>
      </header>
      <main className="share-main">
        <StateView loading={report.isLoading} error={report.error} empty={!data} emptyText="分享链接不存在或已失效">
          {data && (
            <div className="card share-card">
              <div className="share-card-head">
                <div className="share-card-icon"><FileText size={20} /></div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <h1 className="page-title">Agent 分析报告</h1>
                  <p className="page-desc">
                    由「{data.agent_name || 'Agent'}」生成 · {formatNumber(data.tokens)} tok ·
                    创建于 {formatTime(data.created_at)} · 链接有效期至 {formatTime(data.expires_at)}
                  </p>
                </div>
                <Share2 size={18} style={{ color: 'var(--brand)' }} />
              </div>
              <div className="share-prompt">任务输入：{data.input_text}</div>
              <div className="report-md"><ReactMarkdown remarkPlugins={[remarkGfm]}>{data.markdown}</ReactMarkdown></div>
            </div>
          )}
        </StateView>
      </main>
    </div>
  );
}
