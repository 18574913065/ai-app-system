# P4 流程优化和 Bug 修复

> 日期：2026-12-15
> 状态：**已实现并通过自动化测试与浏览器实测**
> 前一阶段：[P3 进度记录.md](./P3%20进度记录.md)

---

## 1. 完成情况总览

| 项目                 | 结果 | 说明                                                       |
| -------------------- | ---- | ---------------------------------------------------------- |
| AI 流式打字机效果    | ✅   | `assistant` 原始对象不触发响应式 → 改用 `reactive()` 包装   |
| 后端报错文案透传     | ✅   | axios 错误拦截器提取 `detail` 写入 `error.message`          |
| 移除工单详情报工入口 | ✅   | 报工统一走 `/mes/reports`，详情保留完工/累计完工/操作记录   |
| 报工超量硬拒绝       | ✅   | `累计 + 本次 > 工单数量` → 400，前后端一致                  |
| 完工不足需显式确认   | ✅   | 后端 `confirm_short` 校验；不足时前端弹窗确认               |
| AI 工具不可绕过校验  | ✅   | `_update_handler` 丢弃 `confirm_short`，模型无法传参绕过    |
| 输入框聚焦体验       | ✅   | 新建/切换会话/示例词条/发送/停止/重新生成后聚焦输入框       |

---

## 2. Bug 修复

### 2.1 AI 流式输出没有打字机效果 ✅

**现象**

- AI 回答一次性整段出现，没有逐字打字机效果
- 打字机光标（`typing-cursor`）从头到尾不闪
- 工具调用卡片、引用来源也是回答结束后才一起冒出

**根因**

`src/store/modules/aiChat.ts` 的 `send()` 中：

```ts
const assistant: ChatMessage = { ... };
this.messages.push(assistant); // Vue 存的是原始对象
flushTarget = assistant;        // 抓到的是原始对象，不是响应式代理
...
flushTarget.content += pendingDelta; // 绕过 Proxy，不触发更新
```

后端确实逐 chunk `yield`，前端 80ms 节流的 `flushDelta()` 也正常执行，但写入的是**原始对象**，绕过了 Vue 的 Proxy `set` 陷阱，不会触发响应式更新。内容一直攒到 `finally` 里 `syncAfterRun()` → `loadMessages()` 执行 `this.messages = result.data.map(...)`（store 赋值，走 Proxy）时，才一次性渲染出来。

`assistant.status`、`assistant.tools.push()`、`assistant.sources`、`assistant.usage` 同样是原始对象写入，所以光标、工具卡片、来源都受影响。

**修复**

```ts
const assistant = reactive<ChatMessage>({
  id: `local-assistant-${Date.now()}`,
  role: "assistant",
  content: "",
  status: "streaming",
  pending: true,
  tools: []
});
```

`reactive(代理) === 代理`，`state.messages.find()` 返回同一引用，`flushTarget.content +=`、`status`、`tools` 等写入全部自动走上 Proxy。

**验证**

- 384 字回答分 **14 跳**推进，间隔约 **100ms**（对应 `FLUSH_INTERVAL = 80ms` + 定时器抖动）
- `message.status === 'streaming'` 实时生效，打字机光标正常闪烁

**说明**：流式链路本身没有问题，无需改动。

- 前端 `src/utils/sse.ts`：`postSSE` 使用 fetch + `ReadableStream` + `TextDecoder` 增量解析 SSE（axios 底层是 XHR，拿不到增量流，所以流式必须用 fetch）
- 后端 `server/app/api/runs.py`：`StreamingResponse` 逐 chunk `yield`
- 后端 `server/app/agent/llm.py`：httpx 流式读取 DeepSeek SSE

---

### 2.2 后端报错文案被 axios 吞掉 ✅

**现象**

后端校验失败（400/409）时，前端只显示 `Request failed with status code 400`，看不到真正的原因。

**根因**

`src/utils/http/index.ts` 响应拦截器的 error 分支直接 reject axios error；各页面的 `readableError()` 取 `error.message` 就是 axios 默认文案。后端返回的错误体格式是 `{"detail": "..."}`，没有被提取。

**修复**

在响应拦截器的 error 分支里把 `response.data.detail`（字符串）或 `response.data.message` 写入 `error.message`。FastAPI 422 校验错误的 `detail` 是数组，跳过不处理。

**效果**

例如超量报工时可以正确显示：

```
报工超出工单数量：已报 0，本次 13，工单数量 12.00
```

---

## 3. 流程优化

### 3.1 移除工单详情里的重复报工入口 ✅

**背景**

生产报工已有独立菜单（`/mes/reports`），工单详情抽屉里的「报工」按钮与它完全重复：

| 对比项     | 工单详情抽屉            | 生产报工菜单            |
| ---------- | ----------------------- | ----------------------- |
| 接口       | `createProductionLog`   | `createProductionLog`   |
| 表单字段   | 数量 + 备注             | 数量 + 备注             |
| 校验       | 数量必填                | 数量必填                |
| 权限       | admin 或负责人          | admin 或负责人          |
| 后端权限   | 403 强制                | 403 强制                |

**改动**

`src/views/mes/workorders.vue` 移除：

- 详情里的「报工」按钮及 `v-else-if` 分支
- 报工弹窗（表单、校验、提交）
- `openLogForm` / `submitLog` / `logForm` / `logRules` / `logFormVisible` / `logFormRef` / `logFormSubmitting`
- 因此变为死代码的 `canReport`、`isAdmin`、`userStore`、`useUserStoreHook`、`createProductionLog`

**保留**

- 「完工」按钮（状态流转，管理动作）
- 「累计完工」（`totalLogQty` + `getProductionLogs`）
- 「操作记录」时间线（含报工记录标签）

移除约 100 行报工相关代码（该文件本次整体 +16 / −107 行，含 3.3 的完工确认改动）。报工规则以后只改 `src/views/mes/reports.vue` 一处即可。

---

### 3.2 报工超量硬拒绝 ✅

**规则**：报工时校验 `累计报工 + 本次报工 ≤ 工单数量`，超出直接拒绝。

**位置**：`server/app/services/mes.py` `create_production_log`

**错误文案**：

```
报工超出工单数量：已报 {logged}，本次 {payload.quantity}，工单数量 {order.quantity}
```

**说明**：未报工或报工后未达数量时不受影响；达到工单数量后不能再报。

---

### 3.3 完工不足需显式确认 ✅

**规则**：`in_progress → completed` 时，若累计报工 < 工单数量，且请求未传 `confirm_short: true`，返回 409。

**后端**

- `server/app/schemas/mes.py` → `WorkOrderUpdate` 新增 `confirm_short: bool = False`
- `server/app/services/mes.py` → `update_work_order`
  - 在 `EDITABLE_FIELDS` 校验之前 `data.pop("confirm_short")` 取出
  - 完工时校验 `累计报工 < target_quantity`，未确认则抛 `WorkOrderConflictError`（409）
  - `target_quantity` 取同一次请求里修改的 `quantity`，或当前 `order.quantity`
  - 错误文案：`累计报工 {logged} / {target_quantity}，未达工单数量；请先报工，或显式确认差异后完工`

**前端**

- `src/views/mes/workorders.vue` `advanceStatus()`：`status === "completed"` 且 `totalLogQty < Number(detail.quantity)` 时，弹窗文案变为：

  ```
  工单 WO-20261214-002 累计报工 0 / 12 件，未达工单数量。确认仍要完工？
  ```

  确认后传 `confirm_short: true`
- `src/api/ai.ts` → `WorkOrderPayload` 新增 `confirm_short?: boolean`

**不需要确认的情况**：累计报工 ≥ 工单数量时直接完工。

---

### 3.4 AI 工具不可绕过完工校验 ✅

**背景**：AI 的 MES 工具（`mes_work_order_update`）同样能修改工单状态，如果只在前端弹确认窗，AI 可以绕过弹窗直接完工。

**改动**：`server/app/agent/tools.py` `_update_handler` 中：

```python
# 完工差异确认只能由前端人工操作传入，AI 工具不允许绕过报工校验
data.pop("confirm_short", None)
```

- 工具参数 schema 本身没有暴露 `confirm_short` 给模型
- 即使模型在参数里硬塞了这个字段，也会被丢弃，仍被报工校验拦截

---

## 4. 输入框聚焦体验 ✅

**规则：点击才聚焦，不自动抢焦点。**

- 首次进入页面不自动聚焦
- AI 流式回答结束不自动聚焦
- 只响应用户的主动操作

| 场景                   | 行为                         |
| ---------------------- | ---------------------------- |
| 新建会话               | 聚焦输入框                   |
| 点历史会话             | 立即聚焦（不等历史消息拉完） |
| 点已选中的会话         | 聚焦                         |
| 点空状态示例词条       | 填入文本并聚焦               |
| 鼠标点「发送」按钮     | 发送后聚焦回输入框           |
| 键盘 Enter 发送        | 焦点天然保持                 |
| 点「停止生成」         | 聚焦输入框                   |
| 点「重新生成」         | 聚焦输入框                   |

**改动位置**

- `src/components/AiChat/ChatInput.vue`
  - 新增 `inputRef`（`InputInstance`）与 `focus()`，通过 `defineExpose({ fillText, focus })` 暴露
  - `submit()` 末尾调用 `focus()`
  - 新增 `handleStop()`（emit stop + focus），停止按钮改绑 `@click="handleStop"`
- `src/views/ai/chat/index.vue`
  - `handleSelect`：**先 `focus()` 再 `await store.selectConversation(id)`**，避免等接口回来才有光标
  - `handleCreate`：聚焦
  - `fillExample`：填充后聚焦
  - 新增 `handleRetry()`：重新生成后聚焦

---

## 5. 改动文件清单

| 文件                                       | 改动                                                     |
| ------------------------------------------ | -------------------------------------------------------- |
| `server/app/services/mes.py`               | 报工超量校验、完工不足校验                               |
| `server/app/schemas/mes.py`                | `WorkOrderUpdate.confirm_short`                          |
| `server/app/agent/tools.py`                | AI 更新工具丢弃 `confirm_short`                          |
| `server/tests/test_mes.py`                 | 更新流转测试 + 新增 2 个校验测试                         |
| `server/tests/test_agent_tools.py`         | 新增 AI 绕过测试                                         |
| `src/api/ai.ts`                            | `WorkOrderPayload.confirm_short`                         |
| `src/views/mes/workorders.vue`             | 移除重复报工入口 + 完工确认弹窗                          |
| `src/utils/http/index.ts`                  | 后端错误 `detail` 透传到 `error.message`                 |
| `src/store/modules/aiChat.ts`              | `assistant` 用 `reactive()` 包装，修复流式渲染           |
| `src/components/AiChat/ChatInput.vue`      | `focus()` 方法；发送/停止后聚焦                          |
| `src/views/ai/chat/index.vue`              | 会话切换/新建/示例/重试聚焦                              |

---

## 6. 验证结果

### 自动化

- 后端 `pytest`：**43 passed**
  - 更新 `test_status_transitions_and_invalid_jump`：未报工完工 409；带 `confirm_short` 放行
  - 新增 `test_production_log_cannot_exceed_order_quantity`：超量报工 400
  - 新增 `test_complete_after_full_reporting_needs_no_confirmation`：报满后完工无需确认
  - 新增 `test_ai_update_tool_cannot_bypass_short_completion`：AI 工具传 `confirm_short` 仍被拦截
- 前端 `pnpm typecheck`、ESLint：通过

### 浏览器实测（PostgreSQL）

| 场景                                  | 结果                                                       |
| ------------------------------------- | ---------------------------------------------------------- |
| 12 件工单报 13 件                     | 400，提示「报工超出工单数量：已报 0，本次 13，工单数量 12.00」，数据库未写入 |
| 0 报工工单点「完工」                  | 弹出确认「工单 WO-20261214-002 累计报工 0 / 12 件，未达工单数量。确认仍要完工？」 |
| 确认弹窗点取消                        | 工单状态不变，仍为「生产中」                               |
| AI 流式回答                           | 384 字分 14 跳，间隔约 100ms                               |

---

## 7. 遗留与后续

- **历史脏数据未修正**（按约定只改规则、不动旧数据）：
  - 3 张 0 报工却已完工/已关闭的工单：`WO-20261213-001`、`WO-20261213-002`、`WO-20261214-001`
  - 1 张超报：`WO-20261213-003`（塑料，数量 1，累计报工 2 件）
- **完工不足是软校验**：`confirm_short` 是显式确认，不是硬性禁止；没有「已终止」状态，做不满的工单仍走「完工」+ 确认
- **方案 B（渲染层增量优化）未做**：当前长回答全量重渲染 markdown，实测 384 字流畅；如遇长回答掉帧再评估
- **未提交**：以上改动均在工作区，尚未 commit
