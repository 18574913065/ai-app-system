# P5 架构重构：LangGraph 编排与融合检索

> 日期：2026-12-19
> 状态：**已实现并通过自动化测试、接口实测与浏览器实测**
> 前一阶段：[P4 流程优化和bug修复.md](./P4%20流程优化和bug修复.md)
> 相关方案：[实施方案：AI 智能体 v2.md](./实施方案：AI%20智能体%20v2.md)

---

## 1. 背景与目标

上一阶段的 AI 链路存在四个主要问题：

| 问题 | 原实现 | 影响 |
| --- | --- | --- |
| 意图路由靠关键词 | `runtime.py` 中 50+ 中文关键词与 8 条正则判断是否查库、是否写操作 | 新说法要不断补规则，概念解释与业务查询容易误判 |
| 工具循环为手写 | `for` 循环最多执行 3 轮工具调用 | 无法优雅支持暂停、恢复、人工确认 |
| 模型层为手写 HTTP | `llm.py` 用 `httpx` 手工解析 SSE 与拼装 `tool_calls` | 换模型或协议要改解析逻辑，无流式聚合与重试封装 |
| 知识库只做向量检索 | `search.py` 纯 pgvector 余弦检索 | 工单号、设备型号等精确词召回弱，无关键词互补 |

本次重构目标：

1. 引入 LangGraph 状态图编排，用 LLM 结构化输出替代关键词路由
2. 引入 LlamaIndex `BaseRetriever` 抽象，实现向量 + 关键词双路召回与 RRF 融合
3. 写操作（新建 / 修改 / 关闭工单）执行前通过 `interrupt` 暂停，等待用户确认
4. 保持原有 SSE 事件契约，前端交互尽量平滑升级
5. 验证通过后删除旧链路，只保留一套代码

---

## 2. 技术选型

| 领域 | 选型 | 说明 |
| --- | --- | --- |
| 编排 | `langgraph` + `langchain-core` | 状态图节点编排、`interrupt` 人工确认、checkpointer |
| 模型调用 | `langchain-openai` | DeepSeek 走 OpenAI 兼容协议；`thinking: disabled` 固定快速模式 |
| RAG 检索抽象 | `llama-index-core` | 只用 `BaseRetriever` / `TextNode` / `NodeWithScore` |

选型决策：

- **只引入 `llama-index-core`**，不引入 `-vector-stores-postgres`、`-embeddings-dashscope`、`-postprocessor-dashscope-rerank`：现有 pgvector 查询、DashScope embedding 与 gte-rerank 调用已可用，无需替换为封装
- **不使用 `QueryFusionRetriever`**：其构造时强制解析 `Settings.llm`，即使 `num_queries=1` 也要求安装 `llama-index-llms-openai`，因此 RRF 以 15 行纯函数实现
- **模型客户端按模型名复用**：每次新建 `ChatOpenAI` 会新建 httpx 客户端，实测本机约三分之一概率出现 TLS 握手偶发失败；改为 `lru_cache` 复用后 12/12 稳定

---

## 3. 总体架构

### 3.1 改造前

```text
/api/ai/runs/stream
  └─ runtime.stream_agent（手写工具循环）
       ├─ 关键词/正则判断是否业务查询
       ├─ llm.stream_chat_completion（httpx 手写解析）
       ├─ tools.execute_tool
       └─ knowledge.search_knowledge（纯向量）
```

### 3.2 改造后

```text
/api/ai/runs/stream
  └─ graph.stream_agent_graph
       ├─ router 节点：LLM 结构化输出 IntentDecision（超时/失败回退关键词）
       ├─ agent 节点：bind_tools 调用模型，产出 pending_calls
       ├─ tool_exec 节点：逐条执行工具；写工具先 interrupt 等待确认
       ├─ generate 节点：知识库/闲聊直接流式生成
       └─ knowledge.search_knowledge → retrieval.search_knowledge_fusion
            ├─ VectorChunkRetriever（pgvector 向量候选）
            ├─ KeywordChunkRetriever（工单号/型号精确词或中文二元组）
            ├─ reciprocal_rank_fusion（RRF）
            └─ rerank_sources（gte-rerank，失败降级）
```

---

## 4. 后端改造

### 4.1 `app/agent/graph.py`

**状态定义**

```python
class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    intent: str
    rounds: int
    pending_calls: list[dict[str, Any]]
```

**节点与边**

- `router`：调用 `chat_model(...).with_structured_output(IntentDecision)`，输出 `chat / knowledge / mes_query / mes_write`；捕获超时、APIError、解析异常后回退 `fallback_intent`（沿用关键词、正则判断）
- `agent`：根据意图与轮次绑定工具；`mes_query` 首轮绑定只读工具并 `tool_choice="required"`；返回 `pending_calls` 列表
- `tool_exec`：每次只处理 `pending_calls[0]`，执行完回到 `tool_exec` 或 `agent`；保证节点重放不重复执行已完成的工具
- `generate`：普通问答直接调用模型生成，不绑工具
- 流的透传：`stream_mode=["messages", "custom", "updates"]`，仅透传 `agent` / `generate` 节点的 token，路由节点内容不外泄

**写操作确认**

```python
if spec is not None and spec.write:
    decision = interrupt({"tool_call_id": call_id, "name": name, "args": args})
    accepted = isinstance(decision, dict) and decision.get("decision") == "accept"
```

- `interrupt` 放在写工具任何副作用之前，节点被恢复时会从头重放，因此可重入
- 用户拒绝：不调用 `execute_tool`，返回状态为 `rejected` 的工具结果与 `ToolMessage`
- 用户确认：恢复后正常发出 `tool.call`、执行 `execute_tool`、发出 `tool.result`

**Checkpointer**

- 使用进程内 `InMemorySaver`，`thread_id = run_id`
- 暂停时保留 checkpoint；正常完成、失败、取消时清理线程

**新增事件类型与统一承载**

以下类型统一收敛到 `graph.py`：

- `LLMChunk`、`LLMConfigError`、`LLMRequestError`
- `ToolCallEvent`、`ToolResultEvent`、`ToolConfirmEvent`
- 消息组装与兜底判断：`build_messages`、`trim_history`、`format_sources`、`tool_message_text`、`needs_live_business_tool`、`WRITE_PATTERNS` 等

### 4.2 `app/api/runs.py`

- `make_producer` 适配 `stream_agent_graph` 产出的事件类型
- 新增 SSE 事件 `run.paused`，携带 `run_id / conversation_id / message_id / tool_call_id / name / args`
- 暂停时落库：
  - `messages.status = "paused"`
  - `messages.parts = {"tools": [...], "pause": {"run_id", "tool_call_id"}}`
  - `runs.status = "paused"`，`finish_reason = "awaiting_confirmation"`，`finished_at = null`
- 新增接口 `POST /api/ai/runs/{run_id}/resume`：

```json
{ "decision": "accept" }
```

- 校验：运行归属、`status == "paused"`、checkpoint 是否存在；完成或失效后返回 409
- 恢复时沿用原 `assistant_message`，初始内容、工具 parts、token 统计从数据库读回，继续流式输出

### 4.3 `app/knowledge/retrieval.py` 与 `search.py`

- `VectorChunkRetriever`：pgvector 余弦距离召回，沿用 `knowledge_candidate_k`、`knowledge_min_similarity`
- `KeywordChunkRetriever`：
  - 优先抽取工单号、设备型号（如 `WO-20261213-003`、`ck9123`）
  - 无精确词时退化为中文二元组
  - 用 `ilike` 匹配，按命中词占比打分
- `reciprocal_rank_fusion`：按 `1 / (k + rank)` 累加多路排名
- 单路异常只降级该路；embedding 未配置跳过向量路
- `search.py` 仅保留 `search_knowledge` 入口，直接调用融合检索

### 4.4 配置与依赖

`pyproject.toml` 新增：

```toml
langchain-core>=1.0,<2.0
langchain-openai>=1.0,<2.0
langgraph>=1.0,<2.0
llama-index-core>=0.14,<0.15
```

`config.py` 新增 / 调整：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `ROUTER_MODEL` | 空 | 意图路由模型，留空复用 `DEEPSEEK_CHAT_MODEL` |
| `ROUTER_TIMEOUT_SECONDS` | 8 | 路由调用超时，超时回退关键词 |
| `KNOWLEDGE_KEYWORD_CANDIDATE_K` | 20 | 关键词路候选数 |
| `KNOWLEDGE_RRF_K` | 60 | RRF 公式中的 k |

移除：`AGENT_ENGINE`、`RETRIEVAL_ENGINE`（旧链路与旧检索分支已删除）

### 4.5 删除旧链路

删除以下文件及相关引用：

- `server/app/agent/runtime.py`：手写工具循环
- `server/app/agent/llm.py`：旧 `httpx` DeepSeek 客户端
- `server/tests/test_agent_runtime.py`
- `app/knowledge/search.py` 中的纯向量检索实现
- `app/api/runs.py` 中的引擎选择分支
- `.env.example` 与 README 中的旧开关说明

---

## 5. 前端改造

| 文件 | 改动 |
| --- | --- |
| `src/api/ai.ts` | 新增 `resumeRun(runId, decision, onEvent)`；`ChatToolCall.status` 增加 `pending`、`rejected`；新增 `ChatPause` 类型 |
| `src/store/modules/aiChat.ts` | 处理 `run.paused`；`tool.call` 更新已有 pending 工具卡而不重复插入；新增 `resume(message, decision)`；抽出 `consumeStream` 复用流式收尾逻辑；重载消息时从 `parts.pause` 恢复暂停态 |
| `src/components/AiChat/ToolCallList.vue` | 待确认时展示参数卡片与“确认执行 / 取消”按钮；状态标签新增“待确认”“已取消” |
| `src/components/AiChat/MessageItem.vue` | 暂停态显示“等待确认”标签，向父级转发确认 / 取消事件 |
| `src/views/ai/chat/index.vue` | 接收消息确认事件并调用 `store.resume` |

---

## 6. 协议与状态

### 6.1 SSE 事件

| 事件 | 触发时机 | 关键字段 |
| --- | --- | --- |
| `run.started` | 首次请求 / 恢复请求开始 | `run_id`、`conversation_id`、`message_id`、`conversation_title` |
| `message.delta` | 生成文本增量 | `delta` |
| `reasoning.delta` | 推理内容增量（兼容保留） | `delta` |
| `tool.call` | 工具开始执行 | `tool_call_id`、`name`、`args` |
| `tool.result` | 工具执行结束 | `tool_call_id`、`status`、`summary`、`duration_ms` |
| `run.paused` | 写工具等待确认 | `run_id`、`conversation_id`、`message_id`、`tool_call_id`、`name`、`args` |
| `usage` | token 用量 | `tokens_in`、`tokens_out` |
| `citation` | 回答引用了知识库来源 | `sources` |
| `run.completed` | 运行结束（含取消） | `finish_reason` |
| `run.error` | 运行失败 | `code`、`message` |

### 6.2 运行与消息状态

```text
消息：streaming → complete
              ├→ paused → streaming → complete
              ├→ cancelled
              └→ error
运行：running → completed
             ├→ paused → running → completed
             ├→ cancelled
             └→ error
```

---

## 7. 验证结果

### 7.1 自动化测试

```bash
cd server
.venv/Scripts/python.exe -m pytest -q
```

结果：**57 passed**

覆盖范围：

- 意图兜底、消息组装、事件映射、流式节点过滤
- 真实 LangGraph 状态图拓扑与首轮只读工具强制
- 写操作暂停、拒绝不执行、确认只执行一次、重复恢复 409
- 关键词抽取、RRF 排序、非 PostgreSQL 直接返回空
- SSE 持久化、引用来源、取消、限流、鉴权

### 7.2 真实链路验证

- 业务查询：“现在有哪些设备空闲” → 正确调用 `mes_equipment_query` 并返回设备信息
- 概念问答：“解释一下生产工单的状态流转” → 不触发工具直接生成
- 写操作拒绝：创建工单请求先 `run.paused`，`resume(reject)` 后 `tool.result: rejected`，未产生工单
- 写操作确认：`run.paused` 后 `resume(accept)` 创建成功，工单 `WO-20261218-003`，验证后已清理
- 浏览器实测：出现“需要确认”卡片 → 点击“取消” → 工具显示“已取消” → 助手回复取消完成，无页面报错

### 7.3 前端检查

```bash
pnpm typecheck
pnpm exec eslint src/api/ai.ts src/store/modules/aiChat.ts src/components/AiChat/ToolCallList.vue src/components/AiChat/MessageItem.vue src/views/ai/chat/index.vue
pnpm lint:stylelint
```

均通过。

---

## 8. 已知限制与后续方向

1. **Checkpointer 为进程内 `InMemorySaver`**：单 API worker 部署下可用；后端进程重启后，暂停中的确认状态会失效，再点击确认返回 409。若需跨重启保留，可替换为 SQLite / Postgres checkpointer
2. **DashScope 连通性验证待补**：当前环境访问 DashScope 超时，融合检索已用真实 pgvector 数据与库内真实向量验证排序结果；需在连通 DashScope 的环境中补测真实 embedding 与 gte-rerank
3. **后续可选增强**：并行工具调用、节点级 tracing、路由评测集、知识库引用在恢复后的保留优化
