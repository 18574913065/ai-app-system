# 可行性方案：在 pure-admin-thin 上搭建 AI 智能体

先给结论：**技术可行，风险可控**。推荐采用「Vue 管理台 + Express BFF + Python Agent 服务 + PostgreSQL/pgvector」的分层架构。前端只需要**新增 AI 工作台模块和一个 SSE 工具**，不需要改动 pure-admin 的路由、权限、布局核心；真正的难点在流式链路、Agent 质量和工具权限，而不在架子上。

> 说明：以下全部是规划，未改动任何项目代码。我把「后端现有 python express」理解为 **现有 Express 业务后端 + Python 服务（默认 FastAPI）**；如果 Python 侧用的是 Flask/Django，协议和分层不变，只替换框架实现。

---

## 1. 前提假设与首期范围

| 项       | 假设                                                         |
| -------- | ------------------------------------------------------------ |
| 前端     | 当前 pure-admin-thin v6.2.0，非国际化，Vue 3 + Element Plus + Pinia |
| 后端 A   | Express：现有登录、用户、业务 API、文件等                    |
| 后端 B   | Python：新增 AI 服务，负责 Agent、LLM 调用、RAG              |
| 首期场景 | 知识库问答 + 单智能体（可调用少量**只读**业务工具）          |
| 模型     | 优先 OpenAI 兼容接口（DeepSeek / 通义 / 智谱），保留切换 Claude/OpenAI 的能力 |
| 用户     | 管理台内部用户，沿用现有 JWT 与角色/按钮权限                 |

暂不纳入首期：多智能体协作、语音、Agent 自动写库、复杂工作流编排。这些放到 P3。

---

## 2. 推荐总体架构

```text
┌─────────────────────────────────────────────────────────────┐
│ Vue 3 管理台（pure-admin-thin）                              │
│  AI 工作台：会话列表 / 消息流 / 工具调用卡片 / 引用来源        │
│  SSE 客户端（fetch + ReadableStream + AbortController）       │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTPS + JWT
┌──────────────────────────▼──────────────────────────────────┐
│ Express BFF（现有后端扩展）                                  │
│  鉴权 / RBAC / 配额 / 审计 / 文件上传 / SSE 透传             │
│  不解析大模型输出，不做缓冲                                   │
└──────────────────────────┬──────────────────────────────────┘
                           │ 内网 HTTP + 内部签名/JWT
┌──────────────────────────▼──────────────────────────────────┐
│ Python AI 服务（FastAPI）                                    │
│  Agent Runtime（LangGraph / PydanticAI）                     │
│  LLM Gateway（多模型、重试、计费）                           │
│  RAG（解析→切片→Embedding→检索→重排）                       │
│  Tools / MCP / 人审（HITL）                                  │
└───────┬──────────────────┬──────────────────┬───────────────┘
        │                  │                  │
   PostgreSQL          Redis            对象存储（OSS/S3/MinIO）
   + pgvector          限流/取消/缓存      原始文档
```

**为什么这样分层：**

- **Express 继续做 BFF**：复用现有登录态、RBAC、审计和业务 API，Python 服务不直接暴露公网
- **Agent 放 Python**：模型 SDK、LangGraph、RAG、向量检索生态都在 Python 侧，开发效率最高
- **前端不直连模型厂商**：API Key 只存在 Python 服务，前端只认自己的 `/api/ai/*`
- **SSE 而不是 WebSocket**：对话是单向 token 流，SSE 更简单、代理友好；取消/审批用独立 REST 接口。只有将来做语音或强双向交互再上 WebSocket

---

## 3. 前端方案（对现有架子侵入最小）

### 3.1 新增文件与目录

只新增，不改核心：

```text
src/
├── api/ai.ts                    # 会话、消息、Agent、知识库接口
├── utils/sse.ts                 # fetch 版 SSE 客户端（重点）
├── store/modules/aiChat.ts      # 会话/消息/流式状态
├── components/AiChat/
│   ├── ConversationList.vue     # 左侧会话列表
│   ├── MessageItem.vue          # 单条消息
│   ├── MarkdownRenderer.vue     # 流式 Markdown + 代码高亮
│   ├── ToolCallCard.vue         # 工具调用参数/结果
│   ├── ThinkingBlock.vue        # 推理过程折叠
│   ├── ApprovalCard.vue         # 人工审批
│   ├── SourceList.vue           # RAG 引用来源
│   └── ChatInput.vue            # 输入、附件、停止/重发
├── views/ai/
│   ├── chat/index.vue           # AI 工作台主页面
│   ├── agents/index.vue         # 智能体配置（P2）
│   └── knowledge/index.vue      # 知识库管理（P1/P2）
└── router/modules/ai.ts         # 静态路由，自动进菜单
```

配套小改动（仍然属于新增配置，不动业务逻辑）：

- [vite.config.ts](vite.config.ts) 的 `server.proxy` 增加 `/api` 指向 Express（仅开发环境）
- `.env.development` / `.env.production` 增加 `VITE_AI_BASE_URL`（默认同源 `/api/ai`）
- [src/router/modules/ai.ts](src/router/modules/ai.ts) 使用现有 `meta.icon / title / rank / roles` 即可自动生成菜单

### 3.2 流式客户端：不要用原生 EventSource

原生 `EventSource` 只支持 GET、不能带 `Authorization` 头，不适合现有 JWT 体系。建议 `src/utils/sse.ts` 用 **fetch + ReadableStream** 自行解析：

- 支持 `POST`、`Authorization` 头、JSON body
- 解析 `event:` / `id:` / `data:` 多行数据，忽略 `: heartbeat` 注释
- 暴露 `AbortController` 实现「停止生成」
- 401 时先走现有 refresh-token 逻辑，再重试一次
- 断线重连可选：带 `Last-Event-ID`，首期可以只做「重试整轮」

### 3.3 消息渲染

- `markdown-it` + `DOMPurify` + `Shiki`（按需动态导入）+ 可选 KaTeX/Mermaid
- **必须 sanitize 后再 `v-html`**，禁用 `on*` 事件、`iframe`、`javascript:` URL，生产环境加 CSP
- **流式渲染要节流**：按 token 直接触发响应式更新会导致严重卡顿；建议 50–100ms 批量合并一次，或 `requestAnimationFrame` 批处理
- 代码块提供语言标签与复制按钮；引用来源可点开抽屉查看原文片段

### 3.4 路由、权限与多标签

- 路由放在 `src/router/modules/ai.ts`，挂在 Layout 下，例如 `/ai/chat`，`meta.rank` 控制菜单位置
- 页面权限沿用 `meta.roles`；按钮权限沿用 `v-auth` / `<Auth>` / `hasAuth()`，例如 `ai:agent:edit`、`ai:knowledge:upload`
- AI 会话页建议 `meta.keepAlive: false`，流式状态由 Pinia 自己管理，避免 keep-alive 与多标签产生重复连接
- 多标签打开两个会话时用 `?id=` 区分；如果产品需要沉浸式全屏，再单独加一个不带 Layout 的 `remaining.ts` 路由，首期不建议

### 3.5 首期交互清单

- 会话新建/重命名/删除/搜索
- 流式输出、停止生成、重新生成、编辑后重发
- Markdown/代码/表格渲染、复制
- 工具调用过程可视化（参数 → 执行中 → 结果）
- RAG 引用来源、文件上传与解析状态
- 人工审批弹窗（P2）
- 点赞/点踩反馈，错误重试
- 深色模式跟随现有主题

---

## 4. 后端方案

### 4.1 Express BFF 的职责

| 职责         | 说明                                             |
| ------------ | ------------------------------------------------ |
| 鉴权与 RBAC  | 校验现有 JWT，注入 `user_id / tenant_id / roles` |
| 配额与限流   | 每用户并发 run 数、每日 token/次数、输入长度     |
| 审计         | 记录谁在何时调用了哪个 Agent、哪些工具           |
| 文件上传     | 鉴权后写对象存储，返回 `file_id`                 |
| SSE 透传     | 代理 Python 的流，**必须关闭缓冲**               |
| 业务工具代理 | Agent 调业务 API 时经过 BFF，复用现有权限        |

**SSE 透传最容易踩的坑：**

- Express 的 `compression` 中间件会缓冲 `text/event-stream`，必须对该路由关闭，或每次 `res.write()` 后 `res.flush()`
- `res.flushHeaders()` 立即发送响应头
- 监听 `res.on("close")`，把 abort 传给上游 Python，避免用户关页面后还在烧 token
- 不要对 SSE 响应做 JSON 包装或日志截断

### 4.2 Python AI 服务（FastAPI）

建议接口：

| 接口                            | 用途                   |
| ------------------------------- | ---------------------- |
| `POST /v1/runs/stream`          | 发起一轮对话，返回 SSE |
| `POST /v1/runs/{id}/cancel`     | 取消                   |
| `POST /v1/runs/{id}/approve`    | 人工审批后继续         |
| `GET/POST /v1/conversations`    | 会话管理               |
| `GET/POST /v1/agents`           | Agent 配置             |
| `POST /v1/knowledge/upload`     | 文档入库               |
| `GET /v1/knowledge/{id}/status` | 解析/向量化进度        |

### 4.3 Agent 运行时选型

| 方案              | 适合                                       | 结论                              |
| ----------------- | ------------------------------------------ | --------------------------------- |
| **LangGraph**     | 有状态、多步、工具调用、人工审批、断点恢复 | **推荐**，首期只画一个简单图      |
| PydanticAI        | 单 Agent、强类型结构化输出、FastAPI 原生   | 团队不熟 LangGraph 时的轻量替代   |
| OpenAI Agents SDK | OpenAI 优先、快速 MVP                      | 供应商绑定较强，不作为首选        |
| 原生 async loop   | 单轮 RAG 问答                              | 最小可行，但后续加工具/审批要重写 |

推荐首期结构：`router → retrieve → tools(可选) → generate → reflect(可选)`，最多 5 轮工具调用；用 Postgres checkpointer 保存状态，`interrupt()` 实现工具审批。

### 4.4 SSE 事件协议（前后端契约）

建议从第一天就定义成**类型化事件**，不要直接透传厂商原始 chunk：

| event               | 关键字段                              | 前端表现           |
| ------------------- | ------------------------------------- | ------------------ |
| `run.started`       | `run_id, conversation_id, message_id` | 创建占位消息       |
| `message.delta`     | `delta`                               | 追加正文           |
| `reasoning.delta`   | `delta`                               | 折叠的思考区       |
| `tool.call`         | `tool_call_id, name, args`            | 工具卡片「调用中」 |
| `tool.result`       | `tool_call_id, status, summary`       | 工具卡片结果       |
| `approval.required` | `approval_id, tool, args, risk`       | 审批弹窗           |
| `citation`          | `sources[]`                           | 引用来源           |
| `usage`             | `tokens_in, tokens_out, cost`         | 底部统计           |
| `run.completed`     | `finish_reason`                       | 结束流式状态       |
| `run.error`         | `code, message`                       | 错误提示           |
| `: heartbeat`       | 注释行                                | 忽略               |

每帧带 `id:` 以支持 `Last-Event-ID` 重放；事件命名可以参考 AG-UI 协议，但不必引入整套 SDK。

### 4.5 数据模型（PostgreSQL）

| 表                                               | 关键字段                                                     |
| ------------------------------------------------ | ------------------------------------------------------------ |
| `ai_conversation`                                | id, tenant_id, user_id, agent_id, title, archived            |
| `ai_message`                                     | id, conversation_id, role, content, parts(jsonb), status, usage |
| `ai_run`                                         | id, conversation_id, status, trace_id, error, started_at     |
| `ai_tool_call`                                   | id, run_id, name, args, result, approval_status              |
| `ai_agent`                                       | id, tenant_id, name, system_prompt, model, tools, kb_ids, config |
| `ai_knowledge_base` / `ai_document` / `ai_chunk` | tenant_id, doc_id, content, metadata, embedding              |
| `ai_feedback`                                    | message_id, rating, comment                                  |
| `ai_usage`                                       | run_id, tokens, cost, provider                               |

多租户表统一带 `tenant_id`，检索前先过滤（建议配合 Postgres RLS），**绝不能先检索再过滤**。

### 4.6 RAG 方案

调研到 2026 年的生产共识是：**混合检索 + 重排**已经不是优化项，而是基线。

1. **入库**：对象存储 → 解析（PyMuPDF/python-docx/unstructured）→ 结构化清洗 → 按标题/段落切片（约 512 token，10–15% 重叠）→ Embedding → 写 pgvector，保留 doc/page/chunk 元数据
2. **检索**：query 改写（可选）→ dense top 50 + 全文/BM25 top 50 → RRF 融合 → cross-encoder 重排取 top 5–10
3. **生成**：上下文带编号，要求模型输出引用；前端展示可点击来源
4. **选型**：已有 Postgres 就用 pgvector（百万级以内足够）；数据量再大再考虑 Milvus/Qdrant。中文 BM25 可用 `zhparser`/`pg_jieba`，或先做 dense + rerank 的 MVP
5. **模型**：Embedding 可选 bge-m3（中英混合友好）或厂商 API；Rerank 可选 bge-reranker-v2-m3 / Cohere Rerank
6. **评估**：先建 100–300 条「问题 → 正确片段」金标，跟踪 Recall@k、引用命中率、faithfulness；否则调优全靠感觉

### 4.7 工具、MCP 与人审

- 工具注册表统一描述：`name / description / JSON Schema / 是否只读 / 超时 / 权限 / 限流`
- 首期只开放**只读工具**：知识库检索、当前时间、计算器、只读业务查询
- 写操作（改数据、发消息、下单、删文件）必须 **HITL 审批**：Agent 发出 `approval.required`，前端弹窗，用户确认后调 `/approve` 继续
- 外部工具优先用 **MCP** 接入，避免为每个系统写私有协议；MCP 工具同样要过白名单和权限
- 安全上要明确：模型输出不能直接当指令执行；工具参数要二次校验；禁止把用户凭证透传给 Agent；工具调用全程审计

### 4.8 安全清单

- API Key 只在服务端，前端和 Express 都不持有模型密钥
- Prompt 注入防护：系统提示与用户内容分隔、工具白名单、只读优先、敏感操作人审
- Markdown/XSS：DOMPurify + CSP
- 限流、输入长度、文件类型/大小限制、病毒扫描
- 日志脱敏，不记录完整 prompt 中的个人信息
- 成本控制：按用户/租户配额，单次 max tokens，工具超时，异常熔断

---

## 5. 关键风险与对策

| 风险                                            | 等级 | 对策                                                         |
| ----------------------------------------------- | ---- | ------------------------------------------------------------ |
| SSE 经 Express/Nginx 后被缓冲，token 一次性到达 | 高   | 关闭 compression、`X-Accel-Buffering: no`、`proxy_buffering off`、`proxy_read_timeout 3600s`、15s 心跳 |
| 流式 Markdown 每 token 重渲染导致卡顿           | 高   | 50–100ms 批量更新、虚拟列表、Shiki 动态导入                  |
| Agent 答非所问 / 检索召回差                     | 高   | 结构化切片 + 混合检索 + 重排 + 金标评估集                    |
| 工具被诱导执行危险操作                          | 高   | 只读优先、写操作人审、参数校验、最小权限、审计               |
| 用户关闭页面后仍消耗 token                      | 中   | AbortController 全链路传递、`request.is_disconnected()`、服务端取消 |
| 管理台交互不适合聊天                            | 中   | AI 工作台作为独立页面，必要时后续加全屏布局，不硬塞进原内容区 |
| 多租户数据串库                                  | 中   | 所有查询强制 tenant_id，RLS，检索前过滤                      |
| 范围蔓延到多智能体                              | 中   | 首期锁定「单 Agent + RAG + 只读工具」，按验收标准推进        |

---

## 6. 分期实施计划

按 1 名前端 + 1 名 Python 后端 + 0.5 名 Express 后端估算：

| 阶段              | 周期   | 内容                                                         | 验收标准                                                  |
| ----------------- | ------ | ------------------------------------------------------------ | --------------------------------------------------------- |
| **P0 技术验证**   | 2–3 天 | 打通「Vue → Express → FastAPI → 模型」全链路 SSE；验证停止、刷新、Nginx 透传 | 首 token 可感知流式；停止后服务端停止计费；生产代理不缓冲 |
| **P1 MVP**        | 2–3 周 | AI 工作台、会话持久化、Markdown/代码渲染、单 Agent 问答、文档上传+RAG 引用、现有权限接入 | 内部 20 人可用；回答带来源；异常可重试                    |
| **P2 工具与审批** | 3–4 周 | 只读业务工具、工具调用可视化、HITL 审批、Agent 配置页、配额与审计 | 写操作必须审批；工具调用可追溯；超限被拦截                |
| **P3 进阶**       | 4–6 周 | 混合检索+重排、评估闭环、长期记忆、多智能体/工作流、嵌入式助手、语音 | 金标集指标达标；成本与延迟可控                            |

**建议先做 P0 再立项**：用 2–3 天把 SSE 全链路和生产代理配置验证掉，这是整个方案里最容易「本地好、线上坏」的部分。

---

## 7. 需要你确认的 4 个问题

1. **「python express」具体指什么？** Python 侧是 FastAPI/Flask/Django 哪个？Express 目前负责登录、业务 API、文件中的哪些？
2. **智能体首要场景是什么？** 知识库问答、业务流程自动化（调接口改数据）、还是多智能体协作？这决定 P1 的范围。
3. **模型与合规**：用国内 API（DeepSeek/通义/智谱）还是 OpenAI/Claude？是否允许数据出境？是否要求私有化部署？
4. **规模与形态**：大概多少用户/并发？只需要管理台内嵌，还是也要独立全屏聊天页和移动端？

确认后我可以把方案收敛成具体的接口契约、目录清单和任务拆解（仍然不写代码）。

---

## 参考资料

- [AG-UI 核心架构](https://docs.ag-ui.com/concepts/architecture)
- [Microsoft Agent Framework × AG-UI](https://learn.microsoft.com/zh-hk/agent-framework/integrations/by-component/ui/ag-ui/getting-started)
- [FastAPI + agent 端到端部署示例](https://github.com/AI-Shipping-Labs/workshops/blob/main/2026/2026-04-21-end-to-end-agent-deployment/README.md)
- [SSE 流式架构 ADR](https://github.com/jgouviergmail/LIA-Assistant/blob/main/docs/architecture/ADR-018-SSE-Streaming-Pattern.md)
- [FastAPI SSE 端点模板](https://github.com/jeremylongshore/tons-of-skills-marketplace/blob/main/plugins/saas-packs/langchain-py-pack/skills/langchain-langgraph-streaming/references/sse-endpoint-template.md)
- [Vercel AI SDK 流协议](https://ai-sdk.dev/docs/ai-sdk-ui/stream-protocol)
- [Vue 流式 Markdown 渲染实践](https://juejin.cn/post/7560657201415045154)
- [markstream-vue（Vue 3 流式 Markdown）](https://github.com/Simon-He95/markstream-vue)
- [2026 RAG 定义与实践](https://futureagi.com/blog/what-is-retrieval-augmented-generation-2026/)
- [RAG 生产化：向量库选型与评测](https://cloud.tencent.cn/developer/article/2756515)
- [MCP Tools 规范](https://modelcontextprotocol.io/specification/2025-03-26/server/tools)
- [Google Cloud MCP 安全指南](https://docs.cloud.google.com/mcp/ai-security-safety)
- [MCP 工具审批缺失的实证研究](https://browse-export.arxiv.org/abs/2611.02527)
- [2026 Agent 框架选型决策树](https://machinelearningmastery.com/choosing-the-right-agentic-ai-framework-for-2026-a-decision-tree-approach/)
- [AWS：2026 Agent 框架选型](https://builder.aws.com/content/3AzsgG6TreTO3uLRqpWNxfEyUhe)
- [SSE 在生产代理后缓冲的排查](https://dev.to/libme/token-streaming-works-locally-but-arrives-all-at-once-in-production-finding-the-buffer-1o9g)
- [Nginx SSE 缓冲修复](https://dev.to/ahmedspurs/server-sent-events-arrive-all-at-once-behind-nginx-the-buffering-fix-c4n)
- [Express SSE flush 问题](https://www.volcengine.com/article/3710202)