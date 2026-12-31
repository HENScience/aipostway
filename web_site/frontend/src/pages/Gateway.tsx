import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Check,
  Database,
  FileText,
  Gauge,
  KeyRound,
  Layers,
  Lock,
  Network,
  Plug,
  ScrollText,
  ShieldCheck,
  Waypoints,
  Wrench,
} from 'lucide-react';
import { CTA } from '../components/CTA';
import { Reveal } from '../components/Reveal';
import { SectionHead } from '../components/SectionHead';
import { GatewayDiagram } from '../components/visuals';

const CAPABILITIES = [
  {
    icon: Network,
    title: '多厂商统一接入',
    desc: '同一套 OpenAI 兼容协议与 Anthropic 协议适配，接入 OpenAI、Anthropic、DeepSeek、通义千问、智谱等厂商与自建推理服务。',
  },
  {
    icon: KeyRound,
    title: '多 API Key 池',
    desc: '同一厂商可配置多个 Key，按权重分配流量，支持探活与故障转移，单个 Key 限流或失效自动切换。',
  },
  {
    icon: Layers,
    title: '模型目录同步',
    desc: '从厂商拉取模型清单，统一启停与配置最大输出长度，Agent 只能绑定已启用的模型，避免误用。',
  },
  {
    icon: Gauge,
    title: '三层限流与计量',
    desc: '按应用、Key 与用户维度限流；逐次记录 Prompt / Completion Token、成本、延迟与状态，仪表盘实时可观测。',
  },
  {
    icon: Waypoints,
    title: '在线调试与 SSE',
    desc: '在平台内直接调试模型与参数，支持流式 SSE 输出，验证效果后再绑定到 Agent。',
  },
  {
    icon: ScrollText,
    title: '调用日志与审计',
    desc: '每一次模型调用都可追溯：请求 ID、模型、Token、耗时与错误码，为成本分摊与问题排查提供依据。',
  },
];

const ECOSYSTEM = [
  {
    icon: Plug,
    title: 'MCP 与 Skill',
    desc: 'MCP Server 注册、tools/list 拉取与工具粒度授权；Skill 管理参数 schema 与能力规范。Agent 在对话中按需调用，工具边界清晰可控。',
    to: '/product/agent',
    link: '查看 Agent 工具链',
  },
  {
    icon: Database,
    title: '企业数据与知识',
    desc: '数据源加密管理、表模型与中文字段词典、企业知识库与模板沉淀；数据、口径与任务审计统一在一个平台内治理。',
    to: '/product/dataagent',
    link: '查看数据接入',
  },
  {
    icon: ShieldCheck,
    title: '组织、权限与部署',
    desc: 'RBAC 权限点 + 资源级授权，内置多角色；Docker Compose 私有化部署，可完全运行在企业内网与信创环境。',
    to: '/pricing',
    link: '查看版本与部署',
  },
];

const DEPLOY_NODES = [
  { name: 'web', desc: 'Nginx + React 管理台', icon: FileText },
  { name: 'api', desc: 'FastAPI 网关与业务接口', icon: Network },
  { name: 'worker', desc: 'Agent 执行 · 离线导入', icon: Wrench },
  { name: 'postgres / mysql', desc: '平台元数据与审计', icon: Database },
  { name: 'redis', desc: '缓存 · 队列 · 限流', icon: Gauge },
  { name: 'minio', desc: '报告归档 · 附件存储', icon: Lock },
  { name: 'clickhouse', desc: '数据文件与 Hive 迁移副本', icon: Layers },
];

export function Gateway() {
  return (
    <>
      <section className="page-hero page-hero-split">
        <div className="container page-hero-grid">
          <div className="page-hero-copy">
            <div className="eyebrow">
              <span className="eyebrow-dash" />
              PRODUCT · MODEL GATEWAY
            </div>
            <h1 className="page-title">
              一个网关，
              <br />
              接入<span className="grad">所有模型与工具</span>
            </h1>
            <p className="page-desc left">
              把模型接入、密钥管理、限流计量、MCP 工具、知识库与权限统一收口。
              上层 Agent 只关心「用哪个模型、调什么工具」，底层治理由平台完成。
            </p>
            <div className="page-actions left">
              <Link to="/contact?plan=enterprise" className="btn btn-primary btn-lg">
                预约架构演示 <ArrowRight size={17} />
              </Link>
              <Link to="/pricing" className="btn btn-ghost btn-lg">
                查看版本与价格
              </Link>
            </div>
            <div className="page-badges left">
              <span>
                <Check size={13} /> 多厂商 / 多 Key
              </span>
              <span>
                <Check size={13} /> 限流与成本可观测
              </span>
              <span>
                <Check size={13} /> 私有化部署
              </span>
            </div>
          </div>
          <div className="page-hero-visual page-hero-visual-gw">
            <GatewayDiagram />
          </div>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="GATEWAY CAPABILITIES"
              title={
                <>
                  把模型调用的<span className="grad">复杂性</span>留在网关层
                </>
              }
              desc="业务只看到「模型名」，背后是协议适配、Key 池调度、限流、重试与完整计量。"
            />
          </Reveal>
          <div className="cap-grid">
            {CAPABILITIES.map((c, i) => (
              <Reveal className="cap-card" key={c.title} delay={(i % 3) * 60}>
                <span className="cap-icon">
                  <c.icon size={19} />
                </span>
                <h3>{c.title}</h3>
                <p>{c.desc}</p>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="ECOSYSTEM"
              title={
                <>
                  Agent 之外，
                  <br />
                  平台还提供<span className="grad">完整的企业级底座</span>
                </>
              }
              desc="模型、工具、数据、知识与权限在同一平台治理，而不是拼接五六个独立系统。"
            />
          </Reveal>
          <div className="extend-grid">
            {ECOSYSTEM.map((c, i) => (
              <Reveal className="extend-card" key={c.title} delay={i * 70}>
                <span className="extend-icon">
                  <c.icon size={20} />
                </span>
                <h3>{c.title}</h3>
                <p>{c.desc}</p>
                <Link to={c.to} className="card-link">
                  {c.link} <ArrowRight size={14} />
                </Link>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <div className="split">
            <Reveal className="split-copy">
              <div className="eyebrow">
                <span className="eyebrow-dash" />
                DEPLOYMENT
              </div>
              <h2 className="section-title">
                一套 Docker Compose，
                <br />
                <span className="grad">整站私有化</span>交付
              </h2>
              <p className="section-desc left">
                所有组件均可运行在企业自有服务器或内网环境，数据、模型调用与审计记录都不出内网。
                小团队单机即可跑起来，规模上量后按需拆分 Worker 与存储节点。
              </p>
              <ul className="check-list big">
                <li>
                  <Check size={15} /> Web、API、Worker 独立容器，任务异步执行互不阻塞
                </li>
                <li>
                  <Check size={15} /> 支持 PostgreSQL 或 MySQL 作为平台库，Redis 承担队列与限流
                </li>
                <li>
                  <Check size={15} /> ClickHouse 承载文件与 Hive 迁移数据，MinIO 归档报告
                </li>
                <li>
                  <Check size={15} /> Hive 大表离线导入由 Worker 后台执行，支持进度与失败重试
                </li>
              </ul>
            </Reveal>
            <Reveal className="split-visual" delay={100}>
              <div className="deploy-card">
                <div className="deploy-head">
                  <span>
                    <Network size={14} /> docker compose 拓扑
                  </span>
                  <span className="deploy-state">一键启动</span>
                </div>
                <div className="deploy-grid">
                  {DEPLOY_NODES.map((n) => (
                    <div className="deploy-node" key={n.name}>
                      <span className="deploy-node-icon">
                        <n.icon size={15} />
                      </span>
                      <b>{n.name}</b>
                      <small>{n.desc}</small>
                    </div>
                  ))}
                </div>
                <div className="deploy-foot">
                  <span className="pulse-dot" /> 内置健康检查 · 数据卷持久化 · 配置全部环境变量注入
                </div>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      <CTA
        eyebrow="TALK TO US"
        title="想评估在企业内网落地的完整方案？"
        desc="我们可以基于你的模型厂商、数据源与合规要求，给出部署拓扑、接入步骤与成本估算。"
        primaryLabel="预约架构演示"
        primaryTo="/contact?plan=enterprise"
      />
    </>
  );
}
