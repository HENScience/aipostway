import type { Plan } from './api';

export const GITHUB_URL = 'https://github.com/HENScience/aipostway';

export const FALLBACK_PLANS: Plan[] = [
  {
    code: 'community',
    name: '开源社区版',
    tagline: 'Apache-2.0 开源，技术团队自助部署，快速体验 DataAgent 与通用 Agent。',
    price: '¥0',
    price_unit: '永久免费',
    highlight: false,
    badge: 'Open Source',
    features: [
      '完整源码与 Docker Compose 一键部署',
      '数据分析 DataAgent（文件 / 7 类数据库直连 / Hive 离线迁移）',
      '通用 Agent（多步推理、工具调用、沙箱、报告归档）',
      '模型统一网关：OpenAI 兼容 / Anthropic 多厂商接入',
      'MCP & Skill、知识库、任务审计、RBAC 权限',
      '社区 Issue 支持',
    ],
    cta_label: '查看 GitHub',
    cta_action: 'github',
  },
  {
    code: 'pro',
    name: '专业版',
    tagline: '面向成长型团队的开箱即用方案，含实施陪跑与专属技术支持。',
    price: '¥19,800',
    price_unit: '起 / 年',
    highlight: true,
    badge: '最受欢迎',
    features: [
      '包含开源版全部能力，生产级部署与调优',
      '1 次远程部署实施 + 2 次业务场景共创工作坊',
      '数据源接入与语义层（字段中文词典）梳理指导',
      '专属技术支持群，工作日 8 小时内响应',
      '版本升级协助与安全补丁通知',
      '商业使用许可与合规咨询',
    ],
    cta_label: '预约演示',
    cta_action: 'contact',
  },
  {
    code: 'enterprise',
    name: '企业版',
    tagline: '面向多组织、强合规诉求的私有化交付与深度定制。',
    price: '定制报价',
    price_unit: '',
    highlight: false,
    badge: 'Private Deployment',
    features: [
      '完全私有化 / 信创环境部署与高可用架构',
      '多组织隔离、SSO / LDAP 对接、细粒度审计',
      '自定义方言、专属 MCP / Skill 与行业指标口径',
      '数据源专属适配（含 Hive 大规模离线迁移方案）',
      '7×24 专属服务与 SLA 保障',
      '源码级定制与二次开发授权',
    ],
    cta_label: '联系销售',
    cta_action: 'contact',
  },
];

export const COMPARE_ROWS: { group: string; items: { label: string; community: string; pro: string; enterprise: string }[] }[] = [
  {
    group: '核心能力',
    items: [
      { label: '数据分析 DataAgent（文件上传 / 7 类库直连 / Hive 离线迁移）', community: '✓', pro: '✓', enterprise: '✓' },
      { label: '通用 Agent（多步推理、真实工具、沙箱、报告归档）', community: '✓', pro: '✓', enterprise: '✓' },
      { label: '模型统一网关（多厂商 / Key 池 / 限流计量）', community: '✓', pro: '✓', enterprise: '✓' },
      { label: 'MCP & Skill、企业知识库、任务审计、RBAC', community: '✓', pro: '✓', enterprise: '✓' },
    ],
  },
  {
    group: '服务与支持',
    items: [
      { label: '社区 Issue 支持', community: '✓', pro: '✓', enterprise: '✓' },
      { label: '远程部署实施与调优', community: '—', pro: '1 次', enterprise: '上门 / 远程' },
      { label: '业务场景共创工作坊', community: '—', pro: '2 次', enterprise: '按需定制' },
      { label: '专属技术支持与响应 SLA', community: '—', pro: '工作日 8h', enterprise: '7×24' },
      { label: '版本升级与安全补丁通知', community: '社区发布', pro: '✓', enterprise: '专属推送' },
    ],
  },
  {
    group: '企业级增强',
    items: [
      { label: '多组织隔离 / SSO / LDAP', community: '基础 RBAC', pro: '基础 RBAC', enterprise: '✓' },
      { label: '信创环境与高可用架构', community: '—', pro: '可选', enterprise: '✓' },
      { label: '自定义方言 / 专属 MCP / 行业指标', community: '—', pro: '—', enterprise: '✓' },
      { label: '源码级定制与二次开发授权', community: 'Apache-2.0', pro: 'Apache-2.0', enterprise: '✓' },
    ],
  },
];

export const FAQS: { q: string; a: string }[] = [
  {
    q: 'AIPostway 是开源的吗？可以商用吗？',
    a: '是。AIPostway 基于 Apache-2.0 协议开源，允许商用、修改、分发与私有部署，并提供明确的专利授权。你可以直接通过 Docker Compose 在自有服务器上部署整套平台；专业版与企业版提供实施、支持与深度定制服务。',
  },
  {
    q: 'DataAgent 和通用 Agent 有什么区别？',
    a: '同一个 Agent 同时具备两种能力：面对数据问题时，它按「语义 SQL → 方言 SQL → 只读校验 → 真实查询」的 DataAgent 链路取数；面对复杂任务时，它以通用 Agent 的方式自主规划、调用工具、在隔离沙箱中执行并交付报告，二者共享会话、记忆与审计。',
  },
  {
    q: '模型回答的数字会不会是编造的？',
    a: '取数类问题不会。模型必须先生成语义 SQL 并翻译为目标数据库方言，后端执行连接级只读、SQL 只读闸门、授权表与字段白名单和行数上限（≤500）后才返回结果，回答附带可核对的 SQL 与结果表格。',
  },
  {
    q: '支持哪些数据库和数据源？',
    a: '支持上传 Excel / CSV / JSON / TXT 导入平台 ClickHouse；只读直连 PostgreSQL、MySQL、Oracle、SAP HANA、ClickHouse、SQL Server、SQLite；Hive 数仓通过离线任务按分区迁移到 ClickHouse，可设置分区范围与保留策略。',
  },
  {
    q: '可以私有化部署吗？需要什么环境？',
    a: '可以。平台以 Docker Compose 交付（PostgreSQL / MySQL、Redis、MinIO、ClickHouse、API、Worker、Web），可完全运行在企业内网或信创环境，数据与模型调用都不经过第三方。企业版可提供高可用与信创适配方案。',
  },
  {
    q: '支持哪些大模型？如何选择模型？',
    a: '通过模型统一网关接入 OpenAI 兼容协议与 Anthropic 协议的厂商（如 OpenAI、Anthropic、DeepSeek、通义千问、智谱等），支持多 API Key 池、权重与故障转移。每个 Agent 可独立绑定模型，成本与延迟在仪表盘可观测。',
  },
];

export const PRICING_FAQS: { q: string; a: string }[] = [
  {
    q: '开源版和专业版的差别是什么？',
    a: '功能层面开源版已经完整可用；专业版额外提供生产部署实施、场景共创工作坊、语义层梳理指导、专属支持群与版本升级协助，适合希望快速落地的团队。',
  },
  {
    q: '专业版报价包含多少用户或部署实例？',
    a: '标准专业版按单套私有化部署、单组织计算，不限 Agent 数量，建议 50 人以内团队使用。更多组织或更高并发可按需增购，具体以商务沟通为准。',
  },
  {
    q: '可以先试用再购买吗？',
    a: '当然。你可以直接按开源版文档在本地或内网 Docker Compose 部署体验完整功能，也可以预约演示，我们基于你的数据源做一次 30 分钟实机演示。',
  },
  {
    q: '是否提供发票与合同？',
    a: '支持公对公合同与增值税发票，支持对公转账。企业版可配合完成采购流程、安全评估材料与私有化交付验收。',
  },
];

export const DATA_SOURCES = [
  'PostgreSQL',
  'MySQL',
  'Oracle',
  'SAP HANA',
  'ClickHouse',
  'Hive',
  'SQL Server',
  'SQLite',
  'Excel / CSV',
  'MinIO',
  'Redis',
  'OpenAI',
  'Anthropic',
  'DeepSeek',
  '通义千问',
  '智谱 GLM',
  'MCP',
];

export const SCENARIOS = [
  {
    icon: 'chart',
    title: '经营分析',
    desc: '自然语言对比区域营收、毛利与同比，定位异常门店并生成经营周报。',
    ask: '华东和华南 Q3 销售额对比，找出下滑最严重的渠道并给出建议',
  },
  {
    icon: 'wallet',
    title: '财务与成本',
    desc: '按科目、成本中心拆解费用结构，实时追踪预算执行差异。',
    ask: '今年各成本中心差旅费用同比变化，超预算 10% 的有哪些？',
  },
  {
    icon: 'boxes',
    title: '供应链与库存',
    desc: '滞销库存、周转天数、缺货风险一次问清，减少人工拉表。',
    ask: '列出周转天数超过 60 天且近 30 天无动销的 SKU 与库存金额',
  },
  {
    icon: 'users',
    title: '销售与客户',
    desc: '客户分层、复购与流失预警，直接产出可执行清单。',
    ask: '找出近 90 天未复购、客单价下降超 20% 的 KA 客户',
  },
  {
    icon: 'cpu',
    title: '研发效能',
    desc: '工单、缺陷、发布与资源用量统一分析，量化团队效能。',
    ask: '统计各项目组近 6 周缺陷关闭时长与发布成功率',
  },
  {
    icon: 'shield',
    title: '风控与合规',
    desc: '异常交易、权限与操作审计数据关联分析，线索可追溯。',
    ask: '筛选上月非工作时间大额操作记录并关联操作人与审批单',
  },
];

export const TOOLS = [
  { name: '安全计算器', desc: 'AST 安全求值，只允许白名单数学表达式', tag: 'calc' },
  { name: '统计分析', desc: 'CSV / JSON / 文本统计与 3σ 异常检测', tag: 'stats' },
  { name: 'HTTP GET', desc: '内置 SSRF 防护的受控外部请求', tag: 'http' },
  { name: '工作区文件', desc: '路径越界防护的读写与文件列举', tag: 'file' },
  { name: '报告落盘', desc: 'Markdown 报告生成、归档与在线分享', tag: 'report' },
  { name: '知识库检索', desc: '业务口径、模板与规范语义检索', tag: 'knowledge' },
  { name: 'Skill 规范', desc: '按需查询技能参数 schema 与规范', tag: 'skill' },
  { name: 'MCP 代理', desc: '调用已注册 MCP Server 的 tools/call', tag: 'mcp' },
];

export const FAQ_TOPICS: { q: string; a: string; to: string }[] = [
  {
    q: '语义 SQL 和可执行 SQL 有什么区别？',
    a: '语义 SQL 用业务语言描述「算什么」，便于核对口径；系统再结合目标数据库方言、真实库表与字段映射翻译为可执行 SQL，经只读校验后真实查询。两步都展示在界面中。',
    to: '/product/dataagent',
  },
  {
    q: 'Hive 数据量很大，怎么处理？',
    a: 'Hive 仅支持离线迁移到 ClickHouse：可按分区字段与起止范围、或指定分区值导入，支持分区级覆盖替换；同时设置保留最近 N 个分区和保留分区范围，导入完成后自动清理过期分区。',
    to: '/product/dataagent',
  },
  {
    q: '业务口径怎么让模型理解？',
    a: '每张表可维护数据描述与中文字段词典（中文名、类型、主键、业务口径），再配合企业知识库中的指标规范，模型在生成 SQL 前会先读取这些上下文。',
    to: '/product/dataagent',
  },
  {
    q: '不想让 AI 直接操作生产库怎么办？',
    a: '所有连接均为只读权限，后端另有 SQL 只读闸门（仅放行单条 SELECT / WITH）、授权表与字段白名单、最多 500 行返回上限；可在独立只读账号或从库上接入。',
    to: '/product/dataagent',
  },
  {
    q: '除了数据问答，它还能做哪些事？',
    a: '通用 Agent 能自主拆解多步任务、调用计算/统计/HTTP/文件读写等工具，在隔离沙箱中编写执行代码，并输出可下载、可分享的 Markdown 分析报告。',
    to: '/product/agent',
  },
  {
    q: '如何接入企业已有的工具与系统？',
    a: '通过注册 MCP Server 暴露标准化工具并做工具粒度授权，通过 Skill 管理可复用能力规范；知识库沉淀指标口径与报告模板，Agent 执行时按需检索。',
    to: '/product/gateway',
  },
  {
    q: '支持哪些大模型，能自由切换吗？',
    a: '通过统一网关接入 OpenAI 兼容与 Anthropic 协议的多家厂商，支持多 Key 池与故障转移；每个 Agent 可独立绑定模型，仪表盘可观测成本与延迟。',
    to: '/product/gateway',
  },
  {
    q: '部署复杂吗？需要准备哪些组件？',
    a: '可一键 Docker Compose 启动 PostgreSQL / MySQL、Redis、MinIO、ClickHouse、API、Worker 与 Web 全套服务，也可完全私有化部署在内网。',
    to: '/pricing',
  },
];
