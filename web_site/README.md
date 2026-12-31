# AIPostway 产品官网（web_site）

面向推广与获客的独立产品网站，与主项目代码完全分离，可单独租用服务器通过 Docker Compose 部署。

- **前端**：React 18 + TypeScript + Vite + React Router（深色科技风，响应式）
- **后端**：Python 3.12 + FastAPI + SQLAlchemy Async
- **数据库**：MySQL 8.4
- **部署**：Docker Compose（`web` Nginx + `api` FastAPI + `mysql`）

## 页面结构

| 路由 | 说明 |
| --- | --- |
| `/` | 首页：Hero 产品演示、能力 Bento、三大核心能力 Tab、指标、场景、版本预览、FAQ、CTA |
| `/product/dataagent` | 数据分析 DataAgent 详情：四步可信链路、接入矩阵（文件 / 7 类库直连 / Hive 离线迁移）、语义层、安全防线、角色收益 |
| `/product/agent` | 通用 Agent 详情：推理循环、8 个内置工具、隔离沙箱、报告交付、MCP / Skill / 知识库扩展 |
| `/product/gateway` | 模型网关与扩展：多厂商、Key 池、限流计量、MCP、部署拓扑 |
| `/pricing` | 版本与价格（方案来自 MySQL，可在库中维护）、版本对比表、采购 FAQ |
| `/contact` | 预约演示：表单提交到后端写入 MySQL，返回工单编号 |

> 页脚中的联系方式 `contact@aipostway.com` 为占位信息，上线前请替换为真实邮箱；如需备案号，可在 `frontend/src/components/Footer.tsx` 的版权行补充。

## 快速开始

```bash
cd web_site
cp .env.example .env        # 修改 MYSQL_PASSWORD / ADMIN_TOKEN 等
docker compose up -d --build
```

启动后访问 **http://localhost:8088**（端口由 `.env` 中 `WEB_PORT` 控制）。

```bash
docker compose ps                 # 查看容器状态
docker compose logs -f api        # 查看 API 日志
docker compose down               # 停止（数据卷保留）
docker compose down -v            # 停止并清空数据库（谨慎）
```

### 子路径以外（国内服务器）注意

- 页面字体使用系统字体栈（不依赖 Google Fonts / 外部 CDN），Nginx 自带 gzip 与静态资源长缓存。
- 首次启动 API 会自动建表（`leads` / `subscribers` / `page_views` / `plans`）并写入默认三个价格方案，无需手工执行 SQL。
- 生产环境请把 `WEB_PORT` 改为 `80`（或由宿主机 Nginx 反代到 `8088` 并配置 HTTPS 证书）。

## 后端接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（含 MySQL 连通性） |
| GET | `/api/plans` | 价格方案列表（前端动态拉取，失败回退内置方案） |
| POST | `/api/leads` | 提交预约演示 / 联系线索，写入 `leads` 表 |
| POST | `/api/subscribe` | 邮箱订阅产品动态，写入 `subscribers` 表（重复邮箱幂等） |
| POST | `/api/track` | 匿名页面访问埋点，写入 `page_views` 表 |
| GET | `/api/admin/leads` | 查看线索列表，请求头 `X-Admin-Token: <ADMIN_TOKEN>` |
| GET | `/api/admin/stats` | 线索 / 订阅 / 访问统计（近 7 天趋势、热门页面） |
| GET | `/api/docs` | Swagger 文档（生产环境建议通过防火墙限制） |

示例：

```bash
# 预约
curl -X POST http://localhost:8088/api/leads \
  -H 'Content-Type: application/json' \
  -d '{"name":"王经理","email":"wang@example.com","company":"示例科技","plan":"pro","message":"想了解 Hive 迁移"}'

# 查看线索与统计
curl -H 'X-Admin-Token: change-me-admin-token' http://localhost:8088/api/admin/leads
curl -H 'X-Admin-Token: change-me-admin-token' http://localhost:8088/api/admin/stats
```

安全与防刷：所有写接口按客户端 IP 做固定窗口限流（默认 600 秒 30 次，可通过环境变量调整），对公开字段做长度与格式校验并返回中文提示；MySQL 默认仅绑定 `127.0.0.1`，公网无需暴露 3306。

## 修改价格方案

方案存在 MySQL `plans` 表中，直接改库即可生效（刷新页面）：

```sql
UPDATE plans SET price = '¥16,800', price_unit = '起 / 年', tagline = '...' WHERE code = 'pro';
-- features 为 JSON 数组
UPDATE plans SET features = JSON_ARRAY('...', '...') WHERE code = 'community';
```

## 本地开发

```bash
# 终端 1：后端（本地调试可用 SQLite 或指向已有 MySQL）
cd web_site/backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export DATABASE_URL="mysql+aiomysql://aipostway:change-me@127.0.0.1:3307/aipostway_site?charset=utf8mb4"
uvicorn app.main:app --reload --port 8001

# 终端 2：前端（Vite 已把 /api 代理到 127.0.0.1:8001）
cd web_site/frontend
npm install
npm run dev        # http://127.0.0.1:5174
npm run build      # 类型检查 + 生产构建
```

## 目录结构

```text
web_site/
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py          # FastAPI 入口、建表与种子、异常中文化
│       ├── config.py        # 环境变量配置
│       ├── database.py      # MySQL async engine / session
│       ├── models.py        # leads / subscribers / page_views / plans
│       ├── schemas.py       # 请求响应校验
│       ├── seed.py          # 默认价格方案
│       ├── ratelimit.py     # 内存固定窗口限流
│       └── routers/         # public.py / admin.py
└── frontend/
    ├── Dockerfile
    ├── nginx.conf           # SPA 回退、/api 反代、gzip、缓存
    ├── index.html
    ├── package.json
    └── src/
        ├── App.tsx / main.tsx / api.ts / content.ts / usePlans.ts
        ├── components/      # Nav（含产品 Mega Menu）、Footer、CTA、FAQ、Reveal、visuals
        ├── pages/           # Home / DataAgent / GeneralAgent / Gateway / Pricing / Contact / NotFound
        └── styles/          # base.css / home.css / pages.css
```

## 扩展提示

- 新增详情页：在 `src/pages` 添加组件，在 `App.tsx` 注册路由，并在 `content.ts` / `components/Nav.tsx` 增加入口即可。
- 线索通知：可在 `backend/app/routers/public.py` 的 `create_lead` 落库后接入邮件 / 企业微信机器人 webhook。
- 上线 HTTPS：推荐宿主机 Nginx 或云负载均衡终止 TLS 后转发到 `WEB_PORT`，或为 `web` 服务挂载证书并扩展 `nginx.conf` 的 443 server 块。
