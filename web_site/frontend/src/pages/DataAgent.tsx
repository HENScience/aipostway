import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Check,
  Database,
  FileSpreadsheet,
  GitBranch,
  Layers,
  Lock,
  Server,
  ShieldCheck,
  Sparkles,
  Table2,
  Filter,
  History,
} from 'lucide-react';
import { CTA } from '../components/CTA';
import { Reveal } from '../components/Reveal';
import { SectionHead } from '../components/SectionHead';
import { SqlPipeline } from '../components/visuals';

const STEPS = [
  {
    n: '01',
    title: '接入数据，统一沉淀',
    desc: '上传 Excel / CSV / JSON / TXT 自动解析进 ClickHouse；只读直连 7 类数据库；Hive 数仓按分区离线迁移，海量数据也能增量更新。',
  },
  {
    n: '02',
    title: '语义建模，让模型懂业务',
    desc: '每张表自动生成表模型，维护数据描述与中文字段词典：字段中文名、类型、主键、业务口径，模型不必靠猜列名。',
  },
  {
    n: '03',
    title: '两阶段 SQL，口径可核对',
    desc: '先按中文业务口径生成语义 SQL，再结合目标数据库方言翻译为可执行 SQL；两步都展示在界面中，业务与技术都能核对。',
  },
  {
    n: '04',
    title: '只读校验，真实查询出结果',
    desc: '连接级只读、SQL 只读闸门、授权表与字段白名单、行数上限（≤500）全部通过后真实查询，结果以表格呈现并生成结论。',
  },
];

const ACCESS_CARDS = [
  {
    icon: FileSpreadsheet,
    title: '文件上传',
    sub: 'Excel / CSV / JSON / TXT',
    points: ['自动解析表头与类型并导入 ClickHouse', '同名文件再次上传覆盖更新', '同步刷新已建表模型，保留中文标注'],
  },
  {
    icon: Database,
    title: '数据库只读直连',
    sub: '7 类数据库开箱即用',
    points: ['PostgreSQL / MySQL / Oracle / SAP HANA', 'ClickHouse / SQL Server / SQLite', '凭据加密保存，保存前真实测试连通性'],
  },
  {
    icon: Server,
    title: 'Hive 数仓离线迁移',
    sub: '大数据量按分区导入 ClickHouse',
    points: ['支持分区字段 + 起止范围，或指定分区值导入', '分区级覆盖替换，重跑不产生重复数据', '保留最近 N 个分区 / 保留分区范围，自动清理旧分区'],
  },
];

const FIELDS = [
  { name: 'order_id', type: 'String', label: '订单号', note: '交易主键，一笔支付对应一个订单号' },
  { name: 'region', type: 'String', label: '区域', note: '销售大区：华东 / 华南 / 华北 / 西南' },
  { name: 'amount', type: 'Decimal(18,2)', label: '订单金额', note: '含税成交金额，已剔除退款与取消订单' },
  { name: 'channel', type: 'String', label: '渠道', note: '获客或成交渠道：直营 / 渠道 A / 电商' },
  { name: 'created_at', type: 'DateTime', label: '下单时间', note: '支付成功时间，按自然日统计' },
];

const GUARDS = [
  { icon: Lock, title: '连接级只读', desc: 'PostgreSQL / MySQL / ClickHouse 等驱动层强制只读会话，从源头杜绝写操作。' },
  { icon: ShieldCheck, title: 'SQL 只读闸门', desc: '仅放行单条 SELECT / WITH 查询，拒绝多语句、DDL 与任何修改操作。' },
  { icon: Filter, title: '表白名单 + 字段白名单', desc: '只允许访问已授权到该 Agent 的表与字段，越权查询直接拦截。' },
  { icon: History, title: '全链路可审计', desc: '每次查数的语义 SQL、可执行 SQL、返回行数与耗时都随任务轨迹留存。' },
];

export function DataAgent() {
  return (
    <>
      <section className="page-hero">
        <div className="container page-hero-inner">
          <div className="eyebrow eyebrow-center">
            <span className="eyebrow-dash" />
            PRODUCT · DATA AGENT
          </div>
          <h1 className="page-title">
            把数据库，
            <br />
            变成<span className="grad">会对话的分析师</span>
          </h1>
          <p className="page-desc">
            业务人员用中文提问，DataAgent 按企业口径生成 SQL、在只读保护下真实查询，并给出可核对的 SQL 与结果表。
            不写 SQL、不拉透视表、不编造数字。
          </p>
          <div className="page-actions">
            <Link to="/contact?plan=pro" className="btn btn-primary btn-lg">
              预约 DataAgent 演示 <ArrowRight size={17} />
            </Link>
            <Link to="/product/agent" className="btn btn-ghost btn-lg">
              了解通用 Agent
            </Link>
          </div>
          <div className="page-badges">
            <span>
              <Check size={13} /> 8+ 数据源类型
            </span>
            <span>
              <Check size={13} /> 两阶段 SQL 可核对
            </span>
            <span>
              <Check size={13} /> 查询全程只读
            </span>
          </div>
        </div>
      </section>

      <section className="section section-tight">
        <div className="container">
          <Reveal>
            <div className="pipeline-wrap">
              <div className="pipeline-wrap-head">
                <span className="dot-row">
                  <i />
                  <i />
                  <i />
                </span>
                <span>一次真实查数的完整链路</span>
                <span className="pipeline-wrap-tag">LIVE TRACE</span>
              </div>
              <SqlPipeline />
            </div>
          </Reveal>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="HOW IT WORKS"
              title={
                <>
                  四步，把一句提问变成<span className="grad">可信答案</span>
                </>
              }
              desc="每一步都在平台内留下痕迹：数据从哪来、口径怎么理解、SQL 怎么生成、结果如何通过校验。"
            />
          </Reveal>
          <div className="steps-grid">
            {STEPS.map((s, i) => (
              <Reveal className="step-card" key={s.n} delay={i * 60}>
                <div className="step-num">{s.n}</div>
                <h3>{s.title}</h3>
                <p>{s.desc}</p>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="DATA CONNECTORS"
              title={
                <>
                  你的数据在哪，<span className="grad">DataAgent 就接到哪</span>
                </>
              }
              desc="所有接入方式都只在平台内形成受控副本或只读连接，原始数据库不会被写入。"
            />
          </Reveal>
          <div className="access-grid">
            {ACCESS_CARDS.map((c, i) => (
              <Reveal className="access-card" key={c.title} delay={i * 70}>
                <div className="access-head">
                  <span className="access-icon">
                    <c.icon size={20} />
                  </span>
                  <div>
                    <h3>{c.title}</h3>
                    <span className="access-sub">{c.sub}</span>
                  </div>
                </div>
                <ul className="check-list">
                  {c.points.map((p) => (
                    <li key={p}>
                      <Check size={14} /> {p}
                    </li>
                  ))}
                </ul>
              </Reveal>
            ))}
          </div>
          <Reveal className="connector-strip" delay={80}>
            <span className="connector-label">开箱即用的连接器</span>
            <div className="connector-chips">
              {['PostgreSQL', 'MySQL', 'Oracle', 'SAP HANA', 'ClickHouse', 'Hive', 'SQL Server', 'SQLite', 'Excel / CSV', 'JSON / TXT'].map((c) => (
                <span key={c}>{c}</span>
              ))}
            </div>
          </Reveal>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <div className="split">
            <Reveal className="split-copy">
              <div className="eyebrow">
                <span className="eyebrow-dash" />
                SEMANTIC LAYER
              </div>
              <h2 className="section-title">
                中文字段词典，
                <br />
                把<span className="grad">业务口径</span>交给模型
              </h2>
              <p className="section-desc left">
                同一个字段，不同团队叫法不同。DataAgent 允许为每张表维护数据描述与字段级中文词典：中文名、数据类型、主键、业务口径说明。
                模型在生成 SQL 前先读取这些上下文，回答的是你定义的「销售额」，而不是它猜测的列。
              </p>
              <ul className="check-list big">
                <li>
                  <Check size={15} /> 表模型自动从源库抽取字段类型、主键与源注释
                </li>
                <li>
                  <Check size={15} /> 支持人工维护数据描述与中文字段名，标注只存平台不回写源库
                </li>
                <li>
                  <Check size={15} /> 字段中文与业务口径同步进入查询上下文，减少口径偏差
                </li>
                <li>
                  <Check size={15} /> 结合企业知识库沉淀指标定义与报告模板
                </li>
              </ul>
            </Reveal>
            <Reveal className="split-visual" delay={100}>
              <div className="dict-card">
                <div className="dict-head">
                  <span>
                    <Layers size={14} /> 表模型 · dw_sales.orders
                  </span>
                  <span className="dict-tag">销售订单宽表</span>
                </div>
                <div className="dict-desc">
                  <Sparkles size={13} /> 数据描述：按订单粒度的成交明细，含区域、渠道、金额与退款标记，用于销售经营分析。
                </div>
                <table className="dict-table">
                  <thead>
                    <tr>
                      <th>字段名</th>
                      <th>类型</th>
                      <th>中文名</th>
                      <th>业务口径</th>
                    </tr>
                  </thead>
                  <tbody>
                    {FIELDS.map((f) => (
                      <tr key={f.name}>
                        <td>
                          <code>{f.name}</code>
                        </td>
                        <td className="dim">{f.type}</td>
                        <td>{f.label}</td>
                        <td className="dim">{f.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="SECURITY & GOVERNANCE"
              title={
                <>
                  四道防线，<span className="grad">分析不碰生产数据</span>
                </>
              }
              desc="让 AI 查数最大的顾虑是安全。AIPostway 把只读与权限校验做进执行链路，而不是靠提示词约束。"
            />
          </Reveal>
          <div className="guards-grid">
            {GUARDS.map((g, i) => (
              <Reveal className="guard-card" key={g.title} delay={i * 60}>
                <span className="guard-icon">
                  <g.icon size={19} />
                </span>
                <h3>{g.title}</h3>
                <p>{g.desc}</p>
              </Reveal>
            ))}
          </div>
          <Reveal delay={80}>
            <div className="hive-callout">
              <div className="hive-callout-left">
                <span className="bento-icon">
                  <GitBranch size={19} />
                </span>
                <div>
                  <h3>Hive 数仓数据量太大？离线迁移 + 分区保留策略</h3>
                  <p>
                    选择一个或多个 Hive 表，读取分区后按需设置分区起止范围或指定分区值，后台异步导入 ClickHouse；
                    同时可设置保留最近 N 个分区与保留分区时间范围，导入完成后自动清理过期分区，避免存储无限膨胀。
                  </p>
                </div>
              </div>
              <div className="hive-callout-right">
                <div className="hive-chip">
                  <span>导入范围</span>
                  dt ≥ 2026-01-01 · dt ≤ 2026-01-31
                </div>
                <div className="hive-chip">
                  <span>保留策略</span>
                  最近 2 个分区 · 2026-01-01 ~ 2026-06-30
                </div>
                <div className="hive-chip">
                  <span>写入方式</span>
                  分区级覆盖替换 · 重跑无重复
                </div>
              </div>
            </div>
          </Reveal>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="OUTCOMES"
              title={
                <>
                  让每个人，都能<span className="grad">直接问数据</span>
                </>
              }
            />
          </Reveal>
          <div className="outcome-grid">
            {[
              { role: '业务负责人', before: '等数据团队排期，报表口径还对不上', after: '直接提问，拿到带 SQL 的结论与报告' },
              { role: '数据分析师', before: '反复写重复 SQL，口径散落在表格里', after: '沉淀表模型与字段词典，复用可信语义层' },
              { role: '数据 / IT 团队', before: '担心 AI 乱查生产库、权限难控', after: '只读连接 + 闸门 + 白名单 + 审计，放心开放' },
            ].map((o, i) => (
              <Reveal className="outcome-card" key={o.role} delay={i * 70}>
                <span className="outcome-role">{o.role}</span>
                <div className="outcome-row">
                  <span className="outcome-tag">过去</span>
                  <p>{o.before}</p>
                </div>
                <div className="outcome-row after">
                  <span className="outcome-tag">现在</span>
                  <p>{o.after}</p>
                </div>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <CTA
        eyebrow="TRY DATA AGENT"
        title="把你的数据库接进来，问第一个问题"
        desc="预约 30 分钟演示，我们用你的真实数据源走一遍从提问到 SQL、再到结果表的完整流程。"
      />
    </>
  );
}
