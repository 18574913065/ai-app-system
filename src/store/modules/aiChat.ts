import { reactive } from "vue";
import { defineStore } from "pinia";
import {
  cancelRun,
  deleteConversation,
  getConversations,
  getMessages,
  resumeRun,
  streamChat,
  updateConversation,
  type ChatMessageItem,
  type ChatPause,
  type ChatSource,
  type ChatStream,
  type ChatToolCall,
  type ConversationItem
} from "@/api/ai";
import { useUserStoreHook } from "@/store/modules/user";
import { store } from "../utils";
import type { ServerSentEvent } from "@/utils/sse";

const FLUSH_INTERVAL = 80;

let flushTimer: ReturnType<typeof setTimeout> | undefined;
let pendingDelta = "";
let flushTarget: ChatMessage | null = null;
let activeController: AbortController | null = null;
let streamSeq = 0;
let messageLoadSeq = 0;

export interface ChatMessage extends ChatMessageItem {
  pending?: boolean;
  sources?: ChatSource[];
  tools?: ChatToolCall[];
  pause?: ChatPause;
  usage?: { tokens_in: number; tokens_out: number };
}

interface StreamData {
  run_id?: string;
  conversation_id?: number;
  message_id?: number;
  conversation_title?: string;
  delta?: string;
  tokens_in?: number;
  tokens_out?: number;
  finish_reason?: string;
  message?: string;
  sources?: ChatSource[];
  tool_call_id?: string;
  name?: string;
  args?: Record<string, unknown>;
  status?: "running" | "success" | "error";
  summary?: string;
  duration_ms?: number;
}

function readableError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "请求失败，请稍后重试";
}

export const useAiChatStore = defineStore("ai-chat", {
  state: () => ({
    owner: "",
    conversations: [] as ConversationItem[],
    currentId: null as number | null,
    messages: [] as ChatMessage[],
    loadingConversations: false,
    loadingMessages: false,
    running: false,
    runId: "",
    error: ""
  }),
  actions: {
    ensureOwner() {
      const username = useUserStoreHook().username;
      if (this.owner && this.owner !== username) {
        // 账号切换：清空上一个账号的会话、消息和运行状态
        this.$reset();
      }
      this.owner = username;
    },
    async loadConversations() {
      this.ensureOwner();
      this.loadingConversations = true;
      try {
        const result = await getConversations();
        this.conversations = result.data;
      } catch (error) {
        this.error = readableError(error);
      } finally {
        this.loadingConversations = false;
      }
    },
    startNewChat() {
      if (this.running) return;
      this.currentId = null;
      this.messages = [];
      this.error = "";
    },
    async selectConversation(id: number) {
      this.ensureOwner();
      if (this.running || this.currentId === id) return;
      this.currentId = id;
      this.messages = [];
      this.error = "";
      await this.loadMessages(id);
    },
    async loadMessages(id: number) {
      const seq = ++messageLoadSeq;
      this.loadingMessages = true;
      try {
        const result = await getMessages(id);
        if (seq !== messageLoadSeq || this.currentId !== id) return;
        this.messages = result.data.map(message => ({
          ...message,
          pending: false,
          sources: message.parts?.sources ?? [],
          tools: message.parts?.tools ?? [],
          pause: message.parts?.pause ?? undefined
        }));
      } catch (error) {
        if (seq !== messageLoadSeq) return;
        const message = readableError(error);
        if (message.includes("会话不存在")) {
          this.currentId = null;
          this.messages = [];
          this.error = "会话不存在，已刷新会话列表";
          await this.loadConversations();
          return;
        }
        this.error = message;
      } finally {
        if (seq === messageLoadSeq) this.loadingMessages = false;
      }
    },
    async renameConversation(id: number, title: string) {
      const trimmed = title.trim();
      if (!trimmed) return;
      try {
        const result = await updateConversation(id, { title: trimmed });
        const target = this.conversations.find(item => item.id === id);
        if (target) target.title = result.data.title;
      } catch (error) {
        this.error = readableError(error);
      }
    },
    async removeConversation(id: number) {
      try {
        await deleteConversation(id);
        this.conversations = this.conversations.filter(item => item.id !== id);
        if (this.currentId === id) {
          this.currentId = null;
          this.messages = [];
        }
      } catch (error) {
        this.error = readableError(error);
      }
    },
    flushDelta() {
      if (pendingDelta && flushTarget) {
        flushTarget.content += pendingDelta;
      }
      pendingDelta = "";
    },
    handleEvent(event: ServerSentEvent, assistant: ChatMessage) {
      let data: StreamData;
      try {
        data = JSON.parse(event.data) as StreamData;
      } catch {
        return;
      }
      if (event.event === "run.started") {
        this.runId = data.run_id ?? "";
        if (data.conversation_id) {
          this.currentId = data.conversation_id;
          assistant.id = data.message_id ?? assistant.id;
          const existing = this.conversations.find(
            item => item.id === data.conversation_id
          );
          if (existing) {
            if (data.conversation_title) {
              existing.title = data.conversation_title;
            }
          } else {
            const now = new Date().toISOString();
            this.conversations.unshift({
              id: data.conversation_id,
              title: data.conversation_title ?? "新会话",
              archived: false,
              created_at: now,
              updated_at: now
            });
          }
        }
      } else if (event.event === "message.delta") {
        pendingDelta += data.delta ?? "";
        if (!flushTimer) {
          flushTimer = setTimeout(() => {
            flushTimer = undefined;
            this.flushDelta();
          }, FLUSH_INTERVAL);
        }
      } else if (event.event === "citation") {
        assistant.sources = data.sources ?? [];
      } else if (event.event === "tool.call") {
        assistant.tools = assistant.tools ?? [];
        const existing = assistant.tools.find(
          item => item.tool_call_id === data.tool_call_id
        );
        if (existing) {
          existing.name = data.name ?? existing.name;
          existing.args = data.args ?? existing.args;
          existing.status = "running";
        } else {
          assistant.tools.push({
            tool_call_id: data.tool_call_id ?? "",
            name: data.name ?? "",
            args: data.args ?? {},
            status: "running"
          });
        }
      } else if (event.event === "tool.result") {
        const tool = assistant.tools?.find(
          item => item.tool_call_id === data.tool_call_id
        );
        if (tool) {
          tool.status = data.status ?? "success";
          tool.summary = data.summary;
          tool.duration_ms = data.duration_ms;
        }
      } else if (event.event === "run.paused") {
        const toolCallId = data.tool_call_id ?? "";
        assistant.tools = assistant.tools ?? [];
        const existing = assistant.tools.find(
          item => item.tool_call_id === toolCallId
        );
        if (existing) {
          existing.name = data.name ?? existing.name;
          existing.args = data.args ?? existing.args;
          existing.status = "pending";
        } else {
          assistant.tools.push({
            tool_call_id: toolCallId,
            name: data.name ?? "",
            args: data.args ?? {},
            status: "pending"
          });
        }
        assistant.pause = {
          run_id: data.run_id ?? "",
          tool_call_id: toolCallId
        };
        assistant.status = "paused";
      } else if (event.event === "usage") {
        assistant.usage = {
          tokens_in: data.tokens_in ?? 0,
          tokens_out: data.tokens_out ?? 0
        };
      } else if (event.event === "run.error") {
        this.error = data.message ?? "生成失败，请重试";
        assistant.pause = undefined;
        assistant.status = "error";
      } else if (event.event === "run.completed") {
        this.flushDelta();
        assistant.pause = undefined;
        assistant.status =
          data.finish_reason === "cancelled" ? "cancelled" : "complete";
      }
    },
    async send(content: string, options: { regenerate?: boolean } = {}) {
      this.ensureOwner();
      const text = content.trim();
      if (!text || this.running) return;
      this.error = "";
      if (!options.regenerate) {
        this.messages.push({
          id: `local-user-${Date.now()}`,
          role: "user",
          content: text,
          status: "complete",
          pending: true
        });
      }
      // 必须用 reactive 包装：后续 flushTarget.content += 、status、tools 等写入
      // 都要走 Proxy 才会触发更新；若直接持有原始对象，增量会攒到收尾一次性渲染。
      const assistant = reactive<ChatMessage>({
        id: `local-assistant-${Date.now()}`,
        role: "assistant",
        content: "",
        status: "streaming",
        pending: true,
        tools: []
      });
      this.messages.push(assistant);
      this.running = true;
      this.runId = "";
      pendingDelta = "";
      flushTarget = assistant;
      const runSeq = ++streamSeq;

      const conversationId = this.currentId;
      const stream = streamChat(
        {
          content: text,
          conversation_id: conversationId,
          regenerate: options.regenerate
        },
        event => this.handleEvent(event, assistant)
      );
      activeController = stream.controller;
      await this.consumeStream(stream, assistant, conversationId, runSeq);
    },
    async consumeStream(
      stream: ChatStream,
      assistant: ChatMessage,
      conversationId: number | null,
      runSeq: number
    ) {
      try {
        await stream.done;
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) {
          const message = readableError(error);
          if (message.includes("会话不存在")) {
            this.currentId = null;
            this.messages = [];
            this.error = "会话不存在，请新建会话";
            await this.loadConversations();
          } else {
            this.error = message;
            assistant.status = "error";
          }
        }
      } finally {
        this.flushDelta();
        if (flushTimer) {
          clearTimeout(flushTimer);
          flushTimer = undefined;
        }
        if (assistant.status === "streaming") {
          assistant.status = "cancelled";
        }
        const wasCancelled = assistant.status === "cancelled";
        assistant.pending = false;
        this.running = false;
        this.runId = "";
        activeController = null;
        // 主动取消时本地内容已经是最新的，服务端此时可能还没写完，避免读到旧状态。
        await this.syncAfterRun(conversationId, !wasCancelled, runSeq);
      }
    },
    async resume(message: ChatMessage, decision: "accept" | "reject") {
      this.ensureOwner();
      const pause = message.pause;
      if (!pause || this.running) return;
      this.error = "";
      this.running = true;
      this.runId = pause.run_id;
      pendingDelta = "";
      flushTarget = message;
      message.pause = undefined;
      message.status = "streaming";
      const runSeq = ++streamSeq;
      const stream = resumeRun(pause.run_id, decision, event =>
        this.handleEvent(event, message)
      );
      activeController = stream.controller;
      await this.consumeStream(stream, message, this.currentId, runSeq);
    },
    stop() {
      if (!this.running) return;
      const runId = this.runId;
      activeController?.abort();
      if (runId) {
        cancelRun(runId).catch(() => {
          // 运行可能已自然结束，取消接口返回 404 可忽略。
        });
      }
    },
    regenerate() {
      if (this.running) return;
      let index = -1;
      for (let i = this.messages.length - 1; i >= 0; i -= 1) {
        if (this.messages[i].role === "user") {
          index = i;
          break;
        }
      }
      if (index === -1) return;
      const lastUser = this.messages[index];
      this.messages.splice(index + 1);
      void this.send(lastUser.content, { regenerate: true });
    },
    async syncAfterRun(
      conversationId: number | null,
      reloadMessages = true,
      runSeq = streamSeq
    ) {
      try {
        const result = await getConversations();
        if (runSeq === streamSeq) this.conversations = result.data;
      } catch {
        // 列表同步失败不影响当前会话内容。
      }
      if (!reloadMessages || runSeq !== streamSeq) return;
      const target = conversationId ?? this.currentId;
      if (this.running || !target || target !== this.currentId) return;
      const seq = ++messageLoadSeq;
      try {
        const result = await getMessages(target);
        if (
          seq !== messageLoadSeq ||
          runSeq !== streamSeq ||
          this.currentId !== target
        ) {
          return;
        }
        this.messages = result.data.map(message => ({
          ...message,
          pending: false,
          sources: message.parts?.sources ?? [],
          tools: message.parts?.tools ?? [],
          pause: message.parts?.pause ?? undefined
        }));
      } catch {
        // 保留本地内容即可。
      }
    }
  }
});

export function useAiChatStoreHook() {
  return useAiChatStore(store);
}
