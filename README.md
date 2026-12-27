# AI 智能体 + MES 生产管理平台

一个面向制造企业的全栈管理系统，将 **LangGraph 智能体**、**RAG 知识库** 与 **MES 生产管理** 结合：

- 在 AI 工作台通过自然语言查询生产工单、设备台账、报工数据；
- 写操作（新建 / 修改 / 关闭工单）执行前暂停并等待人工确认；
- 上传企业内部文档构建知识库，回答带引用来源；
- 提供生产工单、设备台账、生产报工、首页统计与 RBAC 角色权限管理。

详细设计见 [docs/技术架构设计.md](docs/技术架构设计.md)。

## 功能特性

| 模块 | 能力 |
| --- | --- |
| AI 工作台 | 多会话管理、SSE 流式输出、工具调用过程展示、写操作确认、知识库引用 |
| 智能体编排 | LangGraph 状态图、意图路由、Function Calling 工具循环、规则兜底 |
| 知识库 | PDF / DOCX / MD / TXT 解析、清洗、切片、向量化、向量 + 关键词双路召回、RRF 融合、可选重排 |
| 生产工单 | 列表筛选、新建、编辑、状态流转、指派、历史记录、删除 |
| 设备台账 | 设备状态管理、维修记录、增删改 |
| 生产报工 | 报工记录、累计完工校验 |
| 系统管理 | 角色权限配置、用户管理、重置密码、启用 / 禁用 |
| 认证与权限 | JWT 访问令牌 + 刷新令牌、目录 / 菜单 / 按钮三级权限、行级数据范围 |
| 主题与布局 | 浅色 / 暗色模式、响应式布局、登录页视觉与动画 |

## 界面预览

| 登录页 | 首页统计 |
| --- | --- |
| ![登录页](src/assets/yanshi/1image.png) | ![首页统计](src/assets/yanshi/2image.png) |
| **AI 工作台** | **知识库管理** |
| ![AI 工作台](src/assets/yanshi/3image.png) | ![知识库管理](src/assets/yanshi/4image.png) |

**生产工单**

![生产工单](src/assets/yanshi/5image.png)

## 技术栈

**前端**

- Vue 3、TypeScript、Vite 7
- Element Plus、TailwindCSS 4、SCSS
- Pinia、Vue Router
- `@pureadmin/table`、`@pureadmin/descriptions`、`@pureadmin/utils`
- markdown-it、DOMPurify、Shiki

**后端**

- Python 3.12、FastAPI、Uvicorn
- SQLAlchemy 2.0 Async、Alembic、Pydantic v2
- PostgreSQL + pgvector（生产）、SQLite（本地测试）
- LangGraph、langchain-core、langchain-openai
- llama-index-core、pdfplumber、python-docx
- PyJWT、pwdlib[argon2]、tenacity

**部署**

- Docker、Docker Compose、Nginx

## 架构概览

```text
浏览器（Vue 3 SPA）
  │ 同源 HTTP / SSE
  ▼
Nginx（静态资源 + /api 反向代理）
  ▼
FastAPI
  ├─ auth / conversations / runs / knowledge / mes / system
  ├─ agent：LangGraph 状态图（意图路由 → 工具循环 / 生成）
  └─ knowledge：解析 → 切片 → 向量化 → 混合检索 → 重排
  │
  ├─ PostgreSQL + pgvector（业务数据 + 向量）
  ├─ 本地文件卷（知识库原始文档）
  └─ DeepSeek（对话 / 路由）、DashScope（embedding / rerank）
```

## 目录结构

```text
.
├── src/                    # 前端源码
│   ├── api/                # 接口与类型
│   ├── components/         # 通用组件与 AiChat 聊天组件
│   ├── router/             # 路由与权限过滤
│   ├── store/              # Pinia 状态
│   ├── utils/              # HTTP、SSE、鉴权等
│   └── views/              # 登录、AI、MES、系统管理、首页
├── server/                 # 后端源码
│   ├── app/
│   │   ├── api/            # 路由层
│   │   ├── services/       # 业务层
│   │   ├── models/         # ORM 模型
│   │   ├── schemas/        # Pydantic 模型
│   │   ├── core/           # 配置、安全、权限、限流
│   │   ├── agent/          # 智能体编排、工具、提示词
│   │   ├── knowledge/      # 文档解析、切片、向量化、检索、重排
│   │   └── db/             # 会话与种子数据
│   ├── alembic/            # 数据库迁移
│   └── tests/              # pytest 测试
├── deploy/nginx/           # Nginx 配置
├── docs/技术架构设计.md     # 技术架构设计文档
├── compose.yaml            # Docker Compose 编排
├── Dockerfile              # 前端镜像
└── package.json
```

## 本地开发

### 环境要求

- Node.js 20+
- pnpm
- Python 3.12+
- PostgreSQL 16 + pgvector（完整知识库检索需要；仅本地基础联调可使用 SQLite）

### 1. 启动后端

```bash
cd server

# 创建虚拟环境
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -e ".[dev]"

# 复制并修改配置
cp .env.example .env
```

编辑 `server/.env`，至少配置：

- `DEEPSEEK_API_KEY`：对话与意图路由
- `DASHSCOPE_API_KEY`：知识库向量化（本地无 Key 时 `EMBEDDING_PROVIDER=auto` 会使用假向量联调）
- 数据库连接：生产使用 `postgresql+asyncpg://...`；本地快速体验可沿用示例中的 SQLite

初始化数据库并启动：

```bash
alembic upgrade head
uvicorn app.main:app --port 8000
```

> 本地 SQLite 场景也可设置 `DB_AUTO_CREATE=true` 自动建表；完整知识库检索需 PostgreSQL + pgvector。

### 2. 启动前端

```bash
pnpm install
pnpm dev
```

默认访问地址：`http://localhost:8848`。

开发环境下 Vite 会将 `/api`、`/login`、`/refresh-token`、`/get-async-routes` 代理到 `http://127.0.0.1:8000`。

也可以一条命令同时启动前后端：

```bash
pnpm dev:all
```

> `dev:all` 使用 `server/.venv` 中的 Python，请先按上文创建虚拟环境并安装依赖。

## Docker Compose 启动

```bash
# 1. 准备后端环境变量
cp server/.env.docker.example server/.env.docker

# 2. 修改 server/.env.docker 中的密码、JWT_SECRET 与模型 Key

# 3. 构建并启动
docker compose up -d --build
```

服务说明：

| 服务 | 说明 | 访问 |
| --- | --- | --- |
| `db` | PostgreSQL 16 + pgvector | 仅容器网络内访问 |
| `api` | FastAPI，启动时自动执行数据库迁移 | 容器内 `8000` |
| `web` | 前端静态资源 + Nginx 反向代理 | 本机 `http://127.0.0.1:8080` |

公开部署时请前置 Caddy 或 Nginx 配置域名与 HTTPS，不要直接暴露后端端口。

常用命令：

```bash
docker compose ps             # 查看服务状态
docker compose logs -f api    # 查看后端日志
docker compose restart api    # 重启后端
docker compose down           # 停止并删除容器（保留数据卷）
docker compose down -v        # 警告：同时删除数据卷，等于清空数据库
```

## 环境变量

后端配置位于 `server/app/core/config.py`，示例见 [server/.env.example](server/.env.example)。

### 基础配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `APP_ENV` | `development` | `development` / `test` / `production` |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/ai-p0.db` | 异步数据库连接串；生产必须为 PostgreSQL |
| `DB_AUTO_CREATE` | `true` | 是否启动时自动建表；生产建议关闭并使用迁移 |
| `JWT_SECRET` | 本地默认值 | JWT 签名密钥；生产必须为 32 位以上随机字符串 |
| `ACCESS_TOKEN_MINUTES` | `120` | 访问令牌有效期（分钟） |
| `REFRESH_TOKEN_DAYS` | `7` | 刷新令牌有效期（天） |
| `ALLOWED_HOSTS` | `*` | 允许的 Host，逗号分隔；生产建议配置域名 |

### 默认账号

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | `admin` / `admin123456` | 管理员账号 |
| `COMMON_USERNAME` / `COMMON_PASSWORD` | `common` / `common123456` | 普通用户账号 |

> 默认账号仅用于本地演示。生产环境启动时会校验密码强度，必须设置 12 位以上且非默认值的强密码。

### 模型与知识库

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 空 | DeepSeek API Key |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容接口地址 |
| `DEEPSEEK_CHAT_MODEL` | `deepseek-flash` | 对话模型 |
| `ROUTER_MODEL` | 空 | 意图路由模型，留空复用对话模型 |
| `ROUTER_TIMEOUT_SECONDS` | `8` | 路由超时时间 |
| `CHAT_TEMPERATURE` | `0.3` | 生成温度 |
| `CHAT_MAX_TOKENS` | `2048` | 最大输出 token |
| `RUN_TIMEOUT_SECONDS` | `60` | 单次运行超时 |
| `AGENT_MAX_TOOL_ROUNDS` | `3` | 最大工具调用轮数 |
| `HISTORY_MAX_TURNS` | `10` | 历史对话保留轮数 |
| `HISTORY_MAX_CHARS` | `6000` | 历史对话字符上限 |
| `DASHSCOPE_API_KEY` | 空 | 通义 embedding / rerank API Key |
| `EMBEDDING_PROVIDER` | `auto` | `auto` / `dashscope` / `fake`；生产禁止 `fake` |
| `EMBEDDING_MODEL` | `text-embedding-v3` | 向量模型 |
| `EMBEDDING_DIM` | `1024` | 向量维度 |
| `UPLOAD_DIR` | `./data/uploads` | 知识库文件存储目录 |
| `MAX_UPLOAD_MB` | `20` | 单文件上传上限 |
| `RERANK_ENABLED` | `false` | 是否启用重排 |
| `RERANK_MODEL` | `gte-rerank-v2` | 重排模型 |

知识库切片、召回、RRF 与重排阈值等完整配置见 [server/.env.example](server/.env.example)。

前端环境变量位于 `.env*`：

| 变量 | 说明 |
| --- | --- |
| `VITE_PORT` | 开发服务器端口，默认 `8848` |
| `VITE_API_PROXY_TARGET` | 开发代理的后端地址，默认 `http://127.0.0.1:8000` |
| `VITE_ROUTER_HISTORY` | 路由模式，默认 `hash` |
| `VITE_PUBLIC_PATH` | 静态资源基础路径 |

## 智能体与知识库

**智能体编排**

- 意图路由：`chat` / `knowledge` / `mes_query` / `mes_write`，模型结构化输出，失败回退关键词规则。
- 工具调用：工单查询 / 创建 / 修改 / 关闭、设备查询、报工查询，按账号权限动态暴露。
- 写操作确认：写工具执行前通过 LangGraph `interrupt` 暂停，前端确认后恢复，拒绝则不执行。
- 流式协议：SSE 返回文本增量、工具事件、引用、暂停确认、token 用量与错误。

**知识库**

- 支持 PDF、DOCX、Markdown、TXT；PDF 自动清理页眉页脚与页码，扫描件会提示不支持。
- 默认切片 700 字符、重叠 110 字符，优先在句末断开。
- 检索采用向量 + 关键词双路召回，经 RRF 融合后可选重排，最终取 Top K。
- 回答中实际引用的来源通过 `citation` 事件返回并持久化。

更多细节见 [docs/技术架构设计.md](docs/技术架构设计.md) 第 4、5 章。

## 权限模型

- 权限码格式：`模块:资源:动作`，例如 `mes:workorder:create`、`system:role:manage`。
- 权限点分三级：目录 → 菜单 → 按钮。
- 用户关联一个或多个角色，角色拥有权限码与数据范围（`all` / `own_or_assigned`）。
- `admin` 角色拥有通配权限 `*:*:*`。
- 前端通过路由 `meta.auths`、`meta.roles` 与 `v-perms` 控制菜单和按钮；后端接口通过权限依赖再次校验。
- 生产工单等业务数据按数据范围过滤，AI 工具复用同一套业务规则。

## 开发检查

前端：

```bash
pnpm typecheck
pnpm exec eslint <改动文件> --max-warnings 0
pnpm lint:stylelint
pnpm build
```

后端：

```bash
cd server
.venv/Scripts/python.exe -m pytest -q
```

## 部署注意事项

- 生产环境必须设置 `APP_ENV=production`，并配置强随机 `JWT_SECRET`、强密码、PostgreSQL 与真实模型 Key。
- 前端与后端通过 Nginx 同源部署；SSE 代理需关闭缓冲并延长超时。
- 定期备份 PostgreSQL 数据与 `uploads` 数据卷。
- 当前智能体暂停状态与运行取消使用进程内存储，按单 API Worker 部署设计；多实例部署前需替换为共享存储。
- 上传文件默认保存在本地目录，多实例部署需改为对象存储。

## 开源协议

本项目采用 [Apache License 2.0](LICENSE) 开源，使用时必须保留版权、许可与来源声明，详见 [NOTICE](NOTICE) 与 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)。

本项目前端基于 [pure-admin-thin](https://github.com/pure-admin/pure-admin-thin) 二次开发，原项目采用 MIT 协议，其版权与许可声明已保留在 [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) 中。
