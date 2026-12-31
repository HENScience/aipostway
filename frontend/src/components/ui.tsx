import React, { createContext, useCallback, useContext, useState } from 'react';
import { AlertCircle, CheckCircle2, Inbox, Loader2, X } from 'lucide-react';
import { ApiError } from '../api/client';

export function Card({
  title,
  sub,
  actions,
  children,
  className = '',
  style,
}: {
  title?: string;
  sub?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  style?: React.CSSProperties;
}) {
  return (
    <div className={`card ${className}`} style={style}>
      {(title || actions) && (
        <div className="card-head">
          <div>
            {title && <h3 className="card-title">{title}</h3>}
            {sub && <p className="card-sub">{sub}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </div>
  );
}

const STATUS_LABELS: Record<string, { label: string; cls: string }> = {
  active: { label: '正常', cls: 'success' },
  online: { label: '在线', cls: 'success' },
  succeeded: { label: '成功', cls: 'success' },
  success: { label: '成功', cls: 'success' },
  enabled: { label: '启用', cls: 'success' },
  cooling: { label: '冷却中', cls: 'warning' },
  warning: { label: '告警', cls: 'warning' },
  queued: { label: '排队中', cls: 'warning' },
  running: { label: '运行中', cls: 'warning' },
  uploaded: { label: '已上传 · 待解析', cls: 'warning' },
  disabled: { label: '禁用', cls: 'danger' },
  offline: { label: '离线', cls: 'danger' },
  failed: { label: '失败', cls: 'danger' },
  revoked: { label: '已吊销', cls: 'danger' },
  error: { label: '异常', cls: 'danger' },
};

export function Badge({ status, text }: { status?: string; text?: string }) {
  const s = (status || '').toLowerCase();
  const mapped = STATUS_LABELS[s];
  const label = text || mapped?.label || status || '未知';
  const cls = mapped?.cls || '';
  return <span className={`badge ${cls}`}><span className="dot" />{label}</span>;
}

export function KpiCard({
  label,
  value,
  delta,
  deltaType = 'up',
}: {
  label: string;
  value: string;
  delta?: string;
  deltaType?: 'up' | 'down';
}) {
  return (
    <div className="card">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {delta && <div className={`kpi-delta ${deltaType}`}>{delta}</div>}
    </div>
  );
}

export function StateView({
  loading,
  error,
  empty,
  emptyText = '暂无数据',
  children,
}: {
  loading?: boolean;
  error?: unknown;
  empty?: boolean;
  emptyText?: string;
  children?: React.ReactNode;
}) {
  if (loading) {
    return (
      <div className="state-box">
        <Loader2 size={22} style={{ animation: 'spin 1s linear infinite', marginBottom: 8 }} />
        <div>加载中…</div>
        <style>{'@keyframes spin{to{transform:rotate(360deg)}}'}</style>
      </div>
    );
  }
  if (error) {
    const msg = error instanceof ApiError ? error.message : error instanceof Error ? error.message : '加载失败';
    return (
      <div className="alert error">
        <AlertCircle size={15} style={{ verticalAlign: '-2px', marginRight: 6 }} />
        {msg}
      </div>
    );
  }
  if (empty) {
    return (
      <div className="state-box">
        <Inbox size={22} style={{ marginBottom: 8, opacity: 0.5 }} />
        <div className="title">{emptyText}</div>
      </div>
    );
  }
  return <>{children}</>;
}

export function Modal({
  title,
  onClose,
  children,
  footer,
  wide = false,
  className = '',
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  footer?: React.ReactNode;
  wide?: boolean;
  className?: string;
}) {
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'wide' : ''} ${className}`}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 className="modal-title">{title}</h3>
          <button className="btn ghost sm" onClick={onClose} aria-label="关闭"><X size={16} /></button>
        </div>
        {children}
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
    </div>
  );
}

type Toast = { id: number; message: string; kind: 'info' | 'success' | 'error' };
const ToastCtx = createContext<(message: string, kind?: Toast['kind']) => void>(() => {});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((message: string, kind: Toast['kind'] = 'info') => {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, kind }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 3600);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toast-stack">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`}>
            {t.kind === 'success' && <CheckCircle2 size={14} style={{ verticalAlign: '-2px', marginRight: 6 }} />}
            {t.message}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);

export function formatNumber(n: number | undefined | null) {
  if (n === undefined || n === null) return '0';
  return n.toLocaleString('zh-CN');
}

export function formatCompact(n: number | undefined | null) {
  if (!n) return '0';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

export function formatMoney(n: number | undefined | null) {
  return `¥ ${(n || 0).toFixed(4)}`;
}

export function formatTime(iso: string | null | undefined) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('zh-CN', { hour12: false, month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}
