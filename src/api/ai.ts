import { http } from "@/utils/http";
import { postSSE, type ServerSentEvent } from "@/utils/sse";

export interface ConversationItem {
  id: number;
  title: string;
  archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface ChatMessageItem {
  id: number | string;
  role: "user" | "assistant";
  content: string;
  status: string;
  created_at?: string;
}

export interface ApiResult<T> {
  success: boolean;
  data: T;
}

export interface ChatStream {
  controller: AbortController;
  done: Promise<void>;
}

export const getConversations = (includeArchived = false) => {
  return http.request<ApiResult<ConversationItem[]>>(
    "get",
    "/api/ai/conversations",
    { params: { include_archived: includeArchived } }
  );
};

export const createConversation = (title?: string) => {
  return http.request<ApiResult<ConversationItem>>(
    "post",
    "/api/ai/conversations",
    { data: title ? { title } : {} }
  );
};

export const updateConversation = (
  id: number,
  data: { title?: string; archived?: boolean }
) => {
  return http.request<ApiResult<ConversationItem>>(
    "patch",
    `/api/ai/conversations/${id}`,
    { data }
  );
};

export const deleteConversation = (id: number) => {
  return http.request<ApiResult<{ id: number }>>(
    "delete",
    `/api/ai/conversations/${id}`
  );
};

export const getMessages = (id: number) => {
  return http.request<ApiResult<ChatMessageItem[]>>(
    "get",
    `/api/ai/conversations/${id}/messages`
  );
};

export const streamChat = (
  payload: {
    content: string;
    conversation_id?: number | null;
    regenerate?: boolean;
  },
  onEvent: (event: ServerSentEvent) => void | Promise<void>
): ChatStream => {
  const controller = new AbortController();
  const done = postSSE("/api/ai/runs/stream", payload, {
    signal: controller.signal,
    onEvent
  });
  return { controller, done };
};

export const cancelRun = (runId: string) => {
  return http.request<ApiResult<{ run_id: string; status: string }>>(
    "post",
    `/api/ai/runs/${runId}/cancel`
  );
};
