import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  Bot,
  Boxes,
  Check,
  Cpu,
  Database,
  FileText,
  Github,
  Layers,
  Lock,
  Network,
  Shield,
  ShieldCheck,
  Sparkles,
  Table2,
  Users,
  Wallet,
  Zap,
} from 'lucide-react';
import { CTA } from '../components/CTA';
import { FAQ } from '../components/FAQ';
import { Reveal } from '../components/Reveal';
import { SectionHead } from '../components/SectionHead';
import { AgentOrbit, GatewayDiagram, HeroConsole } from '../components/visuals';
import { DATA_SOURCES, FAQS, GITHUB_URL, SCENARIOS } from '../content';
import { usePlans } from '../usePlans';

const SCENARIO_ICONS: Record<string, typeof BarChart3> = {
  chart: BarChart3,
  wallet: Wallet,
  boxes: Boxes,
  users: Users,
  cpu: Cpu,
  shield: Shield,
};

const TABS = [
  {
    key: 'data',
    label: '数据分析 DataAgent',
    sub: '对话即取数，结论有据可查',
    title: '让业务人员像问同事一样问数据',
    desc: '不写 SQL、不拉透视表。用中文描述问题，DataAgent 按你的业务口径生成语义 SQL，翻译为目标库方言，经只读校验后真实查询，并把 SQL 与结果表一起给你。',
    points: [
      '文件上传自动入 ClickHouse，7 类数据库只读直连，Hive 按分区离线迁移',
      '表模型 + 中文字段词典，模型理解「销售额」「口径」而不只是列名',
      '语义 SQL 与可执行 SQL 两步展示，每个数字都可核对',
      '只读闸门、表白名单、行数上限，分析不碰生产数据',
    ],
    to: '/product/dataagent',
  },
  {
    key: 'agent',
    label: '通用 Agent',
    sub: '自主规划、真实工具、交付报告',
    title: '不只回答问题，而是把事办完',
    desc: '基于 LangGraph 的「推理 ↔ 真实工具执行」循环。复杂任务自动拆解为多步，调用计算、统计、文件、知识库与 MCP 工具，在隔离沙箱中执行代码，最后交付可下载、可分享的分析报告。',
    points: [
      '自主多步推理：理解目标、规划路径、观察结果、纠偏重试',
      '真实工具集：计算器、统计分析、HTTP、文件读写、报告落盘、知识库、Skill、MCP',
      'bubblewrap / Landlock 沙箱隔离 + 降权 + 断网，安全执行代码',
      '报告 Markdown 自动归档 MinIO，在线预览、下载、分享一条龙',
    ],
    to: '/product/agent',
  },
  {
    key: 'gateway',
    label: '模型网关与扩展',
    sub: '模型、工具、知识、权限统一治理',
    title: '所有模型与工具，一个网关管好',
    desc: '多厂商 OpenAI 兼容 / Anthropic 协议统一接入，多 Key 池、权重与故障转移；MCP Server 与 Skill 管理、企业知识库、任务审计与 RBAC 权限，让平台既好用又可控。',
    points: [
      '多厂商模型目录同步、在线调试、流式 SSE、调用日志',
      '三层限流与 Token 计量，成本与延迟在仪表盘可观测',
      'MCP Server 注册、工具粒度授权；Skill 参数 schema 管理',
      'RBAC 权限点 + 资源级授权，任务轨迹可回放、可审计',
    ],
    to: '/product/gateway',
  },
] as const;

function Marquee() {
  const items = [...DATA_SOURCES, ...DATA_SOURCES];
  return (
    <section className="logo-cloud">
      <div className="container">
        <div className="cloud-label">统一接入你的数据与模型生态</div>
      </div>
      <div className="marquee" aria-hidden="true">
        <div className="marquee-track">
          {[0, 1].map((group) => (
            <div className="marquee-group" key={group}>
              {items.map((name, i) => (
                <span className="cloud-item" key={`${group}-${i}`}>
                  <span className="cloud-dot" />
                  {name}
                </span>
              ))}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

export function Home() {
  const plans = usePlans();
  const [tab, setTab] = useState<(typeof TABS)[number]['key']>('data');
  const activeTab = TABS.find((t) => t.key === tab)!;

  return (
    <>
      {/* ============ HERO ============ */}
      <section className="hero">
        <div className="container hero-grid">
          <div className="hero-copy">
            <Link to="/pricing" className="hero-pill">
              <span className="pill-tag">OPEN SOURCE</span>
              AIPostway 正式开源 · Apache-2.0
              <ArrowRight size={13} />
            </Link>
            <h1 className="hero-title">
              让企业数据
              <br />
              变成<span className="grad">会思考的 Agent</span>
            </h1>
            <p className="hero-sub">
              AIPostway 是面向企业的开源 AI 平台。<b>DataAgent</b> 对话即取数，SQL 与结果全程可核对；
              <b>通用 Agent</b> 自主规划、调用真实工具，在隔离沙箱中把分析报告交付给你。
            </p>
            <div className="hero-actions">
              <Link to="/contact" className="btn btn-primary btn-lg">
                预约演示 <ArrowRight size={17} />
              </Link>
              <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="btn btn-ghost btn-lg">
                <Github size={17} /> 查看 GitHub 源码
              </a>
            </div>
            <div className="hero-trust">
              <span>
                <Check size={14} /> 开源自部署
              </span>
              <span>
                <Check size={14} /> 数据不出内网
              </span>
              <span>
                <Check size={14} /> 真实 SQL 可核对
              </span>
            </div>
          </div>
          <div className="hero-right">
            <HeroConsole />
          </div>
        </div>
      </section>

      <Marquee />

      {/* ============ WHY / BENTO ============ */}
      <section className="section">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="WHY AIPOSTWAY"
              title={
                <>
                  不是又一个聊天框，
                  <br />
                  而是能落地的<span className="grad">企业 AI 底座</span>
                </>
              }
              desc="从数据接入、语义建模、受控查询，到多步推理、工具执行、报告交付——把企业 AI 真正落地需要的每一环都做好。"
            />
          </Reveal>

          <div className="bento-grid">
            <Reveal className="bento-card bento-span-7" delay={40}>
              <div className="bento-head">
                <span className="bento-icon">
                  <Database size={19} />
                </span>
                <span className="bento-kicker">DATA AGENT</span>
              </div>
              <h3 className="bento-title">对话即取数，每个结论都有据可查</h3>
              <p className="bento-desc">
                文件上传自动进 ClickHouse，只读直连 PostgreSQL / MySQL / Oracle / SAP HANA 等 7 类数据库，Hive 数仓按分区离线迁移。表模型与中文字段词典让模型懂你的业务口径，语义 SQL → 方言 SQL → 只读校验 → 结果表，一条链路全部透明。
              </p>
              <div className="bento-visual mini-sql">
                <div className="mini-sql-line">
                  <span className="mini-tag violet">语义 SQL</span>
                  <code>查询 区域销售额 按 季度 = Q3</code>
                </div>
                <div className="mini-sql-arrow">↓ 方言翻译 · ClickHouse</div>
                <div className="mini-sql-line">
                  <span className="mini-tag cyan">可执行 SQL</span>
                  <code>SELECT region, sum(amount) FROM dw_sales…</code>
                </div>
                <div className="mini-sql-foot">
                  <span className="mini-ok">
                    <ShieldCheck size={12} /> 只读闸门通过
                  </span>
                  <span className="mini-ok">
                    <Table2 size={12} /> 返回 2 行 · 38ms
                  </span>
                </div>
              </div>
              <Link to="/product/dataagent" className="card-link">
                了解 DataAgent <ArrowRight size={15} />
              </Link>
            </Reveal>

            <Reveal className="bento-card bento-span-5" delay={90}>
              <div className="bento-head">
                <span className="bento-icon violet">
                  <Bot size={19} />
                </span>
                <span className="bento-kicker">GENERAL AGENT</span>
              </div>
              <h3 className="bento-title">会规划、会用工具，把事办完</h3>
              <p className="bento-desc">
                不是单轮问答。LangGraph 驱动的「推理 ↔ 真实工具执行」循环，复杂任务自动拆解多步，调用真实工具并交付报告。
              </p>
              <div className="bento-visual mini-loop">
                {['理解目标', '调用工具', '观察纠偏', '交付报告'].map((step, i) => (
                  <div className="mini-loop-step" key={step}>
                    <span>0{i + 1}</span>
                    {step}
                  </div>
                ))}
              </div>
              <Link to="/product/agent" className="card-link">
                了解通用 Agent <ArrowRight size={15} />
              </Link>
            </Reveal>

            <Reveal className="bento-card bento-span-4" delay={40}>
              <div className="bento-head">
                <span className="bento-icon mint">
                  <Network size={19} />
                </span>
                <span className="bento-kicker">MODEL GATEWAY</span>
              </div>
              <h3 className="bento-title">一个网关，接入所有模型</h3>
              <p className="bento-desc">OpenAI 兼容 / Anthropic 多厂商，多 Key 池、权重路由与故障转移，用量与成本一目了然。</p>
              <div className="bento-chips">
                {['OpenAI', 'Anthropic', 'DeepSeek', '通义千问', '智谱'].map((m) => (
                  <span key={m}>{m}</span>
                ))}
              </div>
            </Reveal>

            <Reveal className="bento-card bento-span-4" delay={90}>
              <div className="bento-head">
                <span className="bento-icon amber">
                  <ShieldCheck size={19} />
                </span>
                <span className="bento-kicker">TRUSTWORTHY</span>
              </div>
              <h3 className="bento-title">不编造数据，答案可核对</h3>
              <p className="bento-desc">连接级只读 + SQL 只读闸门 + 授权表与字段白名单 + 行数上限（≤500），数字来自真实查询。</p>
              <div className="bento-checklist">
                {['仅放行单条 SELECT / WITH', '白名单校验表与字段', '附带执行 SQL 与结果表'].map((t) => (
                  <span key={t}>
                    <Check size={13} /> {t}
                  </span>
                ))}
              </div>
            </Reveal>

            <Reveal className="bento-card bento-span-4" delay={140}>
              <div className="bento-head">
                <span className="bento-icon pink">
                  <FileText size={19} />
                </span>
                <span className="bento-kicker">DELIVERABLE</span>
              </div>
              <h3 className="bento-title">报告即交付，分享一条链接</h3>
              <p className="bento-desc">分析结束自动产出结构化 Markdown 报告，归档 MinIO 对象存储，右侧直接预览、下载与分享。</p>
              <div className="bento-report-lines">
                <span style={{ width: '72%' }} />
                <span style={{ width: '100%' }} />
                <span style={{ width: '86%' }} />
                <span style={{ width: '54%' }} />
              </div>
            </Reveal>

            <Reveal className="bento-card bento-span-6" delay={40}>
              <div className="bento-head">
                <span className="bento-icon">
                  <Lock size={19} />
                </span>
                <span className="bento-kicker">SECURE BY DESIGN</span>
              </div>
              <h3 className="bento-title">像生产系统一样重视安全</h3>
              <p className="bento-desc">
                分析代码只在任务专属沙箱中执行：bubblewrap / Landlock 内核级隔离、降权用户、断网与超时熔断；数据库凭据加密存储，所有查询与工具调用留痕可审计。
              </p>
              <div className="bento-chips">
                {['沙箱隔离', '凭据加密', 'RBAC 权限', '任务审计', 'SSRF 防护'].map((m) => (
                  <span key={m}>{m}</span>
                ))}
              </div>
            </Reveal>

            <Reveal className="bento-card bento-span-6" delay={90}>
              <div className="bento-head">
                <span className="bento-icon mint">
                  <Layers size={19} />
                </span>
                <span className="bento-kicker">OPEN & PRIVATE</span>
              </div>
              <h3 className="bento-title">开源可私有化，不被任何厂商锁定</h3>
              <p className="bento-desc">
                Apache-2.0 开源，Docker Compose 一键部署 PostgreSQL、MySQL、Redis、MinIO、ClickHouse、API、Worker 与 Web 全套服务；模型厂商可随时切换，数据与调用都在你的内网。
              </p>
              <div className="bento-world">
                <span className="world-node">你的应用</span>
                <span className="world-arrow" />
                <span className="world-node hl">AIPostway · 内网部署</span>
                <span className="world-arrow" />
                <span className="world-node">任意模型</span>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      {/* ============ PRODUCT TABS ============ */}
      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="CORE PLATFORM"
              title={
                <>
                  一个平台，三块核心能力<span className="grad">协同工作</span>
                </>
              }
              desc="DataAgent、通用 Agent 与模型网关共享同一套数据模型、工具与审计，而非彼此割裂的功能拼盘。"
            />
          </Reveal>
          <Reveal delay={80}>
            <div className="product-tabs">
              <div className="pt-nav" role="tablist">
                {TABS.map((t) => (
                  <button
                    key={t.key}
                    role="tab"
                    aria-selected={tab === t.key}
                    className={`pt-tab ${tab === t.key ? 'is-active' : ''}`}
                    onClick={() => setTab(t.key)}
                  >
                    <span className="pt-tab-dot" />
                    <span>
                      <b>{t.label}</b>
                      <small>{t.sub}</small>
                    </span>
                    <ArrowRight size={16} className="pt-tab-arrow" />
                  </button>
                ))}
              </div>
              <div className="pt-panel" role="tabpanel">
                <div className="pt-panel-body" key={activeTab.key}>
                  <div className="pt-panel-copy">
                    <h3>{activeTab.title}</h3>
                    <p>{activeTab.desc}</p>
                    <ul className="pt-checks">
                      {activeTab.points.map((p) => (
                        <li key={p}>
                          <span className="pt-check">
                            <Check size={12} strokeWidth={3} />
                          </span>
                          {p}
                        </li>
                      ))}
                    </ul>
                    <Link to={activeTab.to} className="btn btn-ghost btn-sm">
                      查看详情 <ArrowRight size={15} />
                    </Link>
                  </div>
                  <div className="pt-panel-visual">
                    {activeTab.key === 'data' && (
                      <div className="tab-visual tab-visual-data">
                        <div className="tv-console">
                          <div className="tv-console-head">
                            <Sparkles size={12} /> 销售分析会话
                          </div>
                          <div className="tv-row">
                            <span className="tv-tag violet">语义 SQL</span>
                            <code>查询 区域销售额 同比 按 区域</code>
                          </div>
                          <div className="tv-row">
                            <span className="tv-tag cyan">可执行 SQL</span>
                            <code>SELECT region, sum(amount) …</code>
                          </div>
                          <div className="tv-table">
                            <div>
                              <span>华东</span>
                              <b>¥1,284 万</b>
                              <em className="pos">+12.4%</em>
                            </div>
                            <div>
                              <span>华南</span>
                              <b>¥962 万</b>
                              <em className="neg">-6.8%</em>
                            </div>
                            <div>
                              <span>华北</span>
                              <b>¥874 万</b>
                              <em className="pos">+4.1%</em>
                            </div>
                          </div>
                        </div>
                        <div className="tv-badge">
                          <ShieldCheck size={13} /> 只读 · 白名单 · 500 行上限
                        </div>
                      </div>
                    )}
                    {activeTab.key === 'agent' && (
                      <div className="tab-visual tab-visual-agent">
                        <AgentOrbit />
                      </div>
                    )}
                    {activeTab.key === 'gateway' && (
                      <div className="tab-visual tab-visual-gw">
                        <GatewayDiagram />
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </Reveal>
        </div>
      </section>

      {/* ============ METRICS ============ */}
      <section className="metrics-band">
        <div className="container">
          <div className="metrics-grid">
            {[
              { v: '8+', l: '数据源类型', s: '文件 / 7 类库直连 / Hive 离线迁移' },
              { v: '2 步', l: 'SQL 全透明', s: '语义 SQL → 方言 SQL，可逐条核对' },
              { v: '≤500', l: '受控返回行数', s: '只读闸门 + 白名单 + 行数上限' },
              { v: '1~64', l: '可调推理步数', s: '按任务复杂度控制执行深度' },
            ].map((m, i) => (
              <Reveal className="metric" key={m.l} delay={i * 60}>
                <div className="metric-value">{m.v}</div>
                <div className="metric-label">{m.l}</div>
                <div className="metric-sub">{m.s}</div>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      {/* ============ SCENARIOS ============ */}
      <section className="section">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="USE CASES"
              title={
                <>
                  从<span className="grad">经营分析</span>到日常运营，
                  <br />
                  每个角色都能直接开口问
                </>
              }
              desc="业务人员无需等数据团队排期，也不必学 SQL；分析师与工程师则获得一个可扩展、可审计的自动化执行引擎。"
            />
          </Reveal>
          <div className="scenarios-grid">
            {SCENARIOS.map((s, i) => {
              const Icon = SCENARIO_ICONS[s.icon] ?? BarChart3;
              return (
                <Reveal className="scenario-card" key={s.title} delay={(i % 3) * 60}>
                  <span className="scenario-icon">
                    <Icon size={18} />
                  </span>
                  <h3>{s.title}</h3>
                  <p>{s.desc}</p>
                  <div className="scenario-ask">
                    <span>试试问</span>
                    <em>“{s.ask}”</em>
                  </div>
                </Reveal>
              );
            })}
          </div>
        </div>
      </section>

      {/* ============ PRICING PREVIEW ============ */}
      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="GET STARTED"
              title={
                <>
                  开源免费开始，<span className="grad">按需升级</span>实施与支持
                </>
              }
              desc="先用开源版把平台跑起来，需要落地陪跑、信创适配或私有化 SLA 时，我们随时在。"
            />
          </Reveal>
          <div className="plans-preview">
            {plans.map((p, i) => (
              <Reveal className={`plan-preview ${p.highlight ? 'is-hot' : ''}`} key={p.code} delay={i * 70}>
                <div className="plan-preview-head">
                  <span className="plan-badge">{p.badge}</span>
                </div>
                <h3>{p.name}</h3>
                <p className="plan-tagline">{p.tagline}</p>
                <div className="plan-price">
                  <strong>{p.price}</strong>
                  <span>{p.price_unit}</span>
                </div>
                <Link
                  to={p.cta_action === 'github' ? '/pricing' : `/contact?plan=${p.code}`}
                  className={`btn ${p.highlight ? 'btn-primary' : 'btn-ghost'} btn-lg`}
                >
                  {p.cta_label} <ArrowRight size={16} />
                </Link>
              </Reveal>
            ))}
          </div>
          <div className="center">
            <Link to="/pricing" className="card-link">
              查看完整对比 <ArrowRight size={15} />
            </Link>
          </div>
        </div>
      </section>

      {/* ============ FAQ ============ */}
      <section className="section">
        <div className="container faq-container">
          <Reveal>
            <SectionHead eyebrow="FAQ" title="你可能想知道" desc="还有别的问题？欢迎在 GitHub Issue 或预约演示时和我们聊。" />
          </Reveal>
          <Reveal delay={60}>
            <FAQ items={FAQS} />
          </Reveal>
        </div>
      </section>

      <CTA
        title="准备好让企业数据自己开口了吗？"
        desc="30 分钟实机演示：用你的数据源跑一次 DataAgent，看真实 SQL 与结果如何一步步产生。"
      />
    </>
  );
}
