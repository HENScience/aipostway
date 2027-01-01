# AIPostway

面向企业内部使用的 AI 大模型网关与 Agent 平台。通过简单配置模型厂商信息，即可统一接入多家大模型；内置**数据分析 DataAgent** 与**通用 Agent** 双能力，配合模型网关、MCP 与 Skill、企业知识库、任务审计、API/CLI 以及用户·角色·组织授权能力，让企业内部数据与知识真正被 Agent 用起来。

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](./LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](./backend/pyproject.toml)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.8-3178C6.svg)](./frontend/package.json)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED.svg)](./docker-compose.yml)

---

## 核心能力

| 模块 | 说明 |
| --- | --- |
| **仪表盘** | 模型请求量、Token 消耗、成本估算、平均延迟、Agent 任务成功率与应用统计 |
| **模型配置** | 单一模块整合厂商/Key 与网关调用：多厂商接入（OpenAI 兼容 / Anthropic）、多 API Key 池（权重、探活、故障转移）、模型目录同步与增删改、在线调试、流式 SSE、调用日志、三层限流与 Token 计量 |
| **Agents** | **一个 Agent，两种形态都强**：既是**数据分析 DataAgent**（对话即取数、真实 SQL 查库出结论），也是**通用 Agent**（自主规划、调用工具、交付报告）。DataAgent 侧：文件上传自动入 ClickHouse，或只读直连 PostgreSQL / MySQL / Oracle / SAP HANA / ClickHouse / SQL Server / SQLite，Hive 数仓按分区离线迁移；表模型 + 中文字段词典 + 数据描述让模型懂业务口径；两阶段语义 SQL（口径 SQL → 方言翻译 → 只读闸门与表白名单校验）真实查询并给出结果表。通用侧：LangGraph 驱动的 `推理 ↔ 真实工具执行` 循环，内置计算、统计分析、HTTP、文件读写、报告落盘、知识库、Skill 与 MCP 工具，隔离沙箱执行。统一采用 Claude Code 式 SSE 流式轨迹、会话管理与上下文压缩、失败重试、报告归档 MinIO 在线预览/下载/分享、按会话与状态筛选的任务审计 |
| **MCP 与 Skill** | MCP Server 注册与 `tools/list` 拉取、工具粒度授权；Skill 参数 schema 管理 |
| **企业知识库** | 知识库与文档元数据管理（当前为页面骨架，解析/抽词/Embedding/向量检索后续实现） |
| **API 与 CLI** | 自动生成 OpenAPI 文档；`X-API-Key` 出站凭证；配套 CLI 工具 |
| **组织与权限** | RBAC 权限点 + 资源级授权（`resource_grants`），覆盖 Agent、知识库等资源 |

## Agent 能力：数据分析 DataAgent × 通用 Agent

> 一个 Agent 同时具备**数据分析专家**与**通用智能体**两种能力，无需按类型分流：有问题就问、有数据就查、要报告就出。

### 数据分析 DataAgent：对话即取数，结论有据可查

| 能力 | 说明 |
| --- | --- |
| **多源数据接入** | 上传 Excel / CSV / JSON / TXT 自动解析入 ClickHouse（同名文件覆盖更新）；只读直连 PostgreSQL / MySQL / Oracle / SAP HANA / ClickHouse / SQL Server / SQLite；**Hive 数仓**支持离线迁移至 ClickHouse，可按分区范围或分区值导入、分区级覆盖替换，并设置保留最近 N 个分区/保留分区范围自动清理旧数据 |
| **懂业务的数据模型** | 每张接入表自动生成**表模型**，可维护数据描述与**中文字段词典**（字段中文名、类型、主键、源注释），让模型按企业业务口径理解数据，而不是靠猜列名 |
| **两阶段语义 SQL** | 模型先按中文业务口径生成**语义 SQL**，再结合目标库方言（PostgreSQL / MySQL / Oracle / SAP HANA / ClickHouse / SQL Server / SQLite）翻译为可执行 SQL，方言差异自动适配 |
| **真实只读查询** | 数据库连接级只读 + SQL 只读闸门（仅放行单条 `SELECT` / `WITH`）+ 授权表与字段白名单 + 行数上限（≤500），数字来自真实查询结果，附带执行 SQL 与结果表格，**不编造数据** |
| **结果可视与可追溯** | 数据预览支持条件筛选与分页；查数结果直接以表格呈现，SQL 两步展示（语义 SQL / 可执行 SQL）便于业务与技术人员核对 |

### 通用 Agent：能规划、会用工具、可交付

- **自主多步推理**：基于 LangGraph 的 `推理 ↔ 真实工具执行` 完整循环（OpenAI `tools` / Anthropic `tool_use` Function Calling），按需拆解任务、调用工具、纠偏重试，而非单轮问答。
- **真实工具集**：安全计算器、CSV/JSON/文本统计分析、HTTP GET（SSRF 防护）、工作区文件读写、报告落盘、知识库检索、Skill 规范查询，以及已注册 MCP Server 的 `tools/call` 代理。
- **隔离代码沙箱**：bubblewrap / Landlock 内核级隔离 + 降权运行 + 断网 + 超时熔断，数据分析代码只在任务专属沙箱中执行。
- **可交付的报告**：Markdown 报告自动归档 MinIO 对象存储，对话框右侧直接预览、下载与分享，链接不暴露存储路径。
- **接近编码工具的对话体验**：SSE 流式执行轨迹，步骤可折叠展开思考 / 调用 / 结果明细；多轮会话、自动命名、上下文压缩、编辑重发与失败轮次「从此处重试」。

### 为什么选 AIPostway 的 Agent

| 对比维度 | 通用对话机器人 / 传统 BI | AIPostway Agent |
| --- | --- | --- |
| **数据怎么来** | 只聊天没有数据，或只能看固定报表 | 上传文件 / 直连 7 类数据库 / Hive 离线迁移，统一进平台受控查询 |
| **模型懂不懂业务** | 只看到英文列名，口径靠用户解释 | 表模型 + 中文字段词典 + 数据描述 + 业务知识库，口径即上下文 |
| **答案可信度** | 容易凭空生成数字 | 语义 SQL → 方言 SQL → 只读闸门 → 白名单校验，真实查库、SQL 可核对 |
| **能否办完事** | 只会输出文字 | 多步规划 + 真实工具 + 沙箱执行 + 报告落盘，一次对话交付结果 |
| **企业可控性** | 黑盒调用、难以审计 | Agent / 数据源 / 数据表模型全部可视化配置，任务轨迹逐步回放、审计可查，报告分享可控 |
| **模型选择** | 绑定单一厂商 | 多厂商多 Key 统一网关接入，按 Agent 绑定模型，成本与延迟可观测 |

> 实现细节见 [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) 与 [docs/PRD.md](./docs/PRD.md)。

## 技术栈

| 层次 | 技术 | 版本基线 |
| --- | --- | --- |
| 前端 | React + TypeScript + Vite + React Router + TanStack Query | React 18 / TS 5.8 / Vite 6 |
| 后端 | Python + FastAPI + LangGraph + LangChain Core | Python 3.12+ / FastAPI 0.115 |
| 包管理 | `uv` + `pyproject.toml` + `uv.lock` | 后端依赖统一由 uv 管理 |
| 数据库 | PostgreSQL（含 pgvector）/ MySQL 8 / SQLite（仅本地开发） | SQLAlchemy 2.0 async + Alembic |
| 缓存与队列 | Redis 7.2（滑动窗口限流、缓存、Redis Stream 任务队列） | 本地开发可切换内存实现 |
| 对象存储 | MinIO（Agent 报告 Markdown 归档与 presigned 链接） | 本地开发可关闭并回退本地磁盘 |
| 部署 | Docker Compose（Windows 推荐 WSL2） | `postgres` / `redis` / `minio` / `api` / `worker` / `web` |

## 目录结构

```text
AIPostway/
├── backend/                 # FastAPI 后端（uv 管理依赖）
│   ├── app/                 # 按功能分组的 router / service / repository 分层
│   ├── alembic/             # 数据库迁移脚本
│   ├── pyproject.toml
│   ├── uv.lock
│   └── Dockerfile
├── frontend/                # React + TS 前端
│   ├── src/pages/           # 7 个一级页面 + Agents 对话/设置审计二级页 + 登录页
│   ├── src/components/      # 布局、通用 UI、图表、可折叠阶段轨迹
│   ├── src/api/             # 类型化 API 客户端、SSE 流客户端
│   ├── nginx.conf
│   └── Dockerfile
├── cli/aipostway.py         # 命令行工具
├── web_site/                # 产品官网（Git 子模块 → 私有仓库 aipostway-website）
├── docs/
│   ├── ARCHITECTURE.md      # 技术架构基线（防偏移约束）
│   └── PRD.md               # 产品功能说明基线
├── docker-compose.yml
├── .env.example             # 环境变量模板（真实 .env 禁止提交）
├── start-docker.bat         # Windows Docker Compose 一键启动脚本
├── LICENSE                  # Apache License 2.0
└── README.md
```

---

## 快速开始

> 克隆仓库时请一并拉取子模块（`web_site` 产品官网为独立私有仓库 `aipostway-website`，需要对应仓库访问权限）：
>
> ```bash
> git clone --recurse-submodules https://github.com/HENScience/aipostway.git
> # 已克隆但未拉取子模块时：
> git submodule update --init --recursive
> ```

默认管理员账号：`admin@aipostway.com` / `Admin@123456`（**首次公网部署后请立即修改**）。

### 方式一：Docker Compose 部署（推荐）

一键启动 PostgreSQL(pgvector) + Redis + MinIO + API + Worker + Nginx Web 全套服务。

#### Windows

前置条件：安装 [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/)，并启用 **WSL2** 后端，确保 Docker 引擎已运行。

直接双击项目根目录的 **`start-docker.bat`**，或在终端执行：

```bat
start-docker.bat
```

脚本会自动完成：定位 `docker compose` → 检查 Docker 引擎 → 未配置镜像加速时自动为 Docker Desktop 写入国内镜像源（备份原 `daemon.json` 为 `.bak` 并等待引擎重载）→ 缺失 `.env` 时从 `.env.example` 创建并生成随机 `JWT_SECRET`、`AIPOSTWAY_SECRET_KEY` 与数据库密码 → 以项目名 **`aipostway`** 执行 `docker compose up -d --build` → 打印服务状态与访问地址。脚本正文采用 **GBK 编码 + `chcp 936` + CRLF 换行**，双击执行中文不乱码；主逻辑由 `call :main` 调用，顶层无条件 `pause`，执行完成或失败后均保留窗口，便于查看结果。

> 国内网络若无法直连 Docker Hub（`auth.docker.io` 超时），可手动在 Docker Desktop → Settings → Docker Engine 的 `daemon.json` 中加入 `"registry-mirrors": ["https://docker.m.daocloud.io", "https://docker.1ms.run"]`；脚本也会自动补齐该配置。

如需同时启动可选 MySQL 实例：

```bat
start-docker.bat --mysql
```

> 说明：`--mysql` 会额外启动独立的 MySQL 容器（映射 3306）；默认 `api` / `worker` 仍连接 PostgreSQL。若要将主库切换为 MySQL，需调整 `docker-compose.yml` 中 `api`/`worker` 的 `DB_HOST` 与 `.env` 中的 `DB_DIALECT=mysql`。

#### Linux / macOS

前置条件：安装 Docker Engine + Docker Compose v2。

```bash
cp .env.example .env

# 生成随机安全密钥（不要用模板中的占位值）
sed -i "s|replace-with-random-64-char-secret|$(openssl rand -hex 32)|" .env
sed -i "s|replace-with-generated-fernet-key|$(openssl rand -base64 32 | tr '+/' '-_')|" .env
sed -i "s|DB_PASSWORD=change-me|DB_PASSWORD=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 20)|" .env

docker compose up -d --build
docker compose ps
```

#### 访问地址与常用命令

Compose 项目名固定为 `aipostway`（`docker-compose.yml` 顶层 `name: aipostway`，Windows 脚本另设 `COMPOSE_PROJECT_NAME=aipostway`），容器统一命名为 `aipostway-postgres-1`、`aipostway-redis-1`、`aipostway-minio-1`、`aipostway-api-1`、`aipostway-worker-1`、`aipostway-web-1`，网络 `aipostway_default`、数据卷 `aipostway_*`。

| 服务 | 地址 |
| --- | --- |
| 管理台 Web | http://localhost:8080 |
| API 文档（Swagger） | http://localhost:8080/docs（Nginx 转发至后端，无需重复登录） |
| ReDoc | http://localhost:8080/redoc |
| OpenAPI Schema | http://localhost:8080/openapi.json |
| PostgreSQL | `localhost:5432` |
| Redis | `localhost:6379` |
| MinIO S3 API / 控制台 | `localhost:9000` / `localhost:9001`（默认 `minioadmin` / `minioadmin`） |
| ClickHouse HTTP | `localhost:8123`（上传的 Excel/CSV 导入此处，`aipostway_data` 库） |

```bash
docker compose logs -f api          # 查看 API 日志
docker compose logs -f worker       # 查看 Agent Worker 日志
docker compose restart api          # 重启 API
docker compose down                 # 停止并移除容器（数据卷保留）
docker compose down -v              # 停止并删除数据卷（清空数据，谨慎使用）
```

---

### 方式二：本地部署（Windows）

适合开发调试，使用 SQLite 文件数据库 + 内存 Redis，**无需安装 PostgreSQL / Redis / Docker**。

前置条件：

- Python 3.12 ~ 3.13
- Node.js 18+ 与 npm
- `uv`（Python 包管理器）

安装 `uv`（任选其一）：

```powershell
# 方式 A：官方安装脚本
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# 方式 B：通过 pip
python -m pip install uv
```

**第 1 个终端：启动后端**

```powershell
cd D:\works\AIPostway\backend
uv sync --frozen

$env:ENV = "local"
$env:DB_DIALECT = "sqlite"
$env:REDIS_MEMORY = "true"
$env:CORS_ORIGINS = "http://localhost:5173,http://localhost:8080"

uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**第 2 个终端：启动前端**

```powershell
cd D:\works\AIPostway\frontend
npm install
npm run dev
```

浏览器打开 **http://127.0.0.1:5173/login** 登录。Vite 开发服务器已将 `/api` 代理至 `http://127.0.0.1:8000`，登录、网关调用、Agent 任务等全部可用。

> 本地数据保存在 `backend/aipostway_local.db`，Agent 报告保存在 `backend/storage/reports/`，与 Docker 容器数据不互通。

若使用 **Git Bash**，环境变量写法为：

```bash
cd /d/works/AIPostway/backend
ENV=local DB_DIALECT=sqlite REDIS_MEMORY=true \
CORS_ORIGINS=http://localhost:5173,http://localhost:8080 \
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

### 方式三：本地部署（Linux / macOS）

同样使用 SQLite + 内存 Redis 快速启动。

前置条件：

```bash
# 安装 uv
curl -LsSf https://astral.sh/uv/install.sh | sh

# 确认 Python 3.12+、Node.js 18+ 可用
python3 --version
node --version
```

**第 1 个终端：后端**

```bash
cd backend
uv sync --frozen

ENV=local DB_DIALECT=sqlite REDIS_MEMORY=true \
CORS_ORIGINS=http://localhost:5173,http://localhost:8080 \
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**第 2 个终端：前端**

```bash
cd frontend
npm install
npm run dev
```

浏览器打开 **http://127.0.0.1:5173/login**。

#### 本地连接真实 PostgreSQL 与 Redis（可选）

如需在本地开发时验证 PostgreSQL / Redis 链路，可先启动基础设施：

```bash
docker run -d --name aipostway-pg -p 5432:5432 \
  -e POSTGRES_USER=aipostway -e POSTGRES_PASSWORD=aipostway -e POSTGRES_DB=aipostway \
  pgvector/pgvector:pg16

docker run -d --name aipostway-redis -p 6379:6379 redis:7.2-alpine
```

然后以非 local 模式启动后端（需先执行迁移）：

```bash
cd backend
uv sync --frozen
export ENV=development
export DB_DIALECT=postgresql
export DB_HOST=127.0.0.1
export DB_PORT=5432
export DB_USER=aipostway
export DB_PASSWORD=aipostway
export DB_NAME=aipostway
export REDIS_URL=redis://127.0.0.1:6379/0
export REDIS_MEMORY=false
export JWT_SECRET=$(openssl rand -hex 32)
export AIPOSTWAY_SECRET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')
export CORS_ORIGINS=http://localhost:5173

uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## 环境变量说明

模板见 `.env.example`，敏感值请勿提交到版本库（`.env` 已在 `.gitignore` 中）。

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ENV` | `development` | `local` 允许自动建表与种子数据；`production` 强制校验安全配置并关闭 `/docs` |
| `DB_DIALECT` | `postgresql` | `postgresql` / `mysql` / `sqlite`（SQLite 仅限本地开发） |
| `DB_HOST` / `DB_PORT` | `postgres` / `5432` | 数据库地址（Docker 内为服务名） |
| `DB_USER` / `DB_PASSWORD` / `DB_NAME` | `aipostway` / `change-me` / `aipostway` | 数据库凭据 |
| `REDIS_URL` | `redis://redis:6379/0` | Redis 连接串 |
| `REDIS_MEMORY` | `false` | 内存缓存/队列开关，生产必须为 `false` |
| `JWT_SECRET` | 占位值 | JWT 签名密钥，生产必须替换为强随机值 |
| `AIPOSTWAY_SECRET_KEY` | 占位值 | Fernet 密钥，用于加密厂商 API Key（32 字节 url-safe base64） |
| `CORS_ORIGINS` | `http://localhost:8080,...` | 允许的前端来源，逗号分隔 |
| `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` | `admin@aipostway.com` / `Admin@123456` | 首次启动创建的默认管理员 |
| `STORAGE_DIR` | `/app/storage` | Agent 报告本地副本与上传文件存储目录（MinIO 不可用时作为回退） |
| `MINIO_ENABLED` | `true` | 是否将 Agent 报告上传至 MinIO；关闭后仅写本地磁盘 |
| `MINIO_ENDPOINT` | `minio:9000` | MinIO S3 端点（不含 http://） |
| `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | `minioadmin` / `minioadmin` | MinIO 访问凭据 |
| `MINIO_BUCKET` | `aipostway-reports` | 报告存储桶（不存在时自动创建） |
| `MINIO_SECURE` | `false` | 是否使用 HTTPS 连接 MinIO |
| `CLICKHOUSE_HOST` / `CLICKHOUSE_PORT` / `CLICKHOUSE_DB` | `clickhouse` / `8123` / `aipostway_data` | 上传文件导入的 ClickHouse 服务 |
| `CLICKHOUSE_USER` / `CLICKHOUSE_PASSWORD` | `aipostway` / `change-me` | ClickHouse 凭据（生产必须修改） |
| `RATE_LIMIT_RPM` | `600` | 网关每分钟请求限流阈值 |
| `AGENT_MAX_STEPS` | `8` | Agent 最大执行轮次 |
| `UPSTREAM_TIMEOUT_SECONDS` | `120` | 上游模型请求超时（秒） |

生成合法密钥：

```bash
# JWT_SECRET
openssl rand -hex 32

# AIPOSTWAY_SECRET_KEY（Fernet）
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 数据库迁移

```bash
cd backend
uv run alembic upgrade head
```

- `0001_init`：创建全部业务表。
- `0002_pgvector`：仅在 PostgreSQL 下启用 `vector` 扩展，增加 `embedding_vec vector(1536)` 与 HNSW 索引（为后续知识库向量检索预留）。

## API 与 CLI

### API

Docker 模式下从「API 与 CLI」页点击 OpenAPI /docs 或 ReDoc，即可直接打开后端接口文档（Nginx 将 `/docs`、`/redoc`、`/openapi.json` 转发至 API 服务，不会跳回登录页；非生产环境生效）。本地开发模式下后端 8000 端口同样提供 Swagger / ReDoc。

Agent 任务支持 SSE 流式订阅 `GET /api/v1/agents/tasks/{task_id}/stream`，按阶段增量返回 `status / step / done` 事件；按 Agent 查询历史审计可使用 `GET /api/v1/audit/tasks?agent_id={agent_id}`。

出站调用使用在「用户角色组织 → API Key」中创建的凭证（仅创建时返回一次明文，数据库仅存 SHA256 哈希）：

```bash
curl -X POST http://localhost:8000/api/v1/gateway/chat/completions \
  -H "X-API-Key: <your-api-key>" \
  -H "Content-Type: application/json" \
  -d '{"model":"<your_model>","messages":[{"role":"user","content":"你好"}]}'
```

### CLI

`cli/aipostway.py` 仅依赖 `httpx`。Docker 模式默认连接 `http://localhost:8080`；本地开发模式需设置 `AIPOSTWAY_BASE_URL=http://127.0.0.1:8000`。

```bash
export AIPOSTWAY_BASE_URL=http://127.0.0.1:8000   # Docker 模式可省略

python cli/aipostway.py login --email admin@aipostway.com --password Admin@123456
python cli/aipostway.py models
python cli/aipostway.py chat -m <your_model> -p "分析上季度销售趋势"
python cli/aipostway.py agent --id <agent_id> --input "生成季度经营分析报告"
python cli/aipostway.py task --id <task_id>
python cli/aipostway.py audit
```

登录后令牌保存在 `~/.aipostway/config.json`（权限 `0600`）；也支持 `AIPOSTWAY_API_KEY` 或 `AIPOSTWAY_TOKEN` 环境变量免登录调用。

## 文档与设计基线

- [docs/PRD.md](./docs/PRD.md)：产品功能说明、页面清单与验收口径
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)：技术架构、数据模型、安全与演进防线
- 产品设计稿（Ardot）：https://ardot.tencent.com/file/763153453629876

## 已知边界

- 平台已移除本地演示模型及所有 `mock-` 前缀模型：使用前必须在「模型配置」中接入 OpenAI 兼容或 Anthropic 厂商、填入真实 API Key 并同步/新增模型，再在创建 Agent 时绑定该模型；未绑定模型的 Agent 无法执行任务。
- MinIO 官方 Docker Hub / Quay 镜像已于 2025 年下架或限制匿名拉取，Compose 使用社区同源构建 `coollabsio/minio:RELEASE.2025-10-15T17-29-55Z`；如需迁移至自建 S3 兼容存储，只需调整 `MINIO_*` 环境变量。
- 企业知识库当前为**页面骨架**：支持知识库与文档元数据管理，解析、关键词/实体/事件抽取、Embedding 与向量入库尚未实现，`search_knowledge` 工具仅检索已有分块，不提供虚假检索结果。
- `ENV=local` 仅用于开发冒烟，生产环境请使用 Docker Compose 或真实 PostgreSQL/Redis，并替换全部默认密钥与管理员密码。
- Windows 本地直接运行需 Python 3.12+ 与 Node.js 18+；生产与团队部署推荐 Docker Desktop（WSL2）或 Linux 服务器。

## 开源协议

本项目基于 **[Apache License, Version 2.0](./LICENSE)** 开源，允许商用、修改、分发与私有部署，并提供明确的专利授权。使用、复制与分发时请保留 `LICENSE` 文件及版权/归属声明；修改过的文件需注明变更。

```text
Copyright 2026 AIPostway Contributors

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
```
