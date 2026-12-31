import { Bot, Check, Database, FileText, Lock, ShieldCheck, Sparkles, Table2, Wrench } from 'lucide-react';

/** 首页主视觉：Agent 取数对话 + 两阶段 SQL + 结果表。 */
export function HeroConsole() {
  return (
    <div className="hero-visual" aria-hidden="true">
      <div className="hv-halo" />
      <div className="hv-orbit hv-orbit-a" />
      <div className="hv-orbit hv-orbit-b" />

      <div className="hv-console">
        <div className="hv-top">
          <span className="hv-dots">
            <i />
            <i />
            <i />
          </span>
          <span className="hv-top-title">AIPostway · 销售经营分析</span>
          <span className="hv-top-tag">
            <Sparkles size={11} /> DataAgent
          </span>
        </div>

        <div className="hv-body">
          <div className="hv-ask">
            <span className="hv-ask-avatar">我</span>
            <p>对比华东与华南 Q3 销售额，找出下滑原因并生成报告</p>
          </div>

          <div className="hv-trace">
            <div className="hv-trace-item">
              <span className="hv-trace-dot done">
                <Check size={10} strokeWidth={3} />
              </span>
              <div>
                <b>理解问题并规划</b>
                <em>读取表模型 · dw_sales.orders · 3 个指标</em>
              </div>
            </div>

            <div className="hv-trace-item">
              <span className="hv-trace-dot done">
                <Check size={10} strokeWidth={3} />
              </span>
              <div>
                <b>生成语义 SQL</b>
                <em>按区域汇总 Q3 销售额与同比</em>
              </div>
            </div>

            <div className="hv-sql">
              <div className="hv-sql-head">
                <span className="hv-sql-label">
                  <Database size={12} /> 可执行 SQL · ClickHouse 方言
                </span>
                <span className="hv-ok">
                  <ShieldCheck size={11} /> 只读校验通过
                </span>
              </div>
              <pre>
                <span className="kw">SELECT</span> region, <span className="fn">sum</span>(amount) <span className="kw">AS</span> sales{'\n'}
                <span className="kw">FROM</span> dw_sales.orders{'\n'}
                <span className="kw">WHERE</span> quarter = <span className="str">'Q3'</span>{' '}
                <span className="kw">AND</span> region <span className="kw">IN</span> (<span className="str">'华东'</span>,{' '}
                <span className="str">'华南'</span>){'\n'}
                <span className="kw">GROUP BY</span> region <span className="kw">LIMIT</span> <span className="num">500</span>
              </pre>
            </div>

            <div className="hv-result">
              <div className="hv-result-head">
                <span>
                  <Table2 size={12} /> 查询结果 · 2 行 · 38ms
                </span>
                <span className="hv-chip">白名单 2/2</span>
              </div>
              <table>
                <thead>
                  <tr>
                    <th>区域</th>
                    <th>销售额</th>
                    <th>同比</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>华东</td>
                    <td>¥1,284 万</td>
                    <td className="pos">+12.4%</td>
                  </tr>
                  <tr>
                    <td>华南</td>
                    <td>¥962 万</td>
                    <td className="neg">-6.8%</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="hv-insight">
              <Sparkles size={14} />
              <p>华南下滑主要来自渠道 A 退货率上升（+4.2pt），建议核查 9 月促销订单质量。</p>
            </div>
          </div>
        </div>
      </div>

      <div className="hv-float hv-f1">
        <span className="hv-logo-dot pg" /> PostgreSQL
      </div>
      <div className="hv-float hv-f2">
        <span className="hv-logo-dot ch" /> ClickHouse
      </div>
      <div className="hv-float hv-f3">
        <span className="hv-logo-dot hv" /> Hive → ClickHouse
      </div>
      <div className="hv-float hv-f4">
        <Lock size={12} /> 只读闸门 · 白名单
      </div>
    </div>
  );
}

/** DataAgent 页：两阶段 SQL 到只读结果的可信链路。 */
export function SqlPipeline() {
  return (
    <div className="pipe" aria-hidden="true">
      <div className="pipe-card pipe-ask">
        <div className="pipe-label">
          <Sparkles size={13} /> 业务提问
        </div>
        <p>“今年各成本中心差旅费用同比变化，超预算 10% 的有哪些？”</p>
      </div>

      <div className="pipe-connector">
        <span />
      </div>

      <div className="pipe-row">
        <div className="pipe-card pipe-code">
          <div className="pipe-code-head">
            <span className="pipe-dot violet" /> 语义 SQL · 业务口径
            <span className="pipe-chip">可核对</span>
          </div>
          <pre>
            <span className="kw">查询</span> 成本中心, 差旅费用, 同比变化{'\n'}
            <span className="kw">来源</span> 财务费用表{'\n'}
            <span className="kw">筛选</span> 年度 = 今年 <span className="kw">且</span> 科目 = 差旅费{'\n'}
            <span className="kw">按</span> 成本中心 汇总
          </pre>
        </div>

        <div className="pipe-arrow">
          <span>方言翻译</span>
          <svg width="34" height="12" viewBox="0 0 34 12" fill="none">
            <path d="M0 6h30M25 1l6 5-6 5" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </div>

        <div className="pipe-card pipe-code">
          <div className="pipe-code-head">
            <span className="pipe-dot cyan" /> 可执行 SQL · Oracle 方言
            <span className="pipe-chip">自动适配</span>
          </div>
          <pre>
            <span className="kw">SELECT</span> cost_center, <span className="fn">SUM</span>(amount) AS amt,{'\n'}
            {'       '}<span className="fn">ROUND</span>((amt - prev_amt) / prev_amt * <span className="num">100</span>, <span className="num">1</span>) AS yoy{'\n'}
            <span className="kw">FROM</span> fin.expense{'\n'}
            <span className="kw">WHERE</span> fiscal_year = <span className="num">2026</span> <span className="kw">AND</span> category = <span className="str">'差旅费'</span>{'\n'}
            <span className="kw">GROUP BY</span> cost_center <span className="kw">FETCH FIRST</span> <span className="num">500</span> <span className="kw">ROWS ONLY</span>
          </pre>
        </div>
      </div>

      <div className="pipe-guard">
        <span className="pipe-guard-item">
          <Lock size={12} /> 连接级只读
        </span>
        <span className="pipe-guard-item">
          <ShieldCheck size={12} /> SQL 只读闸门
        </span>
        <span className="pipe-guard-item">
          <Check size={12} /> 表白名单 2/2
        </span>
        <span className="pipe-guard-item">
          <Check size={12} /> 字段白名单
        </span>
        <span className="pipe-guard-item">
          <Check size={12} /> 行数上限 500
        </span>
      </div>

      <div className="pipe-result">
        <div className="pipe-result-head">
          <span>
            <Table2 size={13} /> 真实查询结果
          </span>
          <span>4 行 · 62ms · 已附带执行 SQL</span>
        </div>
        <table>
          <thead>
            <tr>
              <th>成本中心</th>
              <th>差旅费用</th>
              <th>同比</th>
              <th>预算执行</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>华东销售中心</td>
              <td>¥86.4 万</td>
              <td className="neg">+18.2%</td>
              <td>
                <span className="tag warn">超预算 12.4%</span>
              </td>
            </tr>
            <tr>
              <td>研发中心</td>
              <td>¥42.1 万</td>
              <td className="pos">-3.1%</td>
              <td>
                <span className="tag ok">预算内</span>
              </td>
            </tr>
            <tr>
              <td>供应链中心</td>
              <td>¥31.7 万</td>
              <td className="neg">+11.6%</td>
              <td>
                <span className="tag warn">超预算 10.8%</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** 通用 Agent 页：执行循环示意。 */
export function AgentOrbit() {
  return (
    <div className="orbit" aria-hidden="true">
      <div className="orbit-bg">
        <svg viewBox="0 0 520 460" fill="none">
          <defs>
            <linearGradient id="orb-grad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor="#8f82ff" />
              <stop offset="0.55" stopColor="#3fe0ff" />
              <stop offset="1" stopColor="#3be8b0" />
            </linearGradient>
          </defs>
          <circle cx="260" cy="230" r="168" stroke="rgba(255,255,255,.07)" />
          <circle cx="260" cy="230" r="122" stroke="rgba(255,255,255,.06)" strokeDasharray="4 8" />
          <g className="orbit-ring">
            <circle cx="260" cy="230" r="168" stroke="url(#orb-grad)" strokeWidth="1.4" strokeDasharray="190 866" strokeLinecap="round" opacity=".8" />
            <circle cx="260" cy="230" r="122" stroke="url(#orb-grad)" strokeWidth="1" strokeDasharray="90 676" strokeLinecap="round" opacity=".45" />
          </g>
          <circle cx="260" cy="230" r="78" fill="rgba(124,107,255,.07)" stroke="rgba(255,255,255,.09)" />
        </svg>
      </div>
      <div className="orbit-core">
        <span className="orbit-core-icon">
          <Bot size={26} />
        </span>
        <b>AIPostway Agent</b>
        <small>推理 ↔ 真实执行</small>
      </div>

      <div className="orbit-node orb-1">
        <span className="orb-num">01</span>
        <b>理解与规划</b>
        <small>拆解目标，决定下一步</small>
      </div>
      <div className="orbit-node orb-2">
        <span className="orb-num">02</span>
        <b>调用真实工具</b>
        <small>查数 · 计算 · 检索 · MCP</small>
      </div>
      <div className="orbit-node orb-3">
        <span className="orb-num">03</span>
        <b>观察与纠偏</b>
        <small>校验结果，失败自动重试</small>
      </div>
      <div className="orbit-node orb-4">
        <span className="orb-num">04</span>
        <b>交付报告</b>
        <small>Markdown 归档，可分享</small>
      </div>
    </div>
  );
}

/** 通用 Agent 页：报告交付预览。 */
export function ReportPreview() {
  return (
    <div className="report-mock" aria-hidden="true">
      <div className="report-bar">
        <span className="report-file">
          <FileText size={14} /> 2026-Q3_销售经营分析报告.md
        </span>
        <span className="report-actions">
          <em>预览</em>
          <em>下载</em>
          <em>分享</em>
        </span>
      </div>
      <div className="report-body">
        <div className="report-kicker">QUARTERLY REVIEW · 2026 Q3</div>
        <h4>销售经营分析报告</h4>
        <p className="report-p">
          本季度整体营收 <b>¥4,286 万</b>，同比增长 <b className="pos">8.6%</b>；华东与华南贡献 62% 营收，华南受渠道 A 退货率上升影响同比下滑 6.8%。
        </p>
        <div className="report-chart">
          {[54, 72, 48, 86, 64, 92, 70].map((h, i) => (
            <span key={i} style={{ height: `${h}%` }} className={i === 1 || i === 5 ? 'hot' : ''} />
          ))}
        </div>
        <div className="report-cols">
          <div>
            <b>关键发现</b>
            <ul>
              <li>华南渠道 A 退货率 +4.2pt</li>
              <li>华东新客客单价提升 11%</li>
              <li>Q3 促销 ROI 低于目标 0.8</li>
            </ul>
          </div>
          <div>
            <b>行动建议</b>
            <ul>
              <li>收紧渠道 A 促销核销规则</li>
              <li>复制华东大客户打法至华南</li>
              <li>Q4 预算向高毛利品类倾斜</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  );
}

/** 模型网关页：请求链路示意。 */
export function GatewayDiagram() {
  return (
    <div className="gw" aria-hidden="true">
      <div className="gw-row">
        <div className="gw-box gw-entry">
          <b>应用与入口</b>
          <span>Web 对话 · OpenAPI / SSE · CLI</span>
        </div>
      </div>
      <div className="gw-line" />
      <div className="gw-row gw-row-mid">
        <div className="gw-box gw-hub">
          <div className="gw-hub-head">
            <span className="gw-hub-dot" /> AIPostway 模型统一网关
          </div>
          <div className="gw-hub-tags">
            <span>多厂商路由</span>
            <span>API Key 池 · 权重</span>
            <span>故障转移</span>
            <span>三层限流</span>
            <span>Token 计量</span>
            <span>调用审计</span>
          </div>
        </div>
      </div>
      <div className="gw-fan">
        <span />
        <span />
        <span />
        <span />
        <span />
      </div>
      <div className="gw-row gw-providers">
        {['OpenAI', 'Anthropic', 'DeepSeek', '通义千问', '智谱 GLM'].map((p) => (
          <div key={p} className="gw-box gw-provider">
            {p}
          </div>
        ))}
      </div>
      <div className="gw-bottom">
        <span>
          <Wrench size={12} /> MCP / Skill 工具调用
        </span>
        <span>
          <Database size={12} /> 数据源与知识库
        </span>
        <span>
          <Lock size={12} /> 权限与审计
        </span>
      </div>
    </div>
  );
}
