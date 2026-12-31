import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  Calculator,
  Check,
  Code2,
  FileText,
  Globe,
  Lock,
  MessageSquare,
  Plug,
  ShieldCheck,
  Sparkles,
  Terminal,
  Timer,
  Wrench,
} from 'lucide-react';
import { CTA } from '../components/CTA';
import { Reveal } from '../components/Reveal';
import { SectionHead } from '../components/SectionHead';
import { AgentOrbit, ReportPreview } from '../components/visuals';
import { TOOLS } from '../content';

const TOOL_ICONS: Record<string, typeof Calculator> = {
  calc: Calculator,
  stats: Sparkles,
  http: Globe,
  file: FileText,
  report: FileText,
  knowledge: BookOpen,
  skill: Wrench,
  mcp: Plug,
};

const LOOP_STEPS = [
  {
    n: '01',
    title: '理解与规划',
    desc: '读取用户目标与上下文（历史问答、压缩摘要、知识库与表模型），拆解出下一步最有价值的动作，而不是一次性把全部计划写死。',
  },
  {
    n: '02',
    title: '调用真实工具',
    desc: '通过 OpenAI tools / Anthropic tool_use 原生 Function Calling 调用真实工具：查数、计算、检索知识库、读写文件、调用 MCP。',
  },
  {
    n: '03',
    title: '观察与纠偏',
    desc: '把工具真实返回结果交回模型判断：证据够了就收敛，不够或报错则调整策略继续执行，直到完成任务或触达 max_steps。',
  },
  {
    n: '04',
    title: '交付结果',
    desc: '产出结构化的思考过程与最终 Markdown 报告：归档 MinIO、可在线预览下载分享，同时沉淀进任务审计与对话上下文。',
  },
];

export function GeneralAgent() {
  return (
    <>
      <section className="page-hero page-hero-split">
        <div className="container page-hero-grid">
          <div className="page-hero-copy">
            <div className="eyebrow">
              <span className="eyebrow-dash" />
              PRODUCT · GENERAL AGENT
            </div>
            <h1 className="page-title">
              不只回答问题，
              <br />
              而是<span className="grad">把事办完</span>
            </h1>
            <p className="page-desc left">
              基于 LangGraph 的通用 Agent：自主拆解复杂任务，调用真实工具获取证据，在隔离沙箱中编写并执行代码，最终交付一份可用的分析报告。
            </p>
            <div className="page-actions left">
              <Link to="/contact?plan=pro" className="btn btn-primary btn-lg">
                预约 Agent 演示 <ArrowRight size={17} />
              </Link>
              <Link to="/product/dataagent" className="btn btn-ghost btn-lg">
                了解 DataAgent
              </Link>
            </div>
            <div className="page-badges left">
              <span>
                <Check size={13} /> 多步自主推理
              </span>
              <span>
                <Check size={13} /> 隔离代码沙箱
              </span>
              <span>
                <Check size={13} /> 报告归档分享
              </span>
            </div>
          </div>
          <div className="page-hero-visual">
            <AgentOrbit />
          </div>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="REASONING LOOP"
              title={
                <>
                  「推理 ↔ 真实执行」<span className="grad">循环</span>
                </>
              }
              desc="不是预设流程的自动化，而是让模型在真实反馈中一步步逼近目标。"
            />
          </Reveal>
          <div className="steps-grid four">
            {LOOP_STEPS.map((s, i) => (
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
              eyebrow="TOOLBOX"
              title={
                <>
                  八个真实工具，
                  <br />
                  <span className="grad">证据来自执行</span>而不是想象
                </>
              }
              desc="每个工具都有独立的边界与防护：计算器走 AST 求值、HTTP 防 SSRF、文件读写防越界、MCP 做工具粒度授权。"
            />
          </Reveal>
          <div className="tools-grid">
            {TOOLS.map((t, i) => {
              const Icon = TOOL_ICONS[t.tag] ?? Wrench;
              return (
                <Reveal className="tool-card" key={t.name} delay={(i % 4) * 50}>
                  <span className="tool-icon">
                    <Icon size={18} />
                  </span>
                  <h3>{t.name}</h3>
                  <p>{t.desc}</p>
                </Reveal>
              );
            })}
          </div>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <div className="split">
            <Reveal className="split-copy">
              <div className="eyebrow">
                <span className="eyebrow-dash" />
                ISOLATED SANDBOX
              </div>
              <h2 className="section-title">
                数据分析代码，
                <br />
                只在<span className="grad">隔离沙箱</span>里运行
              </h2>
              <p className="section-desc left">
                Agent 需要写代码处理数据文件时，代码不会碰宿主环境。每个任务拥有独立的沙箱目录与降权进程，
                优先使用 bubblewrap 命名空间隔离，环境不支持时回退 Landlock 内核级文件与网络隔离。
              </p>
              <ul className="check-list big">
                <li>
                  <Check size={15} /> 命名空间 / Landlock 内核隔离，限制可见文件与网络
                </li>
                <li>
                  <Check size={15} /> uid / gid 降权 + no_new_privs + rlimit 资源限制
                </li>
                <li>
                  <Check size={15} /> 默认断网、禁止安装依赖，超时自动熔断
                </li>
                <li>
                  <Check size={15} /> 命令黑名单与路径越界校验，报告统一经接口访问
                </li>
              </ul>
            </Reveal>
            <Reveal className="split-visual" delay={100}>
              <div className="sandbox-card">
                <div className="sandbox-head">
                  <span>
                    <Terminal size={14} /> task · 隔离执行环境
                  </span>
                  <span className="sandbox-state">
                    <span className="pulse-dot" /> running
                  </span>
                </div>
                <div className="sandbox-body">
                  <div className="sandbox-layer">
                    <span className="sb-tag">
                      <Lock size={12} /> 隔离层
                    </span>
                    <div className="sb-items">
                      <span>bubblewrap namespace</span>
                      <span>Landlock ABI ≥ 4</span>
                      <span>只读系统目录</span>
                    </div>
                  </div>
                  <div className="sandbox-layer">
                    <span className="sb-tag">
                      <ShieldCheck size={12} /> 降权
                    </span>
                    <div className="sb-items">
                      <span>uid/gid 10001</span>
                      <span>no_new_privs</span>
                      <span>rlimit 限制</span>
                    </div>
                  </div>
                  <div className="sandbox-layer">
                    <span className="sb-tag">
                      <Timer size={12} /> 熔断
                    </span>
                    <div className="sb-items">
                      <span>默认断网</span>
                      <span>禁止 pip 安装</span>
                      <span>超时终止</span>
                    </div>
                  </div>
                  <div className="sandbox-terminal">
                    <div>
                      <span className="sb-prompt">$</span> python3 analyze.py
                    </div>
                    <div className="sb-dim">reading storage/sandbox/task_xxx/sales.csv …</div>
                    <div className="sb-dim">rows=128,430 · outliers=6 · chart saved</div>
                    <div className="sb-ok">✓ done in 2.4s</div>
                  </div>
                </div>
              </div>
            </Reveal>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <div className="split reverse">
            <Reveal className="split-visual">
              <ReportPreview />
            </Reveal>
            <Reveal className="split-copy" delay={80}>
              <div className="eyebrow">
                <span className="eyebrow-dash" />
                DELIVERABLE
              </div>
              <h2 className="section-title">
                分析结束，
                <br />
                直接拿到<span className="grad">可交付报告</span>
              </h2>
              <p className="section-desc left">
                模型把推理过程、关键发现与行动建议整理成结构化 Markdown 报告，自动归档到对象存储。
                对话框右侧直接预览、下载与分享；分享链接不暴露存储路径与签名地址。
              </p>
              <ul className="check-list big">
                <li>
                  <Check size={15} /> 报告 Markdown 归档 MinIO，支持在线预览、下载与分享
                </li>
                <li>
                  <Check size={15} /> 分析过程逐步落盘，点击任意步骤可查看入参与返回
                </li>
                <li>
                  <Check size={15} /> 同一 Agent 多轮会话，上下文自动压缩不爆 Token
                </li>
                <li>
                  <Check size={15} /> 失败轮次可从失败处直接重试，历史轨迹保留在审计中
                </li>
              </ul>
            </Reveal>
          </div>
        </div>
      </section>

      <section className="section section-alt">
        <div className="container">
          <Reveal>
            <SectionHead
              eyebrow="EXTENSIBLE"
              title={
                <>
                  接上企业自己的<span className="grad">工具、知识与规范</span>
                </>
              }
              desc="通用 Agent 不封闭：MCP 接入外部系统，Skill 沉淀能力规范，知识库提供业务口径与模板。"
            />
          </Reveal>
          <div className="extend-grid">
            {[
              {
                icon: Plug,
                title: 'MCP Server',
                desc: '注册企业内部或第三方 MCP 服务，自动拉取 tools/list 并按工具粒度授权，Agent 可直接 tools/call。',
                tag: 'tools/call · 工具授权',
              },
              {
                icon: Wrench,
                title: 'Skill 能力规范',
                desc: '把可复用的分析套路与输出规范写成 Skill，模型按需查询参数 schema 与步骤要求。',
                tag: '按需检索 · 规范复用',
              },
              {
                icon: BookOpen,
                title: '企业知识库',
                desc: '指标定义、业务口径、报告模板统一沉淀，检索结果作为 Agent 的可靠上下文。',
                tag: '语义检索 · 模板沉淀',
              },
            ].map((c, i) => (
              <Reveal className="extend-card" key={c.title} delay={i * 70}>
                <span className="extend-icon">
                  <c.icon size={20} />
                </span>
                <h3>{c.title}</h3>
                <p>{c.desc}</p>
                <span className="extend-tag">{c.tag}</span>
              </Reveal>
            ))}
          </div>
        </div>
      </section>

      <section className="section">
        <div className="container">
          <Reveal>
            <div className="experience-panel">
              <div className="experience-copy">
                <div className="eyebrow">
                  <span className="eyebrow-dash" />
                  EXPERIENCE
                </div>
                <h2 className="section-title">
                  像和工程师协作一样，
                  <br />
                  看见 AI 的每一步
                </h2>
                <p className="section-desc left">
                  SSE 流式执行轨迹把模型的思考、工具调用与返回结果实时呈现：当前步骤自动展开、完成后收起，
                  点击任意一行即可查看完整明细。
                </p>
              </div>
              <div className="experience-list">
                {[
                  { icon: MessageSquare, title: '会话管理', desc: '左侧历史会话随时切换，回答结束后自动总结命名' },
                  { icon: Sparkles, title: '流式轨迹', desc: '思考、工具调用与结果三段式明细，不刷屏、可折叠' },
                  { icon: Code2, title: '编辑重发', desc: '修改问题后原位重新执行，失败轮次可从此处重试' },
                  { icon: Lock, title: '上下文治理', desc: '仅回灌历史问答与压缩摘要，工具结果不污染上下文' },
                ].map((f) => (
                  <div className="experience-item" key={f.title}>
                    <span className="experience-icon">
                      <f.icon size={17} />
                    </span>
                    <div>
                      <b>{f.title}</b>
                      <small>{f.desc}</small>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </Reveal>
        </div>
      </section>

      <CTA
        eyebrow="TRY GENERAL AGENT"
        title="给 Agent 一个任务，看它如何把事办完"
        desc="预约演示，现场体验多步推理、工具调用、沙箱执行与报告交付的完整过程。"
      />
    </>
  );
}
