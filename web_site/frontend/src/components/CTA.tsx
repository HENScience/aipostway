import { Link } from 'react-router-dom';
import { ArrowRight, Github } from 'lucide-react';
import { GITHUB_URL } from '../content';

interface CTAProps {
  eyebrow?: string;
  title: string;
  desc?: string;
  primaryLabel?: string;
  primaryTo?: string;
  secondaryLabel?: string;
  secondaryHref?: string;
}

export function CTA({
  eyebrow = 'GET STARTED',
  title,
  desc,
  primaryLabel = '预约演示',
  primaryTo = '/contact',
  secondaryLabel = '查看 GitHub 源码',
  secondaryHref = GITHUB_URL,
}: CTAProps) {
  return (
    <section className="section cta-section">
      <div className="container">
        <div className="cta-panel">
          <div className="cta-grid" aria-hidden="true" />
          <div className="cta-glow cta-glow-a" aria-hidden="true" />
          <div className="cta-glow cta-glow-b" aria-hidden="true" />
          <div className="cta-inner">
            <div className="eyebrow eyebrow-center">
              <span className="eyebrow-dash" />
              {eyebrow}
            </div>
            <h2 className="cta-title">{title}</h2>
            {desc && <p className="cta-desc">{desc}</p>}
            <div className="cta-actions">
              <Link to={primaryTo} className="btn btn-white btn-lg">
                {primaryLabel} <ArrowRight size={17} />
              </Link>
              <a href={secondaryHref} target="_blank" rel="noreferrer" className="btn btn-ghost btn-lg">
                <Github size={17} /> {secondaryLabel}
              </a>
            </div>
            <div className="cta-note">开源免费 · Docker Compose 一键私有化部署 · 数据不出企业内网</div>
          </div>
        </div>
      </div>
    </section>
  );
}
