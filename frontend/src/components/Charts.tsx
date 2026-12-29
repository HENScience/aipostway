/** 基于真实调用日志按时间桶聚合的请求量柱状图 */
export function RequestTrendChart({ points }: { points: Array<{ label: string; requests: number; tokens: number }> }) {
  if (!points.length) {
    return <div className="state-box">暂无调用记录，发起一次模型调用后此处将展示趋势</div>;
  }
  const maxReq = Math.max(...points.map((p) => p.requests), 1);
  const maxTok = Math.max(...points.map((p) => p.tokens), 1);
  const width = 720;
  const height = 210;
  const pad = { top: 16, right: 42, bottom: 30, left: 42 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const step = plotW / points.length;
  const barW = Math.min(30, step * 0.5);

  const barY = (v: number) => pad.top + plotH - (v / maxReq) * plotH;
  const line = points
    .map((p, i) => {
      const x = pad.left + i * step + step / 2;
      const y = pad.top + plotH - (p.tokens / maxTok) * plotH;
      return `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(' ');

  return (
    <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: 'auto' }} role="img" aria-label="请求量与 Token 趋势">
      {[0, 0.25, 0.5, 0.75, 1].map((r) => {
        const y = pad.top + plotH * (1 - r);
        return (
          <g key={r}>
            <line x1={pad.left} y1={y} x2={width - pad.right} y2={y} stroke="#E5E8F0" strokeDasharray="3 4" />
            <text x={pad.left - 8} y={y + 4} textAnchor="end" fontSize="10" fill="#63738C">
              {Math.round(maxReq * r)}
            </text>
            <text x={width - pad.right + 8} y={y + 4} fontSize="10" fill="#63738C">
              {Math.round(maxTok * r)}
            </text>
          </g>
        );
      })}
      {points.map((p, i) => {
        const x = pad.left + i * step + (step - barW) / 2;
        const y = barY(p.requests);
        return (
          <g key={p.label}>
            <rect x={x} y={y} width={barW} height={pad.top + plotH - y} rx="4" fill="#2663EB" opacity="0.85" />
            <text x={pad.left + i * step + step / 2} y={height - 8} textAnchor="middle" fontSize="10" fill="#63738C">
              {p.label}
            </text>
          </g>
        );
      })}
      <path d={line} fill="none" stroke="#0FBA82" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      {points.map((p, i) => {
        const x = pad.left + i * step + step / 2;
        const y = pad.top + plotH - (p.tokens / maxTok) * plotH;
        return <circle key={p.label} cx={x} cy={y} r="3.2" fill="#0FBA82" />;
      })}
    </svg>
  );
}

export function ShareBars({ items }: { items: Array<{ name: string; value: number; share: number }> }) {
  if (!items.length) return <div className="state-box">暂无模型调用数据</div>;
  const colors = ['#2663EB', '#6D9BFF', '#0FBA82', '#F59E0A', '#8B7CF6'];
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {items.slice(0, 6).map((it, i) => (
        <div key={it.name}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 5 }}>
            <span style={{ fontWeight: 600 }}>{it.name}</span>
            <span style={{ color: 'var(--text-secondary)' }}>{it.share.toFixed(1)}%</span>
          </div>
          <div style={{ height: 8, borderRadius: 999, background: '#F1F3F9', overflow: 'hidden' }}>
            <div style={{ width: `${Math.max(it.share, 2)}%`, height: '100%', borderRadius: 999, background: colors[i % colors.length] }} />
          </div>
        </div>
      ))}
    </div>
  );
}
