# AIPostway 产品技术架构文档

> 文档版本：v1.0（基线）｜更新日期：2026-12-29
> 本文是 AIPostway 的技术约束基线，后续所有研发、评审与变更须以本文为准；任何偏离必须通过 ADR（架构决策记录）评审后修订本文，禁止代码层面 silently 偏移。

---

## 1. 项目定位与边界

AIPostway 是面向**企业内部**的统一 AI 大模型网关与应用平台。企业只需在平台上配置模型厂商信息（Base URL、API Key 等），即可统一获得：

- 多厂商模型的统一接入、路由、计量与审计；
- 通用 Agent 与用户自定义 Agent 的任务编排、工具调用与报告产出；
- MCP / Skill 能力扩展；
- 企业知识库（页面先行，检索与向量化后续实现）；
- 面向开发者的 REST API 与 CLI；
- 用户、角色、组织三级权限与资源授权。

**明确边界（v1.0）**：

| 范围内 | 范围外 |
| --- | --- |
| 企业内部单租户部署，多组织/多部门逻辑隔离 | 面向公网的 SaaS 多租户计费平台 |
| 模型网关代理 + Agent 编排 + 审计 + 权限 | 自研模型训练/微调 |
| 知识库页面与管理 API 骨架 | 完整 RAG 检索、实体/事件抽取流水线（后续里程碑） |
| PostgreSQL(pgvector) 向量存储 | 直接绑定商业向量数据库 SDK（通过抽象层后续替换） |

---

## 2. 总体架构

```mermaid
flowchart TB
  subgraph Clients["接入层"]
    Web["React + TS 管理台"]
    CLI["AIPostway CLI"]
    SDK["企业业务系统 (OpenAPI)"]
  end

  subgraph Edge["网关层"]
    Nginx["Nginx / Ingress<br/>TLS · 限流 · 静态资源"]
  end

  subgraph API["应用服务层 · FastAPI (ASGI)"]
    Auth["认证与授权<br/>JWT + Refresh + RBAC + Org"]
    Router["API Router<br/>请求校验 · 请求ID · 限流"]
    Gateway["模型网关<br/>Provider Adapter · Key Pool · 熔断 · 计量"]
    Agent["Agent 引擎<br/>LangGraph · LangChain · Tool/MCP/Skill"]
    Audit["审计与统计<br/>任务轨迹 · Token 账单 · 报告产物"]
    KB["企业知识库<br/>v1: 页面与元数据管理"]
    Admin["配置管理<br/>厂商/模型/用户/组织/角色"]
  end

  subgraph Async["异步层"]
    Worker["任务 Worker (独立进程)<br/>Agent 长任务 · 报告生成 · 文档解析"]
    Scheduler["定时任务<br/>Key 探活 · 模型列表同步 · 指标聚合"]
  end

  subgraph Data["数据层"]
    DB[("PostgreSQL 16 + pgvector<br/>或 MySQL 8.0")]
    Redis[("Redis 7<br/>缓存 · 限流 · 刷新令牌 · 任务队列")]
    Storage[("MinIO 对象存储<br/>报告 Markdown · 本地卷回退")]
  end

  Providers["外部模型厂商<br/>OpenAI / Anthropic / DeepSeek / 通义 / 智谱 / 自定义 OpenAI 兼容端点"]
  MCPServers["外部 MCP Server / Skill 包"]

  Web --> Nginx
  CLI --> Nginx
  SDK --> Nginx
  Nginx --> Router
  Router --> Auth
  Router --> Gateway
  Router --> Agent
  Router --> Audit
  Router --> KB
  Router --> Admin
  Gateway --> Providers
  Agent --> Gateway
  Agent --> MCPServers
  Agent -->|入队| Redis
  Worker -->|消费| Redis
  Worker --> Agent
  Worker --> DB
  Worker --> Storage
  Scheduler -->|同步模型列表 / 探活| Gateway
  API --> DB
  API --> Redis
```

### 2.1 分层原则（不可偏移）

采用 **按功能组织 + 三层架构**：

```
backend/app/
├── <feature>/                 # features: auth, models, gateway, agents, audit,
│   ├── router.py              #   mcp, skills, knowledge, stats, admin
│   ├── schemas.py             # 请求/响应 DTO，Pydantic v2 边界校验
│   ├── service.py             # 业务逻辑编排，禁止依赖 HTTP 请求/响应对象
│   └── repository.py          # 数据访问与外部调用，禁止 N+1 查询
├── core/                      # config, errors, logging, security, database, redis, middleware
├── shared/                    # 通用 DTO、分页、时间、常量
└── main.py                    # FastAPI 装配、 lifespan、优雅停机
```

- **控制器（router）**：只做鉴权依赖、请求解析、调用 service、响应格式化，不含业务规则。
- **服务层（service）**：承载全部业务规则，多步写入必须在同一事务内；通过依赖注入获取仓储。
- **仓储层（repository）**：只负责 SQL / Redis / 外部客户端访问，批量查询优先。
- **跨模块调用**：只允许 service → service，禁止 router → router 或 repository → service。

---

## 3. 技术栈与版本基线

| 层 | 选型 | 版本基线 | 理由 |
| --- | --- | --- | --- |
| 前端 | React + TypeScript + Vite + React Router + TanStack Query | React 18 / TS 5.8 / Vite 6 | 类型安全、生态成熟，适配后续复杂工作台；视觉令牌直接导出自 Ardot 产品图 |
| UI | Tailwind CSS + Lucide Icons + 自研设计系统令牌 | Tailwind 4 | 与 Ardot 设计稿令牌一一映射，避免样式漂移 |
| 后端 | Python + FastAPI + Uvicorn | Python 3.12 / FastAPI 0.115 | 原生异步 ASGI，支撑高并发流式代理 |
| 包管理 | uv + `pyproject.toml` + `uv.lock` | uv 0.14 | 依赖锁定、毫秒级解析，Docker 构建与本地环境完全一致 |
| 校验 | Pydantic v2 | 2.10 | 边界强校验，自动生成 OpenAPI |
| ORM/迁移 | SQLAlchemy 2.0 async + Alembic | 2.0 / 1.14 | 一套模型兼容 PostgreSQL / MySQL |
| Agent | LangChain + LangGraph | langchain 0.3 / langgraph 0.2 | 显式状态机、可持久化检查点、易审计 |
| 缓存/队列 | Redis | 7.2 | 限流、Key 状态、刷新令牌、轻量任务队列 |
| 对象存储 | MinIO（`coollabsio/minio` 社区同源构建） | RELEASE.2025-10-15 | Agent 报告 Markdown 归档与 presigned 链接，本地磁盘回退 |
| 数据库 | PostgreSQL 16 + pgvector（默认）；MySQL 8.0（可选） | — | PG 同时承载关系与向量；MySQL 通过 `DB_DIALECT` 切换 |
| 向量库 | pgvector（抽象 `VectorStore` 接口） | 0.8 | 后续可无侵入替换 Milvus/Qdrant/pgvector 独立实例 |
| 异步任务 | 独立 Worker 进程（基于 Redis Stream + Consumer Group） | — | 幂等、ACK、重试、死信队列（DLQ） |
| 认证 | JWT 短时效 Access Token + 服务端 Refresh Token | PyJWT 2.9 | 无状态访问 + 可撤销刷新，令牌不落 localStorage |
| 部署 | Docker Compose（Windows 通过 WSL2） | Compose v2 | 一键启动，环境一致 |

---

## 4. 核心子系统架构

### 4.1 模型配置与网关（Models & Gateway）

**厂商抽象**：所有厂商统一归一化为 OpenAI 兼容协议（`POST {base_url}/chat/completions`、`GET {base_url}/models`），非兼容厂商通过 Provider Adapter 转换请求/响应。

**多 API Key 池**：

- 每个厂商可配置多个 Key，每个 Key 独立记录 `status(active|cooling|disabled)`、`fail_count`、`last_error`、`last_used_at`、`quota_remaining`；
- 选择策略：加权轮询 → 健康度过滤 → 冷却跳过 → 全部不可用时返回 503；
- 失败处理：连接失败 / 429 / 5xx 自动切换下一个 Key（最多重试 2 次，仅幂等请求）；401 / 403 将该 Key 置为 `disabled` 并告警；429 进入指数退避冷却；
- 定时探活与模型列表自动拉取：`GET /models` 成功即同步 `model_catalog`，支持人工修改模型别名、上下文长度、单价、启停状态。

**统一请求链路**：

```
鉴权/权限 → 参数校验 → 租户/应用限流(Redis) → 模型授权校验 → Key 选择
→ 上游调用(流式 SSE 透传) → Token 计量(usage) → 写入调用日志/审计 → 返回
```

**计量口径**：`prompt_tokens + completion_tokens + total_tokens`；上游未返回 usage 时按字符数估算并标记 `estimated=true`。单价由模型配置 `input_price_per_1k` / `output_price_per_1k` 计算成本，统一使用 ¥（CNY）。

### 4.2 Agent 引擎（Agents）

**LangGraph 状态机**：

```mermaid
stateDiagram-v2
  [*] --> Reason: 接收任务，构造 system + user 上下文
  Reason --> ToolCall: 模型返回 tool_calls(Function Calling)
  Reason --> Answer: 模型不再请求工具，直接输出最终答复
  ToolCall --> Observe: Tool Invoker 真实执行内置工具/MCP tools/call
  Observe --> Reason: 将真实 tool 结果回灌对话历史(≤max_steps)
  Answer --> Done: 落盘 + 写审计
  ToolCall --> Failed: 不可恢复异常
  Observe --> Failed: 工具错误不可恢复
  Failed --> [*]
  Done --> [*]
```

- **不预设固定阶段**：步骤数量与顺序完全由模型自主决定（可 0 次工具直接回答，也可多轮连续调用多个工具）；每轮推理记为 `Think`，每次真实工具调用记为 `Tool`（含工具名、入参、真实输出），最终答复记为 `Report`。
- **Function Calling**：仅支持真实模型厂商；OpenAI 兼容协议使用 `tools/tool_choice=auto`，Anthropic 使用 `tools/tool_use` 并归一化。已移除本地演示模型与所有 `mock-` 前缀模型（迁移 `0003_remove_mock`），Agent 必须绑定真实模型方可执行任务。
- **会话与记忆隔离**（迁移 `0005_agent_sessions`）：`agent_sessions` 保存会话标题、压缩摘要 `summary` 与已压缩轮数 `compressed_task_count`；`build_context_messages` 仅从历史成功任务提取 `user/assistant` 问答文本，不注入任何 `tool`/`tool_calls` 消息；本次任务的工具消息带 `_task_id` 标记并在 `reason_node` 入口严格过滤；上下文超过模型预算时调用模型压缩较早问答为长期摘要，保留最近两轮原文；任务成功后调用 `auto_title_session` 为默认「新建会话」自动命名。
- **真实工具集**：`calculator`（AST 安全求值）、`analyze_text`（CSV/JSON/文本统计与 3σ 异常检测）、`http_get`（SSRF 防护）、`list_files` / `read_file`（工作区路径越界防护）、`get_table_models`（表模型、中文字段词典与数据库方言）、`query_data_table`（已加载库表受控只读条件查询）、`generate_semantic_sql`（按业务字段生成语义 SQL 并获取目标库方言与物理字段映射）、`query_dataset_sql`（翻译为可执行只读 SQL，经授权表/字段白名单校验后真实查询）、`save_report`、`search_knowledge`、`get_skill_spec` 及已注册 MCP Server 的 `tools/call`。
- **通用 Agent**：自主分析用户输入 → 按需调用真实工具获取证据 → 基于真实结果输出结构化 Markdown 报告。
- **自定义 Agent**：用户配置 system prompt、绑定模型、选择工具/MCP/Skill、上传数据文件或配置数据库表连接（只读账号），在沙箱中执行数据分析并生成报告。
- **数据接入与语义 SQL 查数**（迁移 `0010_agent_data_sources`、`0011_data_source_meta`）：页面按「上面数据源列表 → 创建数据集 → 下面数据表列表与维护」组织。上传 Excel/CSV/JSON/TXT 时真实解析并导入平台 **ClickHouse**（`aipostway_data` 库，表名为 agent+文件名确定性映射），同名文件再次上传直接覆盖式更新该 ClickHouse 表，并同步已创建表模型（保留用户维护的数据描述与字段中文）。数据库直连支持 ClickHouse / PostgreSQL / MySQL / Oracle（thin 直连）/ SAP HANA（hdbcli 直连）/ SQL Server / SQLite，凭据加密存储，保存前真实测试连通性；数据源表数量展示源库只读表数，`loaded_table_count` 展示平台已加载表模型数。**Hive 数仓**仅支持离线迁移导入 ClickHouse（迁移 `0014_agent_import_jobs`）：支持按表分区范围/分区值抽取、分区级覆盖替换，以及数据保留策略（保留最近 N 个分区与/或保留分区范围，导入后自动清理 ClickHouse 历史分区），任务由 Worker 后台异步分批写入并记录进度，中断后可重新发起。
- **可插拔方言层**（`backend/app/agents/sql_dialects.py`）：`BaseSqlDialect` 统一定义连接、目录、字段、只读查询与 SQL 闸门契约，各数据库以独立子类实现并注册到 `DIALECT_REGISTRY`；通用查询/分页/表描述逻辑与驱动解耦，新增数据库只需新增方言子类。所有方言连接级只读（PG `default_transaction_read_only=on`、MySQL 会话只读、SQLite `mode=ro`、ClickHouse `readonly=1`）+ SQL 只读闸门，仅放行单条 `SELECT`/`WITH`，禁止修改、删除等危险操作。
- **两阶段 SQL 推理**：用户提出查数问题时，模型先依据数据描述与业务字段中文词典调用 `generate_semantic_sql` 产出中文业务口径的「语义 SQL」，并获取目标数据源的数据库类型、方言规则与物理字段映射；再调用 `query_dataset_sql` 生成对应数据库方言的可执行只读 SQL，后端执行只读闸门、授权表与字段白名单校验、行数上限（≤500）后真实查询。系统提示词与 `get_table_models` 均明确标注每个数据源的数据库类型与方言差异。字段中文与数据描述仅存于平台 `agent_resources.meta_json.field_meta`，绝不回写源端数据库。
- **本地代码沙箱**（`app/agents/sandbox.py`）：任务专属目录 `storage/sandbox/{task_id}/`；优先 bubblewrap 命名空间，回退 Landlock 内核文件/网络隔离（ABI >= 4，单文件只读权限位 `READ_FILE=0x4`、目录 `EXECUTE|READ_FILE|READ_DIR=0xD`）；叠加 uid/gid 10001 降权、no_new_privs、rlimit、超时熔断与命令黑名单；沙箱 `PATH` 指向 `/app/.venv/bin`，共享后端虚拟环境，镜像预装 `openpyxl`/`pandas`/`reportlab`/`matplotlib`/`pillow`/`python-docx` 等常用报告与数据分析包，默认断网不允许 pip 安装；报告链接统一通过 `GET /api/v1/audit/tasks/{task_id}/report` 访问（URL 不暴露存储后端）。
- **状态持久化**：LangGraph Checkpointer 写入数据库，支持断点续跑与全过程回放；每一步的 `thought / action / observation / tokens / latency` 写入 `agent_step` 表供审计。
- **长任务执行与流式输出**：POST `/api/v1/agents/tasks` 创建任务立即返回 `task_id`（202），由独立 Worker 异步执行；前端订阅 SSE `GET /api/v1/agents/tasks/{task_id}/stream` 按阶段增量接收 `status / step / done` 事件（`title / thought / action / observation / tokens / latency_ms / status / round / tool_name`）。步骤原地从 `running` 更新为 `done/error` 时会按内容签名再次推送增量更新，`done` 事件回传完整终态步骤，避免报告已生成但轨迹仍显示「执行中」。SSE 端点直接增量读取数据库，兼容本地内存模式与 Docker 独立 worker 进程，不依赖进程内事件总线；审计查询 `GET /api/v1/audit/tasks?agent_id=...` 支持按 Agent 过滤历史任务。
- **失败任务重试与递归上限**：`POST /api/v1/agents/tasks` 支持 `retry_of_task_id`，仅允许重试同会话内 `failed` 任务；`memory._retry_cutoff` 沿重试链回溯到最初的失败任务，将其创建时间作为历史问答上下文截止时间，避免中间失败重试时把后续轮次当作前置上下文。LangGraph `ainvoke` 传入 `config.recursion_limit = max(50, (max_steps + 3) * 2 + 10)`，每轮推理占 2 个图节点；`GraphRecursionError` 捕获后转为中文提示并计入审计失败记录。
- **执行中暂停与追加要求**：`POST /api/v1/agents/tasks/{task_id}/cancel` 通过 Redis 标记暂停，worker 在推理/工具边界检查并安全收束（终态 `failed`，保留已完成轨迹，可直接从此处重试）；`POST /api/v1/agents/tasks/{task_id}/append` 将用户执行中补充的新要求写入 Redis 列表（`aipostway:task_append:{task_id}`），`graph._inject_appended_instructions` 在下一轮 `reason_node` 入口原子取走并作为 `user` 消息注入模型上下文，同时生成「追加要求：…」轨迹，任务结束时清理残留指令。
- **报告文件别名链接**：所有报告签名 URL（`/api/v1/audit/tasks/{id}/report?sig=...` 与 `/api/v1/audit/reports/file/{filename}?sig=...`）在最终答复、工具轨迹与审计详情中统一显示为「报告文件链接」别名（`sanitize_report_markdown` 压缩 Markdown 链接标签，前端 `ReportMarkdown`/`renderLinkedText` 强制别名渲染），点击仍打开带签名的真实文件；报告文档正文由 `strip_report_self_links` 剥离指向当前文档自身的链接与目录路径，平台在答复区外单独提供报告文件链接。
- **报告文件签名链接**：`create_report_link_token` 生成绑定 `task_id`、2 小时有效的 HMAC JWT 签名（`type=report_link`），报告 URL 形如 `/api/v1/audit/tasks/{task_id}/report?sig=...`；`_report_principal` 校验签名后授予该文件的只读访问，供浏览器新标签页打开/下载，避免内存态 Access Token 丢失导致 UNAUTHORIZED。历史轨迹与工具输出中的 `reports/xxx.md` 路径由 `sanitize_report_paths` / `sanitize_report_markdown` 统一改写为绑定文件名的签名链接 `/api/v1/audit/reports/file/{filename}?sig=...`（`create_report_file_token` / `decode_report_file_token`），`list_files` 与 `read_file` 对报告目录直接返回 `file_url`，系统提示词禁止最终答复输出目录路径。
- **模型输出清洗与文本工具调用兼容**（`app/core/text_clean.py`）：兼容不返回标准 `tool_calls` 的 OpenAI 兼容模型，把正文中 `<tool_call>NAME<param_key>k</param_key><param_value>v</param_value></tool_call>` 解析为真实工具调用并重新进入 ReAct 循环；清除 `@image#N:`、`@long-text:`、`<long_text_quote>` 等泄漏控制符；若最终答复仍含未解析标记或超长原始 URL 列表，自动注入纠错提示继续推理，收束阶段仅基于真实工具观测生成结论。`http_get` 按 `Content-Type`/`<meta charset>` 解码 GBK/GB18030，JSON 保留原始结构，URL 超过 2000 字符或上游断连时返回可执行的中文提示。

### 4.3 MCP 与 Skill 能力

- **MCP**：登记 MCP Server 连接（stdio / streamable HTTP），拉取 `tools/list`；MCP 不写入 Agent 配置，由对话输入框按任务选择（存入 `agent_tasks.options_json`），执行时实时拉取工具清单并注入，避免第三方函数名变更后配置失效；调用经统一 Tool Invoker，记录入参、出参、耗时与错误。
- **Skill**：Skill 为可复用能力包（提示词模板 + 脚本 + 依赖声明），上传后登记版本、参数 schema 与授权范围；Agent 在规划阶段按描述匹配并在沙箱调用。
- 两者共用 `tool_registry` 统一抽象，Agent 不感知底层差异。

### 4.4 企业知识库（Knowledge，v1.0 仅页面与元数据）

v1.0 交付：知识库 CRUD、文件元数据与上传占位、授权配置、页面骨架（明确标注"解析/抽取/向量化即将上线"）。
后续流水线契约（预留接口，不在本期实现）：

```
上传文件 → 解析(文本/PDF/表格) → 分块 → 关键词/实体/事件抽取
→ Embedding(调用已配置模型) → 写入 VectorStore(pgvector) → Agent 检索挂载
```

`VectorStore` 接口定义于 `backend/app/knowledge/vector_store.py`，后续替换专业向量库只需新增实现并切换配置，不改业务代码。

### 4.5 审计、统计与可观测

- **请求级**：`request_id` 贯穿网关与 Agent 全链路，结构化 JSON 日志（不含密钥、令牌、隐私正文）；
- **调用日志**：`gateway_call_log` 记录模型、应用、用户、Token、耗时、状态、上游错误码，仪表盘按时间窗口聚合；
- **任务审计**：`agent_task` + `agent_step` 保存完整执行轨迹与结果文档引用，支持回放与下载；
- **指标**：活跃用户/应用数、请求量、成功率、P95 延迟、Token 消耗与成本趋势、模型/厂商分布、Agent 任务成功率。

### 4.6 认证、授权与组织模型

- **身份**：`User` 属于 `Organization`（可多组织成员），通过 `Membership` 关联 `Role`；
- **RBAC**：内置角色 `super_admin / org_admin / developer / analyst / viewer`，支持自定义角色与细粒度权限点 `resource:action`（如 `agent:run`、`model:configure`、`knowledge:manage`）；
- **资源授权**：Agent、知识库、MCP Server、Skill、应用 API Key 均支持按组织/角色/用户授予 `use / edit / admin`；
- **API Key（出站调用凭证）**：企业系统通过 `X-API-Key` 调用网关与 Agent，Key 仅以哈希存库、支持范围与配额限制、可随时吊销。

---

## 5. 数据模型（核心表）

> 统一字段：`id (UUID)`、`created_at`、`updated_at`、`created_by`、`is_deleted`（软删除）；所有业务表带 `org_id` 做逻辑隔离。

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `organizations` | name, code, status | 组织/部门 |
| `users` | email, password_hash, status, mfa_enabled | 用户 |
| `memberships` | user_id, org_id, role_id | 用户-组织-角色 |
| `roles` / `permissions` | code, name / resource, action | RBAC |
| `resource_grants` | resource_type, resource_id, principal_type, principal_id, level | 资源级授权 |
| `api_keys` | name, key_hash, prefix, scopes, quota, expires_at | 面向调用方的 API Key |
| `providers` | name, base_url, protocol, status, config_json | 模型厂商 |
| `provider_keys` | provider_id, encrypted_key, status, fail_count, cooling_until | 厂商多 Key 池 |
| `model_catalog` | provider_id, model_name, display_name, context_length, max_output_tokens, context_source, output_source, input_price, output_price, enabled | 模型目录；长度按上游元数据/内置规格/默认值探测并记录来源，`max_output_tokens` 控制单次输出/报告上限 |
| `apps` | name, org_id, rate_limit_rpm, token_quota | 调用方应用 |
| `gateway_call_log` | request_id, org_id, app_id, user_id, model_id, prompt_tokens, completion_tokens, cost, latency_ms, status, error_code | 计量与审计 |
| `agents` | type(general/custom), name, description, model_id, system_prompt, config_json, status | Agent 定义 |
| `agent_data_sources` | agent_id, name, db_type, host, port, database, username, encrypted_password, masked_password, file_path, meta_json, status, last_error, last_checked_at | Agent 数据源（ClickHouse / PostgreSQL / MySQL / Oracle / SAP HANA / Hive / SQL Server / SQLite / 兼容旧本地文件），凭据加密保存，仅用于只读探测与查询；Hive 在 meta_json 记录迁移到 ClickHouse 的表清单 |
| `agent_import_jobs` | agent_id, source_id, job_type, status, progress, total_rows, imported_rows, config_json, summary_json, error_message, started_at, finished_at | Hive 离线迁移任务：记录抽取范围、进度与结果，Worker 后台执行、重启后回收中断任务 |
| `agent_resources` | agent_id, data_source_id, resource_type(file/db), name, uri, meta_json | 自定义 Agent 数据表；支持数据描述（meta_json.description，供模型判断是否采用）、字段类型/源注释抽取与 meta_json.field_meta 可编辑字段中文词典 |
| `agent_knowledge` | agent_id, title, source_type(pdf/md/manual), content, chunk_count, meta_json | Agent 专属知识模板与手动条目，供 `search_agent_knowledge` 检索 |
| `report_shares` | task_id, token, expires_at, revoked | 审计报告公开只读分享令牌（7 天有效） |
| `agent_tasks` | agent_id, status, input_json, output_doc_path, tokens, latency_ms, error | 任务 |
| `agent_steps` | task_id, step_no, phase, status, round, tool_name, title, thought, action, observation, tokens, latency_ms | 实时执行轨迹（running/done/error + 动态标题） |
| `mcp_servers` | name, transport, endpoint, status, tools_json | MCP Server |
| `skills` | name, version, description, package_path, schema_json | Skill |
| `knowledge_bases` | name, description, embedding_model_id, status | 知识库 |
| `knowledge_documents` | kb_id, file_name, file_path, parse_status, chunk_count | 文档（v1 元数据） |
| `kb_chunks` | kb_id, doc_id, content, embedding(vector), keywords, entities, events | 预留向量表（PG 启用 pgvector） |

**数据库兼容约束**：SQL 不依赖 PostgreSQL 专有语法；pgvector 列仅在 `DB_DIALECT=postgresql` 时由独立迁移启用，MySQL 环境跳过向量相关迁移；业务代码通过仓储接口隔离差异。

---

## 6. 高并发与可靠性设计

1. **全异步 I/O**：FastAPI 异步端点 + `httpx.AsyncClient` 连接池（按厂商配置 max_connections、keepalive），禁止在事件循环中执行阻塞调用；CPU 密集任务与 LangGraph 长任务下沉到 Worker。
2. **限流与背压**：Redis 滑动窗口实现「应用级 RPM / 组织级 TPM / 模型级并发」三层限流；超限快速返回 429，不排队拖垮上游。
3. **连接池与会话**：SQLAlchemy async pool（pool_size=20, max_overflow=30），请求内单 Session；批量统计使用聚合 SQL，严禁 N+1。
4. **缓存策略**：模型目录、厂商 Key 状态、权限快照缓存于 Redis，**一律设置 TTL（60–300s）并在写后主动失效**。
5. **任务幂等**：Worker 消费以 `task_id` 幂等键去重；失败按指数退避重试最多 3 次，超限进入死信队列 `aipostway:dlq` 并告警。
6. **流式转发**：SSE 逐块透传并实时累加 token 统计，连接断开时取消上游请求并落盘已消耗计量。
7. **可用性**：`/health`（存活）、`/ready`（DB/Redis 就绪）探针；Uvicorn 与 Worker 均实现 SIGTERM 优雅停机，等待在途请求与任务结算。

---

## 7. 安全与合规

- **密钥管理**：厂商 API Key 使用 `AIPOSTWAY_SECRET_KEY`（Fernet）加密落库，解密仅发生在网关调用内存；日志、错误响应、审计轨迹中**绝不出现密钥/令牌/请求正文敏感字段**。
- **认证**：Access Token 15 分钟，Refresh Token 7 天存于 Redis 可撤销；前端令牌存于内存 + HttpOnly Cookie，禁止 localStorage 与 URL 参数。
- **边界**：所有入参经 Pydantic 校验；文件上传限制类型、大小并做病毒/路径穿越检查；数据库表连接仅允许只读账号且做 SQL 白名单校验，禁止任意 SQL 执行。
- **SSRF**：厂商 Base URL、MCP Endpoint、数据源 URI 校验协议与内置网段黑名单。
- **Web**：CORS 显式来源（`CORS_ORIGINS` 环境变量），生产禁用 `*`；安全头（CSP、X-Content-Type-Options、Referrer-Policy、HSTS）；FastAPI 关闭 docs 开关由 `ENV=production` 控制；Swagger UI / ReDoc 静态资源本地托管于 `/apidocs`，经 Nginx 转发 `/docs`、`/redoc`、`/openapi.json`，避免外网 CDN 不可用导致空白页。

---

## 8. 部署方案（Docker Compose / WSL）

服务清单：

| 服务 | 镜像/构建 | 端口 | 说明 |
| --- | --- | --- | --- |
| `web` | 构建 `frontend/` + Nginx | 8080 | 静态资源与 API 反向代理 |
| `api` | 构建 `backend/` | 8000 | FastAPI 多 worker（默认 4） |
| `worker` | 同后端镜像，不同启动命令 | — | Agent 长任务与定时任务 |
| `postgres` | `pgvector/pgvector:pg16` | 5432 | 默认数据库 + 向量 |
| `mysql`（可选 profile） | `mysql:8.0` | 3306 | `DB_DIALECT=mysql` 时启用 |
| `redis` | `redis:7.2-alpine` | 6379 | 缓存/限流/队列 |

Windows 环境：**使用 WSL2 运行 Docker Compose**，在 WSL 发行版中 clone 项目并执行 `docker compose up -d --build`；不要把项目放在 `/mnt/c` 下（文件 IO 性能与文件监听问题），建议放在 WSL  home 目录；通过 `http://localhost:8080` 访问。

环境变量集中在根目录 `.env.example`（仅占位值），真实 `.env` 必须加入 `.gitignore` 且不提交。

---

## 9. 架构约束与演进防线（防偏移清单）

以下为**硬性约束**，PR / 代码评审逐项核对：

1. 不新增未在本架构中声明的中间件框架或 ORM；新增第三方依赖须先更新本文件与 `backend/pyproject.toml`，并执行 `uv lock` 更新 `backend/uv.lock` 后说明理由。
2. 控制器不得写业务逻辑；服务层不得导入 `fastapi.Request/Response`；仓储层不得依赖服务层。
3. 所有配置来自环境变量并在启动时集中校验、快速失败；禁止硬编码 URL、密钥、默认值外的连接串。
4. 数据库结构变更只能经 Alembic 迁移，禁止运行时自动建表（测试环境除外）。
5. 新增缓存必须设置 TTL 并实现写后失效；新增后台任务必须幂等 + 重试 + DLQ。
6. 向量存储仅通过 `VectorStore` 抽象访问，禁止业务代码直连 pgvector SQL；后续替换专业向量库不改上层。
7. 模型调用统一经 `GatewayService`，禁止 Agent / 知识库直接持有厂商 API Key 或直连外部模型端点。
8. 所有新端点必须继承统一鉴权、请求 ID、结构化错误与审计规范；前端必须处理 loading / 4xx / 5xx / 离线态。
9. 知识库 v1.0 仅交付页面与元数据管理，不得提前引入重型离线解析/向量化依赖影响交付节奏。
10. 本文件与 `docs/PRD.md`、`design/` 产品图三者保持一致；变更需同步更新三处。

---

## 10. 里程碑

| 阶段 | 交付内容 | 验收 |
| --- | --- | --- |
| M0 基线 | 架构文档、功能说明、Ardot 产品图 | 三份基线评审通过 |
| M1 平台骨架 | Docker Compose、认证/RBAC/组织、基础设施、前端布局与仪表盘 | 一键启动、健康检查通过、登录可用 |
| M2 模型网关 | 厂商/多 Key/模型同步/代理/计量/统计 | 配置厂商后可在「模型配置 → 模型调用调试」页签完成一次真实模型调用并产生统计 |
| M3 Agent 与审计 | 通用/自定义 Agent、任务轨迹与报告、MCP/Skill 注册 | 任务异步执行、阶段 SSE 流式输出、步骤可回放、报告可下载 |
| M4 开放能力 | REST API、CLI、OpenAPI 文档、API Key 授权 | 外部脚本可通过 API Key 调用模型与 Agent |
| M5 知识库深化 | 解析、关键词/实体/事件抽取、Embedding、pgvector 检索、Agent 挂载 | 检索召回可用，Agent 可引用知识库 |
