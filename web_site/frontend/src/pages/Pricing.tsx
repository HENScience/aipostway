import { Fragment } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, Github, Minus } from 'lucide-react';
import { CTA } from '../components/CTA';
import { FAQ } from '../components/FAQ';
import { Reveal } from '../components/Reveal';
import { SectionHead } from '../components/SectionHead';
import { COMPARE_ROWS, GITHUB_URL, PRICING_FAQS } from '../content';
import { usePlans } from '../usePlans';

function Mark({ value }: { value: string }) {
  if (value === '✓') {
    return (
      <span className="cmp-yes">
        <Check size={15} />
      </span>
    );
  }
  if (value === '—') {
    return <Minus size={14} className="cmp-no" />;
  }
  return <span className="cmp-text">{value}</span>;
}

export function Pricing() {
  const plans = usePlans();

  return (
    <>
      <section className="page-hero">
        <div className="container page-hero-inner">
          <div className="eyebrow eyebrow-center">
            <span className="eyebrow-dash" />
            PRICING & EDITIONS
          </div>
          <h1 className="page-title">
            从开源免费开始，<span className="grad">按需升级</span>
          </h1>
          <p className="page-desc">
            开源社区版永久免费，功能完整可直接私有化部署。需要实施陪跑、企业级增强或专属支持时，选择专业版或企业版。
          </p>
          <div className="page-badges">
            <span>
              <Check size={13} /> Apache-2.0 可商用
            </span>
            <span>
              <Check size={13} /> 私有化部署
            </span>
            <span>
              <Check size={13} /> 对公合同与发票
            </span>
          </div>
        </div>
      </section>

      <section className="section section-tight">
        <div className="container">
          <div className="plans-grid">
            {plans.map((p, i) => (
              <Reveal className={`plan-card ${p.highlight ? 'is-hot' : ''}`} key={p.code} delay={i * 70}>
                {p.highlight && <div className="plan-glow" aria-hidden="true" />}
                <div className="plan-card-head">
                  <span className={`plan-badge ${p.highlight ? 'hot' : ''}`}>{p.badge}</span>
                </div>
                <h3 className="plan-name">{p.name}</h3>
                <p className="plan-tagline">{p.tagline}</p>
                <div className="plan-price">
                  <strong>{p.price}</strong>
                  <span>{p.price_unit}</span>
                </div>
                {p.cta_action === 'github' ? (
                  <a className="btn btn-ghost btn-lg plan-btn" href={GITHUB_URL} target="_blank" rel="noreferrer">
                    <Github size={17} /> {p.cta_label}
                  </a>
                ) : (
                  <Link
                    to={`/contact?plan=${p.code}`}
                    className={`btn btn-lg plan-btn ${p.highlight ? 'btn-primary' : 'btn-ghost'}`}
                  >
                    {p.cta_label} <ArrowRight size={16} />
                  </Link>
                )}
                <ul className="plan-features">
                  {p.features.map((f) => (
                    <li key={f}>
                      <span className="plan-check">
                        <Check size={12} strokeWidth={3} />
                      </span>
                      {f}
                    </li>
                  ))}
                </ul>
              </Reveal>
            ))}
          </div>
          <p className="pricing-note">
            以上为参考价格，最终以合同为准；教育、非营利与早期创业团队可联系我们申请特别支持。
          </p>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="COMPARE"
              title="版本能力对比"
              desc="核心功能全部开源；差异主要在实施服务、支持 SLA 与企业级增强。"
            />
          </Reveal>
          <Reveal delay={80}>
            <div className="compare-wrap">
              <table className="compare-table">
                <thead>
                  <tr>
                    <th>能力</th>
                    <th>开源社区版</th>
                    <th className="hot-col">专业版</th>
                    <th>企业版</th>
                  </tr>
                </thead>
                <tbody>
                  {COMPARE_ROWS.map((group) => (
                    <Fragment key={group.group}>
                      <tr className="cmp-group">
                        <td colSpan={4}>{group.group}</td>
                      </tr>
                      {group.items.map((row) => (
                        <tr key={row.label}>
                          <td>{row.label}</td>
                          <td>
                            <Mark value={row.community} />
                          </td>
                          <td className="hot-col">
                            <Mark value={row.pro} />
                          </td>
                          <td>
                            <Mark value={row.enterprise} />
                          </td>
                        </tr>
                      ))}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </Reveal>
        </div>
      </section>

      <section className="section">
        <div className="container faq-container">
          <Reveal>
            <SectionHead eyebrow="PRICING FAQ" title="关于版本与采购" />
          </Reveal>
          <Reveal delay={60}>
            <FAQ items={PRICING_FAQS} />
          </Reveal>
        </div>
      </section>

      <CTA
        eyebrow="NEXT STEP"
        title="还不确定选哪个版本？"
        desc="先聊 30 分钟，我们根据你的数据源、部署环境与团队规模给建议，不合适也会直说。"
        primaryLabel="联系我们"
      />
    </>
  );
}
