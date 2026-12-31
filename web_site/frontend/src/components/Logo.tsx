import { useId } from 'react';
import { Link } from 'react-router-dom';

export function Logo({ compact = false }: { compact?: boolean }) {
  const id = useId().replace(/:/g, '');
  return (
    <Link to="/" className="logo" aria-label="AIPostway 首页">
      <svg className="logo-mark" viewBox="0 0 64 64" width="30" height="30" aria-hidden="true">
        <defs>
          <linearGradient id={`lg-${id}`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#8f82ff" />
            <stop offset="0.55" stopColor="#3fe0ff" />
            <stop offset="1" stopColor="#3be8b0" />
          </linearGradient>
        </defs>
        <rect x="1" y="1" width="62" height="62" rx="17" fill="rgba(255,255,255,.04)" stroke="rgba(255,255,255,.12)" />
        <path
          d="M17 45 L32 16 L47 45"
          fill="none"
          stroke={`url(#lg-${id})`}
          strokeWidth="5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="32" cy="37" r="4.6" fill="#070810" stroke={`url(#lg-${id})`} strokeWidth="3.6" />
        <path d="M20 48 H44" stroke={`url(#lg-${id})`} strokeWidth="4" strokeLinecap="round" opacity="0.55" />
      </svg>
      {!compact && (
        <span className="logo-word">
          AIPostway<span className="logo-dot">.</span>
        </span>
      )}
    </Link>
  );
}
