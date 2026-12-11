# 实施方案：在 pure-admin-thin 上搭建 AI 智能体（v2.4）

> 版本：v2.4　日期：2026-12-11
> 依据：多轮确认结果（FastAPI-only、DeepSeek + 通义、两个账号、普通用户只读）+ 项目现状核查（纯前端、mock 登录、静态路由 + `/get-async-routes`、`v-perms` 按钮权限）。
> v2.4 变更：补充 FastGPT / RAGFlow 评估结论（一期不采用）与 GitHub Pages 部署结论（不适用，不能替代 Nginx 与本机后端）。
> v2.3 变更：补齐 P0 联调页、取消接口、时区和本地无 Docker 验证约定；P0 生产配置仍使用 PostgreSQL，SQLite 仅用于本机认证/SSE 测试。
> v2.1 变更：业务模块由「通用工单」调整为 **MES 生产工单**；补充 WMS/MES 扩展路线；记录 DeepChat 选型结论（不采用）。
> v2.2 变更：部署确定为 **阿里云大陆节点 + 公网域名 + ICP 备案 + HTTPS**；Supabase 托管后端方案不采用（不能跑 FastAPI、数据出境、国内访问不稳定）。
> 原「可行性方案：在 pure-admin-thin 上搭建 AI 智能体.md」保留作调研记录；本文件中的决策以其为准。

---

## 1. 已确认前提

| 项         | 结论                                                            |
| ---------- | --------------------------------------------------------------- |
| 后端       | **只用 FastAPI**，不引入 Express / BFF                          |
| 场景       | 知识库问答 + **MES 生产工单**自动化（查单、建单、改状态、关单） |
| 业务数据   | 在 FastAPI 内新建 **MES 生产工单**模块，供 Agent 调用           |
| 后续扩展   | WMS/BOM/排产为后续模块，本期只留扩展边界                        |
| 模型       | DeepSeek 对话 + 通义 `text-embedding-v3` 向量化                 |
| 模型 Key   | DeepSeek 已就绪；通义 `text-embedding-v3` 约 1 周内到位         |
| 产品主数据 | 一期用文本快照，不建产品表；后续再接主数据                      |
| 规模       | 约 100 个内部用户，低并发，单租户                               |
| 形态       | 管理台内嵌页面，不做移动端、不做全屏聊天页                      |
| 账号       | 种子账号 `admin`（管理员）与 `common`（普通用户）               |
| 权限       | 普通用户只读，管理员可写；不做 HITL 审批弹窗                    |
| 知识库     | 仅管理员可上传/删除/重建；PDF/Word 为主，**不做 OCR**           |
| 部署       | **阿里云大陆节点（ECS/轻量）+ Docker Compose**                  |
| 访问方式   | **公网域名 + ICP 备案 + HTTPS**；前端一期与 FastAPI 同机 Nginx  |
| 备案主体   | **个人项目/演示**，个人主体备案即可；若转公司业务需改企业备案   |

---

## 2. 最终架构

```text
┌──────────────────────────────────────────────────────┐
│ 浏览器：pure-admin-thin（Vue 3 + Element Plus）       │
│  AI 工作台 / 知识库管理 / MES 生产工单                 │
│  SSE：fetch + ReadableStream + AbortController        │
└──────────────────────────┬───────────────────────────┘
                           │ HTTPS（公网域名）/ Vite proxy（开发）
┌──────────────────────────▼───────────────────────────┐
│ Nginx：静态资源 + 反向代理                            │
│  /api/*、/login、/refresh-token、/get-async-routes    │
│  SSE 路由关闭缓冲，读超时 3600s                       │
└──────────────────────────┬───────────────────────────┘
                           │ 内网 HTTP
┌──────────────────────────▼───────────────────────────┐
│ FastAPI（唯一后端）                                   │
│  鉴权 / 会话 / SSE / Agent / RAG / MES 工单 / 审计   │
└───────┬──────────────────────────┬───────────────────┘
        │                          │
  PostgreSQL + pgvector      DeepSeek API / 通义 DashScope
        │
  本地对象存储（uploads/，后续可换 OSS/MinIO）
```

**关键决策：**

- 没有 Express，FastAPI 直接承担原方案中 BFF 的鉴权、权限、审计职责。
- 前端不直连模型厂商，Key 只存在 FastAPI 环境变量中。
- 单租户：所有表不带 `tenant_id`，按 `user_id` 做数据隔离。
- 业务模块一期只做 **MES 生产工单**（产品、数量、产线、计划起止、状态）；WMS、BOM、排产只预留扩展边界，不预建空表。
- 会话双向交互少，用 SSE；取消用 `AbortController` + 独立 REST 接口。
- Agent 运行时**先用原生 async 工具调用循环**，不引入 LangGraph。当前只有两类场景、两个账号，原生循环更透明、依赖更少；后续出现多步审批、断点恢复再换。

---

## 3. 前后端接口契约

### 3.1 认证接口（必须兼容现有前端）

前端 `src/api/user.ts`、`src/utils/http/index.ts` 已经固定了这些契约，FastAPI 照此实现即可，登录页和用户 store 无需改动。

#### `POST /login`

```json
// request
{ "username": "admin", "password": "******" }

// response
{
  "success": true,
  "data": {
    "avatar": "",
    "username": "admin",
    "nickname": "管理员",
    "roles": ["admin"],
    "permissions": ["*:*:*"],
    "accessToken": "<jwt>",
    "refreshToken": "<opaque-token>",
    "expires": "2026/12/09 18:00:00"
  }
}
```

- `expires` 必须是前端 `new Date()` 可解析的字符串，统一用 `YYYY/MM/DD HH:mm:ss`；服务端按 `TOKEN_TIMEZONE`（默认 `Asia/Shanghai`）格式化，不能把无时区的 UTC 字符串直接交给浏览器解析。
- access token 有效期 2 小时，refresh token 7 天，刷新时轮换。
- `common` 账号返回 `roles: ["common"]`，`permissions: ["ai:chat:use", "ai:mes:read"]`。

#### `POST /refresh-token`

```json
// request
{ "refreshToken": "<opaque-token>" }
// response.data 只需 accessToken / refreshToken / expires
```

#### `GET /get-async-routes`

**必须实现**，否则登录后 `initRouter()` 会一直等不到结果。一期 AI 路由全部是静态路由，直接返回：

```json
{ "success": true, "data": [] }
```

如果希望以后由后端下发路由，再把 `src/router/modules/ai.ts` 的内容迁回来。

#### 账号初始化

- 启动时若 `users` 表为空，按 `ADMIN_PASSWORD` / `COMMON_PASSWORD` 创建两个账号。
- 密码用 Argon2id 或 bcrypt 哈希，不存明文。
- 一期不做用户管理页、不做改密；后续需要再加。

### 3.2 业务接口

统一前缀 `/api/ai`，全部要求 `Authorization: Bearer <accessToken>`。

| 方法   | 路径                                       | 说明                                  | 权限        |
| ------ | ------------------------------------------ | ------------------------------------- | ----------- |
| POST   | `/api/ai/runs/stream`                      | 发起一轮对话，返回 SSE                | 登录用户    |
| POST   | `/api/ai/runs/{run_id}/cancel`             | 取消生成                              | 本人        |
| GET    | `/api/ai/conversations`                    | 会话列表                              | 本人        |
| POST   | `/api/ai/conversations`                    | 新建会话                              | 本人        |
| PATCH  | `/api/ai/conversations/{id}`               | 重命名/归档                           | 本人        |
| DELETE | `/api/ai/conversations/{id}`               | 删除会话                              | 本人        |
| GET    | `/api/ai/conversations/{id}/messages`      | 历史消息                              | 本人        |
| POST   | `/api/ai/files`                            | 上传附件（暂只存文件）                | 登录用户    |
| GET    | `/api/ai/knowledge/documents`              | 文档列表                              | 管理员      |
| POST   | `/api/ai/knowledge/documents`              | 上传并入库                            | 管理员      |
| DELETE | `/api/ai/knowledge/documents/{id}`         | 删除文档及切片                        | 管理员      |
| POST   | `/api/ai/knowledge/documents/{id}/rebuild` | 重新解析/向量化                       | 管理员      |
| GET    | `/api/ai/knowledge/documents/{id}/status`  | 解析进度                              | 管理员      |
| GET    | `/api/ai/mes/work-orders`                  | 生产工单列表（普通用户仅本人/被指派） | 登录用户    |
| GET    | `/api/ai/mes/work-orders/{id}`             | 生产工单详情                          | 登录用户    |
| POST   | `/api/ai/mes/work-orders`                  | 新建生产工单（页面手工创建）          | 管理员      |
| PATCH  | `/api/ai/mes/work-orders/{id}`             | 修改工单/状态流转/关闭                | 管理员      |
| GET    | `/api/ai/audit/tool-calls`                 | 工具调用审计                          | 管理员      |

说明：

- 管理员不能通过接口读取普通用户的会话内容；审计只记录工具调用，不记录完整对话。
- 普通用户调用 `/api/ai/mes/work-orders` 时，服务端强制追加 `created_by = 当前用户 OR assignee_id = 当前用户`，不接受前端传 `user_id`。
- 工单状态流转由服务端校验，非法流转（如 `draft` 直接 `completed`）返回 409。
- 写接口同时校验 JWT 角色，不能只靠前端隐藏按钮。

### 3.3 SSE 事件协议

请求：

```http
POST /api/ai/runs/stream
Authorization: Bearer <token>
Accept: text/event-stream

{
  "conversation_id": 12,
  "content": "帮我查一下生产工单 WO-20261210-001 的进度，并根据知识库里的工艺文件说明下一步该做什么",
  "attachment_ids": []
}
```

事件（每帧带递增 `id:`，便于排查与后续重放）：

| event             | data 关键字段                                   | 前端表现           |
| ----------------- | ----------------------------------------------- | ------------------ |
| `run.started`     | `run_id, conversation_id, message_id`           | 创建占位消息       |
| `message.delta`   | `delta`                                         | 追加正文           |
| `reasoning.delta` | `delta`                                         | 折叠思考区（预留） |
| `tool.call`       | `tool_call_id, name, args`                      | 工具卡片「调用中」 |
| `tool.result`     | `tool_call_id, status, summary`                 | 工具卡片结果       |
| `citation`        | `sources[]`                                     | 引用来源列表       |
| `usage`           | `tokens_in, tokens_out`                         | 底部统计           |
| `run.completed`   | `finish_reason`                                 | 结束流式状态       |
| `run.error`       | `code, message`                                 | 错误提示、可重试   |
| `: heartbeat`     | 注释行                                          | 前端忽略           |

规则：

- 服务端每 15 秒发一次 `: heartbeat`。
- 不使用厂商原始 chunk，统一转换成上述事件，避免前端绑定 DeepSeek 格式。
- 取消：前端 abort fetch；服务端同时监听 `request.is_disconnected()`，停止上游请求，避免继续计费。前端再调用独立 cancel 接口；主动取消以 `run.completed` 的 `finish_reason: "cancelled"` 结束，若 abort 已使运行清理，cancel 返回 404 可忽略。
- 断线重连一期不做；失败后重发整轮即可。

---

## 4. 前端方案

### 4.1 新增文件

```text
src/
├── api/ai.ts                        # 会话、消息、知识库、MES 工单接口
├── utils/sse.ts                     # fetch 版 SSE 客户端
├── store/modules/aiChat.ts          # 会话/消息/流式状态
├── components/AiChat/
│   ├── ConversationList.vue
│   ├── MessageItem.vue
│   ├── MarkdownRenderer.vue         # 流式 Markdown + 代码高亮
│   ├── ToolCallCard.vue
│   ├── SourceList.vue               # 引用来源抽屉
│   └── ChatInput.vue                # 输入、停止、重发
├── views/ai/
│   ├── chat/index.vue               # AI 工作台
│   ├── knowledge/index.vue          # 知识库管理（仅管理员）
│   └── mes/index.vue                # MES 生产工单（普通用户只读）
└── router/modules/ai.ts             # 静态路由
```

### 4.2 需要改动的现有文件

| 文件                                             | 改动                                                                                                  |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| `vite.config.ts`                                 | `server.proxy` 增加 `/api`、`/login`、`/refresh-token`、`/get-async-routes` → `http://127.0.0.1:8000` |
| `build/plugins.ts`                               | 开发时**停用 `vitePluginFakeServer`**，否则 mock 会拦截登录请求                                       |
| `mock/`                                          | 可保留作参考，但不再参与开发链路                                                                      |
| `src/router/modules/ai.ts`                       | 新增，`meta.roles` 控制菜单；`meta.rank` 控制位置                                                     |
| `src/utils/http/index.ts`                        | 不需要改；普通接口超时 10s，上传接口单独设 120s                                                       |
| `src/views/login/index.vue`                      | 不需要改                                                                                              |

`package.json` 新增依赖：

```text
markdown-it  dompurify  shiki  @types/markdown-it
```

`shiki` 按需动态导入；如果包体过大，可退化为 `highlight.js`。

### 4.3 路由与权限

```text
/ai
├── /ai/chat         AI 工作台        roles: ["admin", "common"]  rank: 1
├── /ai/mes          MES 生产工单     roles: ["admin", "common"]  rank: 2
└── /ai/knowledge    知识库管理       roles: ["admin"]            rank: 3
```

- 页面权限继续用 `meta.roles`，由 `filterNoPermissionTree` 按登录返回的 `roles` 过滤。
- **按钮权限用 `v-perms` / `<RePerms>` / `hasPerms()`**，它读登录接口返回的 `permissions`，且支持 `*:*:*`。现有 `v-auth` 读的是路由 `meta.auths`，不适合这里。
- 权限码建议：

| 权限码                | 说明                 | admin | common |
| --------------------- | -------------------- | ----- | ------ |
| `ai:chat:use`         | 使用 AI 工作台       | ✓     | ✓      |
| `ai:mes:read`         | 查看生产工单         | ✓     | ✓      |
| `ai:mes:write`        | 新建/修改/关闭工单   | ✓     | ×      |
| `ai:knowledge:manage` | 知识库维护           | ✓     | ×      |

- AI 工作台设置 `meta.keepAlive: false`，流式状态由 Pinia 管理，避免多标签重复连接。
- 多标签打开两个会话用 `?id=` 区分。

### 4.4 SSE 客户端要点

`src/utils/sse.ts` 用 `fetch`，不用 `EventSource`（它不支持 POST 和 `Authorization`）：

- 解析 `event:` / `id:` / `data:` 多行字段，忽略 `: heartbeat`。
- 暴露 `AbortController`，停止生成时同时调用 cancel 接口。
- 401 时复用现有 refresh-token 逻辑，刷新后重试一次。
- 收到 `message.delta` 后不要每 token 触发响应式更新，**每 80ms 或每帧批量合并一次**。
- 流结束时若没有 `run.completed`，按异常处理并允许重发。

### 4.5 消息渲染

- `markdown-it` 关闭原生 HTML（`html: false`），输出仍用 `DOMPurify` 清洗后再 `v-html`。
- 禁止 `on*` 属性、`iframe`、`javascript:` URL；生产环境加 CSP。
- 代码块提供语言标签和复制按钮。
- 引用来源点击打开抽屉，展示文档名、页码、片段；`citation` 里的 `chunk_id` 可继续请求原文上下文（可选）。
- 不实现思考过程折叠的一期功能，但保留 `reasoning.delta` 处理位。

#### 选型备注：DeepChat 不采用

评估过 [Deep Chat](https://deepchat.dev/docs/introduction)（`deep-chat` 2.5.1，MIT）：

- 它是框架无关的 Web Component 聊天 UI，支持 Vue 3、Markdown、文件、SSE 和自定义 `handler`，技术上可以嵌入。
- 但一期需要会话列表、历史管理、工具调用卡片、引用来源，以及和 Element Plus/暗色模式一致的主题；DeepChat 只提供消息区，工具/引用只能用 `html` 字符串手拼，Shadow DOM 主题适配也要额外工作。
- **结论：不引入依赖**，按 4.1 自研 `components/AiChat`。如果只是 P0 验证流式，可临时用官方 Playground 或本地 demo，不进入正式代码。

### 4.6 页面交互范围

AI 工作台：

- 会话新建/重命名/删除/搜索
- 流式输出、停止生成、重新生成
- Markdown/代码/表格渲染
- 工具调用卡片（参数 → 执行中 → 结果）
- 引用来源
- 错误重试

知识库管理（管理员）：

- 文档上传（PDF/DOCX/MD/TXT，单文件 ≤ 20MB）
- 列表、状态轮询、失败原因
- 删除、重建索引

MES 生产工单（普通用户只读，管理员可写）：

- 列表、筛选（状态/产线/计划时间）、详情抽屉
- 管理员可新建、编辑、下达、开工、完工、关闭、改优先级、指派
- 普通用户只能看到自己创建或被指派的工单
- 状态流转按服务端规则校验，非法流转按钮置灰、接口返回 409
- 一期字段：产品编码/名称、数量/单位、产线、计划起止、实际起止、状态、优先级、备注

---

## 5. 后端方案（FastAPI）

### 5.1 目录结构

```text
server/
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py            # pydantic-settings，读环境变量
│   │   ├── security.py          # JWT、密码哈希
│   │   └── deps.py              # 当前用户、角色校验
│   ├── api/
│   │   ├── auth.py
│   │   ├── conversations.py
│   │   ├── runs.py              # SSE
│   │   ├── knowledge.py
│   │   ├── mes.py
│   │   └── audit.py
│   ├── agent/
│   │   ├── runtime.py           # async 工具调用循环
│   │   ├── prompts.py
│   │   ├── llm.py               # DeepSeek OpenAI 兼容客户端
│   │   └── tools/
│   │       ├── registry.py
│   │       ├── knowledge.py
│   │       └── mes.py
│   ├── rag/
│   │   ├── ingest.py            # 解析、切片、入库
│   │   ├── embed.py             # 通义 embedding
│   │   └── retrieve.py          # 向量检索 + 可选重排
│   ├── models/                  # SQLAlchemy 2.0
│   ├── services/
│   ├── db/
│   │   ├── session.py
│   │   └── seed.py
│   └── schemas/                 # Pydantic v2
├── alembic/
├── tests/
├── pyproject.toml
└── Dockerfile
```

技术栈：Python 3.12、FastAPI、SQLAlchemy 2.0 async、asyncpg、Alembic、Pydantic v2、httpx、`openai` SDK（DeepSeek/通义均兼容 OpenAI 协议）、PyMuPDF、python-docx、pgvector、tenacity。

### 5.2 鉴权

- JWT HS256，`sub=user_id`，`roles` 可从 DB 实时读取，避免角色变更后旧 token 仍有效。
- refresh token 存哈希，支持轮换和吊销；一期前端登出不调用接口，refresh token 到期自然失效。
- 登录失败统一返回 401 + `{ success: false, message: "用户名或密码错误" }`，不区分账号是否存在。
- 简单限流：登录每分钟 10 次；AI 接口每用户每分钟 20 次（可用内存计数，单实例足够）。

### 5.3 Agent 运行时

一期采用原生 async 循环，不引入 LangGraph：

```text
载入会话历史（最近 N 轮，超长截断）
  → 检索知识库 top 5（有文档时）
  → 组装 system + 历史 + 用户消息 + 检索上下文
  → 调 DeepSeek（带当前角色可用的 tools）
  → 有 tool_calls：校验参数 → 执行 → 审计 → 追加结果 → 再调模型
  → 无 tool_calls：流式输出最终回答
  → 写回消息、usage、run 状态
```

约束：

- 最多 3 轮工具调用，单次运行总超时 60 秒。
- 工具白名单按角色注入：普通用户的消息里**根本不包含写工具**，不是靠提示词拒绝。
- 工单写操作必须使用精确的 `work_order_no`，禁止按模糊关键词直接修改；`create` 前先 `query` 查重。
- 检索上下文要求模型用 `[1][2]` 标注来源；无依据时明确说「知识库中没有找到」。
- 历史消息按最近 10 轮或 6000 字符截断，避免上下文无限增长。
- 默认模型 `deepseek-chat`，可通过 `DEEPSEEK_CHAT_MODEL` 切换；工具调用依赖其 function calling 能力，不使用 `deepseek-reasoner` 作为默认模型。

#### 选型备注：当前用什么、后续什么时候用 LangGraph

**当前（一期）：** 使用**原生 async 工具调用循环**（`app/agent/runtime.py`），不引入 LangGraph、PydanticAI 等编排框架。循环逻辑见本节开头，工具注册表、SSE 协议、数据表都不绑定具体框架。

**现在不用的原因：**

- 只有单 Agent、最多 3 轮工具调用，没有人工审批、并行分支和多智能体。
- 原生循环几十行即可覆盖，行为透明，出问题能直接断点调试。
- LangGraph 会带来额外依赖、`StateGraph` / checkpointer 等概念和版本升级成本，对两个账号的内部工具不划算。

**后续出现以下任一场景时，再评估引入 LangGraph：**

| 触发场景                     | 说明                                                                                    |
| ---------------------------- | --------------------------------------------------------------------------------------- |
| 写操作需要人工审批并暂停恢复 | 例如普通用户发起改数据，管理员隔天审批后从暂停点继续；需要 `interrupt()` + checkpointer |
| 多智能体协作                 | 需要主 Agent 调度多个子 Agent，或子图复用                                               |
| 复杂分支 / 并行流程          | 条件路由多，或需要并行执行后汇合（map-reduce）                                          |
| 长时任务与断点恢复           | 单次运行跨分钟/小时，服务重启后要接着跑，需要状态持久化和重试                           |
| 图级可观测与回放             | 需要按节点查看状态、重放某一步、做流程级评估                                            |

**迁移成本：** 低。SSE 事件协议、工具注册表、提示词、数据表均与框架无关，届时只需替换 `app/agent/runtime.py` 的内部实现，接口层不动。

**替代方案：** 如果将来仍是单 Agent，但需要强类型结构化输出，优先评估 PydanticAI；只有确实需要持久化、可暂停的复杂流程时，才上 LangGraph。

### 5.4 RAG

**入库：**

1. 校验扩展名/MIME/大小；文件存 `data/uploads/{uuid}`，数据库记原始文件名。
2. 解析：PyMuPDF（PDF）、python-docx（DOCX）、直接读取（MD/TXT）。
3. PDF 提取不到文本时标记 `failed`，原因 `scanned_pdf_unsupported`，**不做 OCR**。
4. 清洗：去页眉页脚、合并断行、保留表格为纯文本。
5. 切片：按段落聚合，目标 600–800 中文字符，重叠 100–120 字；保留 `page`、`chunk_index`。
6. 向量化：通义 `text-embedding-v3`，1024 维，按官方批大小分批；失败重试 3 次。
7. 写 `knowledge_chunks`，状态置 `ready`。用 FastAPI `BackgroundTasks` 或进程内任务即可；重启丢失的任务可通过「重建索引」恢复。

**检索：**

1. query 向量化（同一模型）。
2. pgvector 余弦相似度 top 20。
3. 可选重排：通义 `gte-rerank-v2` 取 top 5；一期可先不做，保留接口开关。
4. 相似度低于阈值（如 0.25）的结果丢弃。
5. 返回 `document_id / filename / page / chunk_id / snippet` 作为引用。

**为什么不做混合检索：** 当前文档量预计几十到几百份，dense + 可选 rerank 足够；BM25/`pg_jieba` 会增加运维和调参成本，放到后续按评估结果再加。

#### 选型备注：FastGPT / RAGFlow 不采用（一期）

- **FastGPT**：LLM 应用 / Agent 编排平台（知识库 + Flow 工作流 + OpenAPI），自带 MongoDB、PostgreSQL/pgvector、AI Proxy、Sandbox 等多套服务；许可证为 Apache 2.0 + 附加条款（多租户 SaaS 需商业授权、不得移除 LOGO）。
- **RAGFlow**：深度文档理解 RAG 引擎，强项是复杂版式 PDF/表格/扫描件解析、模板化切片与引用溯源；依赖 Elasticsearch/Infinity + MySQL + MinIO + Redis，官方建议 4C16G、50GB 盘起步。
- **不采用原因**：与「FastAPI 唯一后端 + 自研 Agent 循环 + pgvector 轻量 RAG」的既定架构重叠；两者都需要额外一套数据库和中间件，2C4G 服务器跑不下；本项目文档量（几十到几百份）和格式（PDF/Word、不做 OCR）用现有方案足够；接入还要额外打通用户、权限、审计与 SSE 链路。
- **重新评估的触发条件**：复杂表格/扫描件解析质量成为瓶颈 → 把 RAGFlow 作为独立解析/检索服务，由 FastAPI 通过 API 调用；需要低代码搭建多个 Agent/工作流 → 再评估 FastGPT。二者都只作为「能力服务」接入，不替换 FastAPI 的鉴权、MES 工具与审计。

### 5.5 工具清单

| 工具                    | 参数                                                                                                             | 权限         | 说明                                      |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------- | ------------ | ----------------------------------------- |
| `knowledge_search`      | `query: string, top_k?: number`                                                                                  | admin/common | 检索知识库，返回片段和来源                |
| `mes_work_order_query`  | `work_order_no?, keyword?, status?, production_line?, assignee?, date_from?, date_to?, limit?`                   | admin/common | 普通用户强制只查本人创建/被指派工单       |
| `mes_work_order_create` | `product_code, product_name, quantity, unit, priority?, production_line?, planned_start?, planned_end?, remark?` | admin        | 创建生产工单（draft）                     |
| `mes_work_order_update` | `work_order_no, status?, priority?, production_line?, planned_start?, planned_end?, assignee?, remark?`          | admin        | 修改工单/状态流转                         |
| `mes_work_order_close`  | `work_order_no, remark?`                                                                                         | admin        | 关闭工单（仅 in_progress/completed 可关） |

工具注册表统一描述 `name / description / JSON Schema / 所需角色 / 超时 / 是否写操作`。

安全约束：

- 工具参数用 JSON Schema 校验；不拼接 SQL，全部走 service 层。
- `user_id` 由服务端注入，模型无法伪造。
- 每次调用写 `tool_calls` 和 `audit_logs`，包含入参摘要、结果状态、耗时；不记录敏感全文。
- 工具结果截断到 2000 字符再回传模型。
- 模型输出不能直接当指令执行；写操作只能通过白名单工具。

### 5.6 数据模型

| 表                    | 关键字段                                                                                           |
| --------------------- | -------------------------------------------------------------------------------------------------- |
| `users`               | id, username, password_hash, nickname, avatar, roles jsonb, permissions jsonb, created_at          |
| `refresh_tokens`      | id, user_id, token_hash, expires_at, revoked_at                                                    |
| `conversations`       | id, user_id, title, created_at, updated_at                                                         |
| `messages`            | id, conversation_id, role, content, parts jsonb, status, created_at                                |
| `runs`                | id, conversation_id, user_id, status, model, error, tokens_in, tokens_out, started_at, finished_at |
| `tool_calls`          | id, run_id, name, args jsonb, result jsonb, status, duration_ms, created_at                        |
| `knowledge_documents` | id, filename, object_key, mime, size, status, error, uploaded_by, created_at                       |
| `knowledge_chunks`    | id, document_id, page, chunk_index, content, embedding vector(1024), metadata jsonb                |
| `mes_work_orders`     | MES 生产工单主表，字段见下方说明                                                                   |
| `audit_logs`          | id, user_id, action, resource, detail jsonb, created_at                                            |

`mes_work_orders` 字段：

- `id`、`work_order_no`（唯一，服务端生成，如 `WO-20261210-001`）
- `product_code`、`product_name`、`quantity numeric`、`unit`
- `status`、`priority`、`production_line`
- `planned_start`、`planned_end`、`actual_start`、`actual_end`、`assignee_id`
- `created_by`、`remark`、`created_at`、`updated_at`、`closed_at`

索引：

- `knowledge_chunks.embedding` 建 HNSW（`vector_cosine_ops`）。
- `messages(conversation_id, id)`、`runs(conversation_id)`。
- `mes_work_orders(created_by)`、`mes_work_orders(assignee_id)`、`mes_work_orders(status)`、`mes_work_orders(production_line, planned_start)`。
- `mes_work_orders.work_order_no` 唯一。

工单状态：`draft` → `released` → `in_progress` → `completed` → `closed`；可选 `paused`。优先级 `low / normal / high / urgent`。

产品主数据/BOM 一期不建表：工单保存 `product_code / product_name / unit` 快照；后续接产品主数据时增加 `product_id`，保留快照字段，避免历史工单随主数据变更而失真。

### 5.7 环境变量

```dotenv
APP_ENV=production
DATABASE_URL=postgresql+asyncpg://ai:ai@db:5432/ai
DB_AUTO_CREATE=false
JWT_SECRET=<随机 64 位>
ACCESS_TOKEN_MINUTES=120
REFRESH_TOKEN_DAYS=7
TOKEN_TIMEZONE=Asia/Shanghai
ADMIN_USERNAME=admin
ADMIN_PASSWORD=<初始化密码>
COMMON_USERNAME=common
COMMON_PASSWORD=<初始化密码>

DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_CHAT_MODEL=deepseek-chat

DASHSCOPE_API_KEY=
EMBEDDING_MODEL=text-embedding-v3
EMBEDDING_DIM=1024
RERANK_ENABLED=false
RERANK_MODEL=gte-rerank-v2

UPLOAD_DIR=./data/uploads
MAX_UPLOAD_MB=20
```

### 5.8 部署

**生产（阿里云大陆节点 + Docker Compose + 公网 HTTPS）：**

- 服务器：阿里云大陆地域（如华东 1、华北 2）的轻量应用服务器或 ECS，建议 2C4G、40–80GB 系统盘。
- 部署：Docker Compose 起 PostgreSQL(pgvector)、FastAPI、Nginx；Nginx 同时托管 `dist/` 和反代 `/api`、`/login` 等。
- 域名：购买付费域名（`.com` / `.cn`），完成实名认证；不要用免费域名。
- 备案：公网域名必须完成 ICP 备案后才能在大陆节点提供访问；周期通常 1–3 周，建议与开发并行。
- HTTPS：阿里云免费 DV 证书，Nginx 终止 TLS；80 强制跳转 443。
- 一期不拆前端托管，减少跨域和证书数量；量大了再把 `dist/` 放 OSS+CDN。

```text
services:
  db    pgvector/pgvector:pg16
  api   ./server 构建，8000 只绑定内网
  web   nginx:alpine，挂载 dist/ 与 nginx.conf，对外 80/443
```

**为什么不用 Supabase：** 它不能运行 FastAPI/常驻 Python 服务；Edge Functions 是 Deno 运行时，重写 Agent、RAG、PDF 解析和 SSE 的成本很高；且数据出境，不满足「数据必须留在境内」。

**备案注意事项（个人主体）：**

- 个人备案需要大陆身份证、实名域名、阿里云大陆服务器（通常要求包月 3 个月以上，以备案页面为准）。
- 本项目已确认是**个人项目/演示**，个人备案可行；网站名称和内容仍需符合个人备案规范（不能使用公司、商城等经营性表述）。如果后续转为公司业务或对外收费，需要改用企业主体备案。
- 备案期间域名不能对外提供访问，但可以用服务器 IP + HTTP 做内部联调；不要在生产环境长期用 IP 绕过备案。
- 备案通过后再解析域名、上 HTTPS。
- 公网提供 AI 问答时，若开放公开注册或面向公众，可能涉及生成式 AI 服务/算法备案与内容安全要求；本项目只有两个账号，保持内部演示定位，不要开放公开注册。

**服务器网络前提：**

- 安全组放行 80/443；API 的 8000 只绑定内网，不对公网开放；SSH 限制来源 IP。
- 允许出站 443，能访问 `api.deepseek.com` 和 `dashscope.aliyuncs.com`。
- 公网暴露后必须启用 HTTPS；JWT、密码、知识库内容都不能明文传输。

Nginx 关键配置（HTTPS 由 Nginx 终止，80 跳转 443）：

```nginx
server {
    listen 80;
    server_name ai.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name ai.example.com;

    ssl_certificate     /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;

    location /api/ {
        proxy_pass http://api:8000;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        add_header X-Accel-Buffering no;
    }

    location = /login            { proxy_pass http://api:8000; }
    location = /refresh-token    { proxy_pass http://api:8000; }
    location = /get-async-routes { proxy_pass http://api:8000; }

    location / {
        root /usr/share/nginx/html;
        try_files $uri $uri/ /index.html;
    }
}
```

**为什么不用 GitHub Pages：** GitHub Pages 只能托管静态文件，不能运行 FastAPI、PostgreSQL，也不能反向代理 `/api` 和 SSE；它最多替代 Nginx 托管 `dist/` 这一小块。备案与否取决于后端服务器所在地：后端仍在阿里云大陆节点就必须 ICP 备案；前后端都放境外虽无需大陆备案，但国内访问不稳定、SSE 不可靠、MES/知识库数据出境，与「数据留在境内」的前提冲突。因此维持「大陆服务器 + 同机 Nginx + 备案」。

**开发（Windows 本机）：**

1. Docker Desktop 起 PostgreSQL + pgvector（`docker compose up -d db`），或 WSL2 里装。
2. `cd server && uvicorn app.main:app --reload --port 8000`。
3. `pnpm dev`，代理指向 8000。
4. 停用 fake-server，否则登录仍走 mock。

**不建议**在 Windows 原生安装 pgvector；优先 Docker Desktop 或 WSL2。

---

## 6. 分期与工作量

按 1 名全栈开发估算（人日）：

| 阶段                   | 工作量    | 内容                                                                                                         | 验收标准                                                                          |
| ---------------------- | --------- | ------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------- |
| **P0 全链路**          | 2 天      | FastAPI 骨架、两个种子账号、`/login`、`/refresh-token`、`/get-async-routes`、SSE 回显、临时联调页、Vite 代理、Nginx 配置 | 登录成功；SSE 逐字到达；停止后服务端停止；生产代理不缓冲                          |
| **P1 对话工作台**      | 5 天      | 会话 CRUD、DeepSeek 流式、Markdown/代码渲染、停止/重发、历史持久化                                           | 刷新后消息不丢；流式不卡顿；普通用户看不到知识库菜单                              |
| **P2 知识库问答**      | 5 天      | 上传解析、切片、通义 embedding、pgvector 检索、引用展示、知识库管理页                                        | PDF/Word 可入库；回答带可点击来源；管理员可删除/重建                              |
| **P3 MES 工单自动化**  | 5 天      | MES 生产工单表与页面、5 个工具、状态流转校验、角色白名单、审计、提示词约束                                   | 普通用户只能查本人/被指派；管理员可通过对话建单/改单/关单；非法流转 409；越权 403 |
| **合计**               | **17 天** |                                                                                                              | 约 3–4 周                                                                         |

建议顺序：P0 → P1 → P2 → P3。P0 必须先做，SSE 与 Nginx 缓冲是最容易「本地正常、线上失败」的部分。

P0 实现约定：

- 为完整验收「登录 → SSE → 停止」，临时提供 `/ai/chat` 回显页；它不保存会话、不调用 DeepSeek，P1 在原路径替换为正式工作台。
- 无 Docker 的 Windows 本机可用 SQLite 跑 P0 认证和 SSE 测试；这只是一种开发便利，P2 起必须切换 PostgreSQL + pgvector，`APP_ENV=production` 会拒绝 SQLite。
- P0 的限流与运行取消状态保存在单进程内存中，Uvicorn 只能使用一个 worker；P1 持久化 `runs` 时再移除该限制。
- 开发 Mock 通过 `VITE_USE_FAKE_SERVER` 开关保留，默认 `false`；生产默认关闭，不让 Mock 拦截真实认证。
- Nginx 默认配置只用于本机 `127.0.0.1` 联调；公开部署使用 `deploy/nginx/https.conf`，替换域名、挂载证书并开放 80/443。

通义 Key 约 1 周内到位，不影响 P0/P1；P2 按计划联调即可。若 Key 延迟，P2 的解析、切片、入库接口先用假向量跑通，Key 到位后切换 provider 并重建索引。

备案周期约 1–3 周，应与 P0–P2 开发并行：先买服务器和域名、提交备案，期间用服务器 IP 做内部联调；备案通过后再切域名和 HTTPS，不要对外裸跑 HTTP。

### 6.1 WMS / MES 后续扩展路线（本期不做）

| 阶段 | 模块             | 内容                                         |
| ---- | ---------------- | -------------------------------------------- |
| 二期 | MES 主数据与计划 | 产品主数据、BOM、工艺路线、排产、工序、报工  |
| 三期 | WMS              | 物料主数据、仓库、库位、库存、入库单、出库单 |

每新增一个业务模块的固定动作：

1. 建表（独立前缀 `mes_*` / `wms_*`）+ Alembic 迁移。
2. 写 Service 层，封装状态校验、库存扣减、事务。
3. 暴露 REST 接口，挂对应权限码（`mes:*` / `wms:*`）。
4. 在工具注册表新增 Tool，声明 JSON Schema、所需角色、是否写操作。
5. 前端加列表/表单页，按钮用 `v-perms`。
6. 审计自动生效，Agent / SSE / RAG 不改。

如果后续对接已有 WMS/MES：Tool 内部改为 HTTP Adapter，工具名和参数保持稳定；不要在本服务复制一份业务数据。

---

## 7. 验收清单

- [ ] `admin` / `common` 可登录，菜单按角色正确显示
- [ ] 普通用户访问 `/ai/knowledge` 被重定向或 403；直接调管理接口返回 403
- [ ] AI 回答首 token 可感知流式；生成中可停止，服务端同步停止计费
- [ ] 刷新页面后历史消息仍在；多标签打开不同会话互不串流
- [ ] Markdown 表格/代码正常渲染；恶意 HTML 被清洗
- [ ] 上传 PDF 后能检索到内容，回答带文件名和页码引用
- [ ] 扫描版 PDF 明确提示不支持，不静默失败
- [ ] 普通用户让 Agent 建生产工单时，工具列表里没有 `mes_work_order_create`
- [ ] 管理员通过对话创建/修改/关闭生产工单，工单页可见
- [ ] 非法状态流转（如 `draft` → `completed`）被 409 拒绝
- [ ] 数量 ≤ 0、计划结束早于开始、缺少产品编码时被拒绝
- [ ] 普通用户只能查到本人创建或被指派的工单
- [ ] 每次工具调用在审计表中有记录
- [ ] 生产环境 Nginx 后 SSE 不被缓冲；前端包中搜不到任何模型 Key
- [ ] 域名已完成 ICP 备案，HTTPS 证书有效，80 自动跳转 443
- [ ] 安全组只放行 80/443，API 8000 不对公网开放，SSH 限制来源 IP
- [ ] 服务器出站 443 可访问 DeepSeek / DashScope
- [ ] 备案主体与个人项目性质匹配；若转公司业务，已改为企业备案

---

## 8. 风险与对策

| 风险                                   | 等级 | 对策                                                                                    |
| -------------------------------------- | ---- | --------------------------------------------------------------------------------------- |
| Nginx/代理缓冲 SSE，token 一次性到达   | 高   | `proxy_buffering off`、`X-Accel-Buffering: no`、`proxy_read_timeout 3600s`、15s 心跳    |
| 流式 Markdown 每 token 重渲染卡顿      | 高   | 80ms 批量合并、Shiki 动态导入、长会话虚拟列表（后续）                                   |
| DeepSeek 工具调用参数不稳定            | 高   | JSON Schema 校验、失败重试一次、参数错误回传模型、限制 3 轮                             |
| 向量化接口限流或超时                   | 中   | 分批、tenacity 重试、失败文档可重建                                                     |
| PDF 解析质量差                         | 中   | 明确不支持扫描件；入库后人工抽查；保留页码便于定位                                      |
| 普通用户越权改数据                     | 高   | 工具列表按角色注入 + 服务端二次校验 + 审计                                              |
| 提示词注入诱导 Agent 执行写操作        | 中   | 普通用户无写工具；管理员写操作也走参数校验；系统提示与用户内容分隔                      |
| MES 工单状态被 Agent 错误推进          | 高   | 服务端状态机校验；写工具必须用 `work_order_no`；审计记录前后状态                        |
| Agent 重复创建生产工单                 | 中   | create 前先 query 查重；同产品/产线/计划开始时间 5 分钟内重复创建返回已存在             |
| 上下文与成本失控                       | 中   | 历史截断、检索 top 5、单轮 max_tokens 限制、单次运行 60s 超时                           |
| 通义 Key 延迟                          | 中   | P2 先用假向量跑通解析/切片/入库流程，Key 到位后切换 provider 并重建索引                 |
| 云服务器安全组未放行 80/443 / 出站 443 | 中   | 部署前配置安全组；出站访问 DeepSeek/DashScope                                           |
| 公网暴露被暴力破解、扫描               | 高   | HTTPS、登录限流、强密码、fail2ban、SSH 来源白名单，必要时上 WAF                         |
| 后续转为公司业务，个人备案不合规       | 中   | 转公司业务时改用企业主体重新备案，不要用个人备案承载经营业务                            |
| ICP 备案周期 1–3 周阻塞上线            | 中   | 开发与备案并行；提前买域名/服务器并提交；备案前只做 IP 内测，不对外提供服务             |
| 公网 AI 问答的生成式 AI 合规           | 中   | 不开放公开注册，仅两个账号内部演示；页面注明演示用途；对外服务前评估算法/生成式 AI 备案 |
| Windows 无 Docker 时 pgvector 难装     | 中   | 统一用 Docker Desktop / WSL2；不接受则改用 SQLite + `sqlite-vec`（需另评估）            |

---

## 9. 明确不做（一期）

- Express / BFF、多租户、配额计费体系
- HITL 审批弹窗（已改为角色权限）
- OCR、扫描件解析
- 多智能体、MCP、复杂工作流编排
- 移动端、独立全屏聊天页
- 用户管理页、改密、注册
- 混合检索（BM25）、评估集、长期记忆
- 语音、图片理解
- WMS 入库/出库/库存/物料主数据
- MES 产品主数据、BOM、工艺路线、排产、工序、报工
- DeepChat 组件依赖（评估后不采用，见 4.5 备注）
- FastGPT / RAGFlow 等外部 RAG 平台接入（一期自研轻量 RAG，见 5.4 选型备注）
- GitHub Pages / 纯静态托管（不能跑后端与 SSE，且后端仍需大陆服务器与备案）
- Supabase 托管后端（不能跑 FastAPI，且数据必须留在境内）
- 前端 OSS+CDN 分离部署（一期同机 Nginx，量大了再拆）

---

## 10. 与原方案的主要差异

| 原方案                      | v2.2                   | 原因                                       |
| --------------------------- | ---------------------- | ------------------------------------------ |
| Vue → Express BFF → FastAPI | Vue → Nginx → FastAPI  | 项目没有 Express 后端                      |
| 多租户 + RLS + 配额         | 单租户，按用户隔离     | 100 人、2 个账号                           |
| LangGraph + checkpointer    | 原生 async 工具循环    | 场景少，降低复杂度                         |
| HITL 审批                   | 角色白名单             | 已确认「普通用户只读、管理员可写」         |
| 混合检索 + 重排             | dense + 可选 rerank    | 文档量小，先跑通                           |
| 通用工单/任务               | MES 生产工单           | 确认业务域为 MES，工单指生产工单           |
| P2 才做工具                 | P3 做 MES 工具         | 业务数据需要先建 MES 工单模块              |
| DeepChat 聊天组件           | 自研 AiChat 组件       | 需要会话列表、工具卡片、引用来源和主题一致 |
| Supabase 托管后端           | 阿里云 ECS + Docker    | Supabase 不能跑 FastAPI，且数据必须境内    |
| `v-auth`                    | `v-perms` / `hasPerms` | `v-auth` 读路由 `meta.auths`，不读登录权限 |

---

## 11. 已确认 / 下一步

**已确认（2026-12-10）：**

- MES 工单字段和状态流按本文定义：产品编码/名称、数量/单位、优先级、产线、计划起止、指派人；`draft` → `released` → `in_progress` → `completed` → `closed`（可选 `paused`）。
- 一期产品信息用文本快照（`product_code / product_name / unit`），不建产品主数据表。
- DeepSeek Key 已就绪；通义 `text-embedding-v3` Key 约 1 周内到位。
- 访问范围：公网访问；MES 工单和知识库数据必须留在境内。
- 部署：阿里云大陆节点（ECS/轻量）+ Docker Compose；前端一期同机 Nginx 托管；Supabase 不采用。
- 访问方式：付费域名 + ICP 备案 + HTTPS；项目性质为**个人项目/演示**，个人主体备案。
- 若后续转为公司业务，需改用企业主体重新备案，不能继续用个人备案承载经营业务。

**仅剩：**

1. 云服务器地域、配置和计划开通时间。
2. 域名购买与备案提交时间（备案 1–3 周，建议立即启动）。
3. 通义 Key 的实际到位日期。
4. 以上确认后从 P0 开始：搭 FastAPI 骨架与两个账号，打通「登录 → SSE → 停止」链路。
