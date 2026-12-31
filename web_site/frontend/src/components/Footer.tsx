import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Check, Github, Mail, Send } from 'lucide-react';
import { GITHUB_URL } from '../content';
import { subscribeEmail } from '../api';
import { Logo } from './Logo';

const PRODUCT_LINKS = [
  { label: 'DataAgent', to: '/product/dataagent' },
  { label: '通用 Agent', to: '/product/agent' },
  { label: '模型网关', to: '/product/gateway' },
  { label: '版本与价格', to: '/pricing' },
];

export function Footer() {
  const [email, setEmail] = useState('');
  const [state, setState] = useState<'idle' | 'loading' | 'done' | 'error'>('idle');
  const [msg, setMsg] = useState('');

  async function onSubscribe(e: React.FormEvent) {
    e.preventDefault();
    if (!email.trim()) {
      setState('error');
      setMsg('请输入邮箱地址');
      return;
    }
    setState('loading');
    try {
      const message = await subscribeEmail(email.trim());
      setState('done');
      setMsg(message);
      setEmail('');
    } catch (err) {
      setState('error');
      setMsg((err as Error).message);
    }
  }

  return (
    <footer className="footer">
      <div className="container">
        <div className="footer-top">
          <div className="footer-brand">
            <Logo />
            <p className="footer-tagline">
              让企业数据变成会思考的 Agent。
              <br />
              数据分析 DataAgent × 通用 Agent，一个平台管好模型、数据与工具。
            </p>
            <div className="footer-badges">
              <span className="mini-badge">Open Source</span>
              <span className="mini-badge">Apache-2.0</span>
              <span className="mini-badge">Private Deployment</span>
            </div>
          </div>

          <div className="footer-cols">
            <div className="footer-col">
              <div className="footer-col-title">产品</div>
              {PRODUCT_LINKS.map((l) => (
                <Link key={l.to} to={l.to} className="footer-link">
                  {l.label}
                </Link>
              ))}
            </div>
            <div className="footer-col">
              <div className="footer-col-title">资源</div>
              <a className="footer-link" href={GITHUB_URL} target="_blank" rel="noreferrer">
                GitHub 源码
              </a>
              <a className="footer-link" href={`${GITHUB_URL}#readme`} target="_blank" rel="noreferrer">
                部署文档
              </a>
              <a className="footer-link" href={`${GITHUB_URL}/blob/main/docs/ARCHITECTURE.md`} target="_blank" rel="noreferrer">
                技术架构
              </a>
              <a className="footer-link" href={`${GITHUB_URL}/blob/main/docs/PRD.md`} target="_blank" rel="noreferrer">
                产品说明
              </a>
            </div>
            <div className="footer-col">
              <div className="footer-col-title">联系</div>
              <Link to="/contact" className="footer-link">
                预约演示
              </Link>
              <a className="footer-link" href="mailto:contact@aipostway.com">
                <Mail size={13} /> contact@aipostway.com
              </a>
              <a className="footer-link" href={GITHUB_URL} target="_blank" rel="noreferrer">
                <Github size={13} /> 提交 Issue
              </a>
            </div>
          </div>

          <div className="footer-sub">
            <div className="footer-col-title">订阅产品动态</div>
            <p>版本发布、能力更新与最佳实践，每月不超过两封邮件。</p>
            <form className="sub-form" onSubmit={onSubscribe}>
              <input
                type="email"
                className="input"
                placeholder="name@company.com"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (state !== 'loading') setState('idle');
                }}
                aria-label="邮箱地址"
              />
              <button type="submit" className="btn btn-primary btn-sm" disabled={state === 'loading'}>
                {state === 'done' ? <Check size={15} /> : <Send size={14} />}
                {state === 'loading' ? '提交中' : state === 'done' ? '已订阅' : '订阅'}
              </button>
            </form>
            {msg && <div className={`sub-msg ${state === 'error' ? 'is-error' : ''}`}>{msg}</div>}
          </div>
        </div>

        <div className="footer-bottom">
          <span>© 2026 AIPostway Contributors · Licensed under Apache-2.0</span>
          <span className="footer-bottom-right">
            <a href={GITHUB_URL} target="_blank" rel="noreferrer">
              GitHub <ArrowRight size={13} />
            </a>
            <span className="footer-sep">·</span>
            <span>Built with FastAPI · MySQL · React</span>
          </span>
        </div>
      </div>
    </footer>
  );
}
