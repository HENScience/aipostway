import { useEffect, useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { ArrowRight, BookOpen, ChevronDown, Database, Github, Menu, Network, Sparkles, X } from 'lucide-react';
import { GITHUB_URL } from '../content';
import { Logo } from './Logo';

const PRODUCTS = [
  {
    to: '/product/dataagent',
    icon: Database,
    title: '数据分析 DataAgent',
    desc: '对话即取数，语义 SQL 到真实查询全程可核对',
    tag: 'DataAgent',
  },
  {
    to: '/product/agent',
    icon: Sparkles,
    title: '通用 Agent',
    desc: '自主规划、调用真实工具，在沙箱中交付报告',
    tag: 'General',
  },
  {
    to: '/product/gateway',
    icon: Network,
    title: '模型网关与扩展',
    desc: '多厂商统一接入、MCP & Skill、知识库与权限',
    tag: 'Gateway',
  },
];

export function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [productOpen, setProductOpen] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    setProductOpen(false);
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    document.body.style.overflow = mobileOpen ? 'hidden' : '';
    return () => {
      document.body.style.overflow = '';
    };
  }, [mobileOpen]);

  const isProductActive = location.pathname.startsWith('/product/');

  return (
    <>
      <header className={`nav ${scrolled ? 'is-scrolled' : ''}`}>
        <div className="nav-inner">
          <Logo />

          <nav className="nav-links" aria-label="主导航">
            <div
              className="nav-item has-menu"
              onMouseEnter={() => setProductOpen(true)}
              onMouseLeave={() => setProductOpen(false)}
            >
              <button
                type="button"
                className={`nav-link ${isProductActive || productOpen ? 'is-active' : ''}`}
                onClick={() => setProductOpen((v) => !v)}
                aria-expanded={productOpen}
              >
                产品 <ChevronDown size={14} className={`chev ${productOpen ? 'open' : ''}`} />
              </button>
              <div className={`mega ${productOpen ? 'open' : ''}`} role="menu">
                <div className="mega-panel">
                  <div className="mega-list">
                    {PRODUCTS.map((item) => (
                      <Link key={item.to} to={item.to} className="mega-item" role="menuitem">
                        <span className="mega-icon">
                          <item.icon size={18} />
                        </span>
                        <span className="mega-text">
                          <span className="mega-title">
                            {item.title}
                            <em>{item.tag}</em>
                          </span>
                          <span className="mega-desc">{item.desc}</span>
                        </span>
                        <ArrowRight size={15} className="mega-arrow" />
                      </Link>
                    ))}
                  </div>
                  <div className="mega-side">
                    <div className="mega-side-badge">
                      <span className="pulse-dot" /> Open Source · Apache-2.0
                    </div>
                    <p className="mega-side-title">一个平台，管好模型、数据与工具</p>
                    <p className="mega-side-desc">Docker Compose 一键私有化部署，完整源码开放。</p>
                    <a className="mega-side-link" href={GITHUB_URL} target="_blank" rel="noreferrer">
                      <Github size={15} /> 查看 GitHub <ArrowRight size={14} />
                    </a>
                  </div>
                </div>
              </div>
            </div>
            <NavLink to="/pricing" className={({ isActive }) => `nav-link ${isActive ? 'is-active' : ''}`}>
              版本与价格
            </NavLink>
            <a
              className="nav-link"
              href={`${GITHUB_URL}#readme`}
              target="_blank"
              rel="noreferrer"
            >
              文档
            </a>
            <Link to="/contact" className="nav-link">
              联系我们
            </Link>
          </nav>

          <div className="nav-actions">
            <a className="icon-btn" href={GITHUB_URL} target="_blank" rel="noreferrer" aria-label="GitHub">
              <Github size={18} />
            </a>
            <Link to="/contact" className="btn btn-primary btn-sm nav-cta">
              预约演示 <ArrowRight size={15} />
            </Link>
            <button
              type="button"
              className="icon-btn menu-btn"
              onClick={() => setMobileOpen(true)}
              aria-label="打开菜单"
            >
              <Menu size={20} />
            </button>
          </div>
        </div>
        <div className="nav-progress" style={{ transform: `scaleX(${scrolled ? 1 : 0})` }} />
      </header>

      {mobileOpen && (
        <div className="mobile-menu">
          <div className="mobile-menu-head">
            <Logo />
            <button type="button" className="icon-btn" onClick={() => setMobileOpen(false)} aria-label="关闭菜单">
              <X size={20} />
            </button>
          </div>
          <div className="mobile-menu-body">
            <div className="mobile-group-label">产品</div>
            {PRODUCTS.map((item) => (
              <Link key={item.to} to={item.to} className="mobile-link">
                <item.icon size={18} />
                <span>
                  <b>{item.title}</b>
                  <small>{item.desc}</small>
                </span>
              </Link>
            ))}
            <div className="mobile-group-label">更多</div>
            <Link to="/pricing" className="mobile-link">
              <BookOpen size={18} />
              <span><b>版本与价格</b><small>开源社区版 / 专业版 / 企业版</small></span>
            </Link>
            <Link to="/contact" className="mobile-link">
              <ArrowRight size={18} />
              <span><b>预约演示</b><small>30 分钟看 DataAgent 实机演示</small></span>
            </Link>
            <a className="btn btn-primary btn-lg mobile-cta" href={GITHUB_URL} target="_blank" rel="noreferrer">
              <Github size={17} /> 查看 GitHub 源码
            </a>
          </div>
        </div>
      )}
    </>
  );
}
