import { useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Github,
  Loader2,
  Mail,
  MessageSquare,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { submitLead } from '../api';
import { GITHUB_URL } from '../content';
import { usePlans } from '../usePlans';

const ROLES = ['业务负责人', '数据 / IT 负责人', '数据分析师', '开发者 / 架构师', '其他'];

export function Contact() {
  const [params] = useSearchParams();
  const plans = usePlans();
  const initialPlan = params.get('plan') || '';

  const [form, setForm] = useState({
    name: '',
    email: '',
    company: '',
    role: ROLES[0],
    phone: '',
    plan: initialPlan,
    message: '',
  });
  const [state, setState] = useState<'idle' | 'submitting' | 'success' | 'error'>('idle');
  const [error, setError] = useState('');
  const [ticket, setTicket] = useState<number | null>(null);

  const planOptions = useMemo(() => plans.map((p) => ({ code: p.code, name: p.name })), [plans]);

  function update<K extends keyof typeof form>(key: K, value: string) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.name.trim()) return fail('请填写你的称呼');
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) return fail('请填写有效的邮箱地址');
    if (!form.company.trim()) return fail('请填写公司名称');
    setState('submitting');
    setError('');
    try {
      const res = await submitLead({
        name: form.name.trim(),
        email: form.email.trim(),
        company: form.company.trim(),
        role: form.role,
        phone: form.phone.trim(),
        plan: form.plan,
        message: form.message.trim(),
        source_page: '/contact',
      });
      setTicket(res.id);
      setState('success');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      setState('error');
      setError((err as Error).message || '提交失败，请稍后重试');
    }
  }

  function fail(message: string) {
    setState('error');
    setError(message);
  }

  function reset() {
    setForm({ name: '', email: '', company: '', role: ROLES[0], phone: '', plan: '', message: '' });
    setTicket(null);
    setState('idle');
    setError('');
  }

  return (
    <>
      <section className="page-hero contact-hero">
        <div className="container page-hero-inner">
          <div className="eyebrow eyebrow-center">
            <span className="eyebrow-dash" />
            BOOK A DEMO
          </div>
          <h1 className="page-title">
            预约一场 30 分钟的<span className="grad">实机演示</span>
          </h1>
          <p className="page-desc">
            留下联系方式，我们会带着你的场景来演示：用你的数据源跑一次 DataAgent，看真实 SQL、结果表与报告如何产生。
          </p>
        </div>
      </section>

      <section className="section section-tight">
        <div className="container contact-grid">
          <div className="contact-side">
            <div className="contact-side-card">
              <h3>
                <Sparkles size={18} /> 演示会看到什么
              </h3>
              <ul className="check-list big">
                <li>
                  <Check size={15} /> DataAgent 现场取数：从中文提问到可核对 SQL
                </li>
                <li>
                  <Check size={15} /> 接入你的数据源：文件 / 数据库直连 / Hive 离线迁移
                </li>
                <li>
                  <Check size={15} /> 通用 Agent 多步推理、工具调用与沙箱执行
                </li>
                <li>
                  <Check size={15} /> 模型网关、MCP 与权限审计配置
                </li>
                <li>
                  <Check size={15} /> 私有化部署拓扑与落地周期评估
                </li>
              </ul>
            </div>

            <div className="contact-side-card">
              <h3>
                <MessageSquare size={18} /> 其他联系渠道
              </h3>
              <a className="contact-channel" href="mailto:contact@aipostway.com">
                <Mail size={17} />
                <span>
                  <b>contact@aipostway.com</b>
                  <small>商务合作 / 私有化方案</small>
                </span>
              </a>
              <a className="contact-channel" href={GITHUB_URL} target="_blank" rel="noreferrer">
                <Github size={17} />
                <span>
                  <b>GitHub Issue</b>
                  <small>技术问题 / 功能建议</small>
                </span>
              </a>
              <div className="contact-sla">
                <ShieldCheck size={15} /> 我们会在 1 个工作日内回复；开源版问题建议直接提交 Issue。
              </div>
            </div>
          </div>

          <div className="contact-form-card">
            {state === 'success' ? (
              <div className="contact-success">
                <span className="contact-success-icon">
                  <CheckCircle2 size={34} />
                </span>
                <h2>预约已收到</h2>
                <p>
                  感谢你的信任，我们会在 1 个工作日内联系你确认演示时间。
                  {ticket && (
                    <>
                      <br />
                      <small>工单编号 #{String(ticket).padStart(4, '0')}</small>
                    </>
                  )}
                </p>
                <div className="contact-success-actions">
                  <button type="button" className="btn btn-primary" onClick={reset}>
                    再提交一份
                  </button>
                  <Link to="/" className="btn btn-ghost">
                    <ArrowLeft size={15} /> 返回首页
                  </Link>
                </div>
              </div>
            ) : (
              <form className="contact-form" onSubmit={onSubmit} noValidate>
                <div className="contact-form-head">
                  <h2>告诉我们你的场景</h2>
                  <span>带 * 为必填项</span>
                </div>
                <div className="form-grid">
                  <div className="form-field">
                    <label>
                      称呼 <i>*</i>
                    </label>
                    <input
                      className="input"
                      placeholder="如：王经理"
                      value={form.name}
                      onChange={(e) => update('name', e.target.value)}
                      maxLength={64}
                    />
                  </div>
                  <div className="form-field">
                    <label>
                      工作邮箱 <i>*</i>
                    </label>
                    <input
                      className="input"
                      type="email"
                      placeholder="name@company.com"
                      value={form.email}
                      onChange={(e) => update('email', e.target.value)}
                      maxLength={128}
                    />
                  </div>
                  <div className="form-field">
                    <label>
                      公司名称 <i>*</i>
                    </label>
                    <input
                      className="input"
                      placeholder="公司或团队名称"
                      value={form.company}
                      onChange={(e) => update('company', e.target.value)}
                      maxLength={128}
                    />
                  </div>
                  <div className="form-field">
                    <label>你的角色</label>
                    <select className="input" value={form.role} onChange={(e) => update('role', e.target.value)}>
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="form-field">
                    <label>手机号（可选）</label>
                    <input
                      className="input"
                      placeholder="方便时电话沟通"
                      value={form.phone}
                      onChange={(e) => update('phone', e.target.value)}
                      maxLength={32}
                    />
                  </div>
                  <div className="form-field">
                    <label>意向方案</label>
                    <select className="input" value={form.plan} onChange={(e) => update('plan', e.target.value)}>
                      <option value="">还不确定，希望顾问建议</option>
                      {planOptions.map((p) => (
                        <option key={p.code} value={p.code}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>
                <div className="form-field">
                  <label>想解决什么问题？（可选）</label>
                  <textarea
                    className="input textarea"
                    rows={4}
                    placeholder="例如：有 Hive 数仓和 Oracle 业务库，希望业务人员能直接问数；计划内网私有化部署……"
                    value={form.message}
                    onChange={(e) => update('message', e.target.value)}
                    maxLength={2000}
                  />
                </div>
                {state === 'error' && error && <div className="form-error">{error}</div>}
                <button type="submit" className="btn btn-primary btn-lg form-submit" disabled={state === 'submitting'}>
                  {state === 'submitting' ? (
                    <>
                      <Loader2 size={17} className="spin" /> 提交中…
                    </>
                  ) : (
                    <>
                      提交预约 <ArrowRight size={17} />
                    </>
                  )}
                </button>
                <p className="form-foot">提交即表示同意我们仅将信息用于本次业务联系，不会用于其他用途。</p>
              </form>
            )}
          </div>
        </div>
      </section>
    </>
  );
}
