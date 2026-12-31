import type { ReactNode } from 'react';

interface SectionHeadProps {
  eyebrow?: string;
  title: ReactNode;
  desc?: ReactNode;
  align?: 'left' | 'center';
  className?: string;
}

export function SectionHead({ eyebrow, title, desc, align = 'center', className = '' }: SectionHeadProps) {
  return (
    <div className={`section-head align-${align} ${className}`.trim()}>
      {eyebrow && (
        <div className="eyebrow">
          <span className="eyebrow-dash" />
          {eyebrow}
        </div>
      )}
      <h2 className="section-title">{title}</h2>
      {desc && <p className="section-desc">{desc}</p>}
    </div>
  );
}
