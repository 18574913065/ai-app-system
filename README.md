基于 [pure-admin-thin](https://github.com/pure-admin/pure-admin-thin) 二次开发。

## 后端目录结构

后端代码位于 `server/app/`，采用 FastAPI 分层结构：

```text
server/
├── app/
│   ├── main.py            # 应用入口，注册 5 个路由：auth / conversations / knowledge / mes / runs
│   ├── core/              # 基础设施
│   │   ├── config.py      # 配置项（数据库、DeepSeek 模型等）
│   │   ├── security.py    # JWT / 密码加密
│   │   ├── deps.py        # FastAPI 依赖注入（当前登录用户、DB 会话）
│   │   └── rate_limit.py  # 限流
│   ├── db/                # 数据库会话与初始化种子数据
│   ├── models/            # SQLAlchemy ORM 表模型
│   ├── schemas/           # Pydantic 请求/响应模型
│   ├── api/               # 路由层（Controller），负责收参、鉴权、调用 service
│   ├── services/          # 业务逻辑层（核心）
│   ├── agent/             # ★ AI 智能体核心
│   └── knowledge/         # ★ 知识库 RAG（解析、切片、向量化、检索、重排）
├── alembic/               # 数据库迁移脚本（versions/ 下按编号建表、改表）
├── tests/                 # pytest 测试
├── data/                  # 本地数据文件（知识库上传/解析文件等）
├── Dockerfile             # 容器构建
├── pyproject.toml         # 依赖与项目配置
├── alembic.ini            # Alembic 迁移配置
└── .env                   # 本地环境变量（含密钥，已 gitignore，不提交）
```

### 主要业务目录（MES）

业务逻辑与数据模型一一对应，MES 业务核心在 `app/services/mes.py`：

- `app/services/mes.py`：生产工单、设备台账、报工的业务逻辑（增删改查、状态流转、权限过滤）
- `app/models/mes.py`：`mes_work_orders`、`mes_production_logs`、`mes_equipment` 等表结构
- `app/api/mes.py`：MES 对外 HTTP 接口
- `app/schemas/mes.py`：MES 接口的入参/出参校验

其他业务：`app/api/auth.py`、`app/services/conversations.py`、`app/api/conversations.py` 对应登录和会话管理。

### AI 目录

AI 智能体本体在 `app/agent/`，两套编排可灰度切换（`AGENT_ENGINE`）：

- `app/agent/runtime.py`：旧链路，手写工具循环（`stream_agent`、关键词/正则强制查库）
- `app/agent/graph.py`：新链路，LangGraph 状态图（`stream_agent_graph`，路由 → 工具循环 → 生成），事件类型与旧链路一致
- `app/agent/llm.py`：DeepSeek 直连封装（旧链路用；`graph.py` 走 langchain-openai）
- `app/agent/tools.py`：工具注册表 `TOOL_REGISTRY`，将 MES 查询/写操作暴露给模型
- `app/agent/prompts.py`：系统提示词与规则

AI 配套部分：

- `app/knowledge/`：知识库 RAG 全流程（`parsing.py` 解析文档、`chunking.py` 切片、`embeddings.py` 向量化、`search.py` 检索入口、`retrieval.py` 双路召回 + RRF 融合、`rerank.py` 重排）
- `app/api/runs.py` + `app/services/runs.py`：AI 对话 SSE 流式接口（前端聊天入口），按 `AGENT_ENGINE` 选择 `runtime.py` 或 `graph.py`
- `app/models/conversation.py`：会话、消息、`tool_calls`、`runs` 记录表

### 一次 AI 提问的调用链路

```text
前端聊天
  → app/api/runs.py（鉴权、建 run、SSE，按 AGENT_ENGINE 选引擎）
    → app/services/runs.py（组装历史消息）
      → app/agent/graph.py 或 runtime.py（意图路由 + 工具循环）
        ├→ app/agent/tools.py → app/services/mes.py（真正查/改 MES 数据）
        ├→ app/agent/llm.py 或 langchain-openai（调用 deepseek-flash 流式生成）
        └→ app/knowledge/search.py（走知识库检索时，可切 retrieval.py 融合检索）
      → 写回 messages / tool_calls / runs 表
  → SSE 流式返回前端
```

### 灰度开关

| 环境变量 | 取值 | 作用 |
| --- | --- | --- |
| `AGENT_ENGINE` | `graph`（默认）/ `legacy` | LangGraph 状态图 / 手写工具循环 |
| `RETRIEVAL_ENGINE` | `fusion`（默认）/ `legacy` | 向量 + 关键词双路召回（RRF 融合）/ 纯向量召回 |

两条链路产出相同的 SSE 事件（`run.started`、`message.delta`、`tool.call`、`tool.result`、`citation`、`run.completed`、`run.error`），前端无需改动。

`graph` 引擎下写操作（新建/修改/关闭工单）执行前会通过 LangGraph `interrupt` 暂停，SSE 发出 `run.paused`（消息状态落库为 `paused`）；用户确认或取消后调用 `POST /api/ai/runs/{run_id}/resume`（body `{"decision": "accept" | "reject"}`）恢复执行，`legacy` 引擎保持直接执行。

## 前端目录结构

前端基于 pure-admin-thin（Vue 3 + TypeScript + Vite + Element Plus + Pinia），核心业务在 `src/` 下：

```text
src/
├── api/                   # 接口层
│   ├── ai.ts              # ★ AI 会话/SSE、知识库、MES 工单/设备/报工/首页统计接口
│   ├── routes.ts          # 动态路由接口
│   └── user.ts            # 登录、刷新 token、用户信息
├── components/
│   ├── AiChat/            # ★ AI 聊天组件
│   │   ├── ConversationList.vue   # 会话列表
│   │   ├── MessageItem.vue        # 单条消息（Markdown、工具调用、来源）
│   │   ├── MarkdownRenderer.vue   # Markdown 渲染 + 代码高亮
│   │   ├── ToolCallList.vue       # 工具调用卡片
│   │   ├── SourceList.vue         # RAG 引用来源
│   │   └── ChatInput.vue          # 输入、发送、停止
│   └── Re*                # pure-admin 封装组件（ReDialog/ReIcon/RePerms/RePureTableBar 等）
├── router/
│   ├── index.ts           # 路由入口
│   └── modules/
│       ├── ai.ts          # AI 智能体菜单（AI 工作台、知识库管理）
│       ├── mes.ts         # 生产管理菜单（生产工单、设备台账、生产报工）
│       ├── home.ts        # 首页
│       ├── remaining.ts   # 登录、错误页等基础路由
│       └── error.ts
├── store/modules/
│   ├── aiChat.ts          # ★ AI 会话/消息/流式状态
│   ├── user.ts            # 登录态、token、权限
│   ├── permission.ts      # 路由与菜单权限
│   └── ...                # app、multiTags、settings、epTheme 等
├── utils/
│   ├── sse.ts             # ★ fetch 版 SSE 客户端（支持 POST、JWT、abort）
│   ├── http/index.ts      # axios 封装（拦截器、token 刷新）
│   ├── auth.ts            # token 存取
│   └── ...
├── views/
│   ├── ai/
│   │   ├── chat/index.vue       # ★ AI 工作台
│   │   └── knowledge/index.vue  # ★ 知识库管理（管理员）
│   ├── mes/
│   │   ├── workorders.vue       # ★ 生产工单
│   │   ├── equipments.vue       # ★ 设备台账
│   │   └── reports.vue          # ★ 生产报工
│   ├── welcome/index.vue        # 首页（统计面板）
│   ├── login/index.vue          # 登录页（含演示账号快速登录）
│   ├── permission/              # 权限示例页
│   └── error/                   # 403 / 404 / 500
├── layout/                # 布局（侧边栏、顶栏、标签页、内容区）
├── directives/            # 自定义指令（v-perms 按钮权限等）
├── plugins/               # 插件注册
├── style/                 # 全局样式
├── assets/                # 静态资源（图标、登录页、状态图等）
├── config/                # 全局配置
└── main.ts
```

### 前端主要业务目录

- **AI 工作台**：`views/ai/chat/index.vue` + `components/AiChat/` + `store/modules/aiChat.ts` + `utils/sse.ts`，负责会话管理、流式消息、工具调用展示、引用来源
- **知识库管理**：`views/ai/knowledge/index.vue`，文档上传、状态轮询、预览、删除、重建索引（仅管理员）
- **生产工单**：`views/mes/workorders.vue`，工单列表、筛选、状态流转、指派、详情/历史
- **设备台账**：`views/mes/equipments.vue`，设备列表、状态（空闲/在用/维护）、维修记录
- **生产报工**：`views/mes/reports.vue`，按工单报工记录
- **首页统计**：`views/welcome/index.vue`，工单、设备等汇总面板
- **菜单与权限**：`router/modules/ai.ts`、`router/modules/mes.ts` 按 `meta.roles` 控制菜单；按钮权限用 `v-perms` / `<RePerms>`
- 接口统一在 `src/api/ai.ts`，类型定义与后端 `app/schemas/` 对应

总结：改业务规则看后端 `app/services/mes.py`；改 AI 行为、工具、模型或提示词看后端 `app/agent/`；改 AI 接口或知识库检索看后端 `app/api/runs.py`、`app/knowledge/`；前端改页面看 `src/views/`，改接口调用看 `src/api/ai.ts`，改 AI 聊天交互看 `src/components/AiChat/`、`src/store/modules/aiChat.ts`、`src/utils/sse.ts`。
