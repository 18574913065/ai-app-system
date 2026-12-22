import { http } from "@/utils/http";
import { postSSE, type ServerSentEvent } from "@/utils/sse";

export interface ConversationItem {
  id: number;
  title: string;
  archived: boolean;
  created_at: string;
  updated_at: string;
}

export interface ChatSource {
  document_id: number;
  chunk_id: number;
  filename: string;
  page: number | null;
  snippet: string;
  similarity: number;
  rerank_score?: number;
  ref_index?: number;
}

export interface ChatToolCall {
  tool_call_id: string;
  name: string;
  args?: Record<string, unknown> | null;
  status: "pending" | "running" | "success" | "error" | "rejected";
  summary?: string;
  duration_ms?: number;
}

export interface ChatPause {
  run_id: string;
  tool_call_id: string;
}

export interface ChatMessageItem {
  id: number | string;
  role: "user" | "assistant";
  content: string;
  status: string;
  parts?: {
    sources?: ChatSource[];
    tools?: ChatToolCall[];
    pause?: ChatPause;
  } | null;
  created_at?: string;
}

export type WorkOrderStatus =
  | "draft"
  | "released"
  | "in_progress"
  | "completed"
  | "closed";

export type WorkOrderPriority = "low" | "normal" | "high" | "urgent";

export interface WorkOrderItem {
  id: number;
  work_order_no: string;
  product_code: string;
  product_name: string;
  quantity: string | number;
  unit: string;
  status: WorkOrderStatus;
  priority: WorkOrderPriority;
  production_line: string | null;
  planned_start: string | null;
  planned_end: string | null;
  actual_start: string | null;
  actual_end: string | null;
  closed_at: string | null;
  assignee_id: number | null;
  assignee_name: string | null;
  equipment_id: number | null;
  equipment_no: string | null;
  completed_quantity: number | null;
  created_by: number;
  remark: string;
  created_at: string;
  updated_at: string;
}

export interface WorkOrderQuery {
  keyword?: string;
  status?: WorkOrderStatus;
  production_line?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
}

export interface WorkOrderList {
  success: boolean;
  data: WorkOrderItem[];
  total: number;
}

export interface WorkOrderPayload {
  product_code?: string;
  product_name?: string;
  quantity?: number;
  unit?: string;
  priority?: WorkOrderPriority;
  production_line?: string | null;
  planned_start?: string | null;
  planned_end?: string | null;
  assignee_id?: number | null;
  equipment_id?: number | null;
  remark?: string;
  status?: WorkOrderStatus;
  /** 完工时累计报工未达工单数量，需显式传 true 才放行 */
  confirm_short?: boolean;
}

export interface WorkOrderHistoryItem {
  id: number;
  action: string;
  user_id: number;
  user_name: string;
  detail: Record<string, unknown> | null;
  created_at: string;
}

export interface WorkOrderAssignee {
  id: number;
  username: string;
  nickname: string;
}

export type EquipmentStatus = "idle" | "in_use" | "maintenance";

export interface EquipmentItem {
  id: number;
  equipment_no: string;
  name: string;
  model: string;
  production_line: string | null;
  status: EquipmentStatus;
  remark: string;
  created_by: number;
  created_at: string;
  updated_at: string;
}

export interface EquipmentList {
  success: boolean;
  data: EquipmentItem[];
  total: number;
}

export interface EquipmentQuery {
  production_line?: string;
  status?: EquipmentStatus;
  page?: number;
  page_size?: number;
}

export interface EquipmentPayload {
  name?: string;
  model?: string;
  production_line?: string | null;
  status?: EquipmentStatus;
  remark?: string;
}

export interface ProductionLogItem {
  id: number;
  work_order_id: number;
  work_order_no: string;
  quantity: string | number;
  reporter_id: number;
  reporter_name: string | null;
  remark: string;
  created_at: string;
}

export interface ProductionLogList {
  success: boolean;
  data: ProductionLogItem[];
  total_quantity: string | number;
}

export interface KnowledgeDocumentItem {
  id: number;
  filename: string;
  mime: string;
  size: number;
  status: "pending" | "parsing" | "embedding" | "ready" | "failed";
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface ApiResult<T> {
  success: boolean;
  data: T;
}

export interface KnowledgeDocumentQuery {
  keyword?: string;
  status?: "processing" | "ready" | "failed";
  page?: number;
  page_size?: number;
}

export interface KnowledgeDocumentList {
  success: boolean;
  data: KnowledgeDocumentItem[];
  total: number;
  ready: number;
  processing: number;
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

export const resumeRun = (
  runId: string,
  decision: "accept" | "reject",
  onEvent: (event: ServerSentEvent) => void | Promise<void>
): ChatStream => {
  const controller = new AbortController();
  const done = postSSE(
    `/api/ai/runs/${runId}/resume`,
    { decision },
    { signal: controller.signal, onEvent }
  );
  return { controller, done };
};

export const getKnowledgeDocuments = (params: KnowledgeDocumentQuery = {}) => {
  return http.request<KnowledgeDocumentList>(
    "get",
    "/api/ai/knowledge/documents",
    { params }
  );
};

export const uploadKnowledgeDocument = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return http.request<ApiResult<KnowledgeDocumentItem>>(
    "post",
    "/api/ai/knowledge/documents",
    { data: form, timeout: 120000 }
  );
};

export const getKnowledgeDocumentStatus = (id: number) => {
  return http.request<ApiResult<KnowledgeDocumentItem>>(
    "get",
    `/api/ai/knowledge/documents/${id}/status`
  );
};

export const previewKnowledgeDocument = (id: number) => {
  return http.request<Blob>(
    "get",
    `/api/ai/knowledge/documents/${id}/preview`,
    { responseType: "blob" }
  );
};

export const deleteKnowledgeDocument = (id: number) => {
  return http.request<ApiResult<{ id: number }>>(
    "delete",
    `/api/ai/knowledge/documents/${id}`
  );
};

export const rebuildKnowledgeDocument = (id: number) => {
  return http.request<ApiResult<KnowledgeDocumentItem>>(
    "post",
    `/api/ai/knowledge/documents/${id}/rebuild`
  );
};

export const getWorkOrders = (params: WorkOrderQuery = {}) => {
  return http.request<WorkOrderList>("get", "/api/ai/mes/work-orders", {
    params
  });
};

export const getWorkOrder = (id: number) => {
  return http.request<ApiResult<WorkOrderItem>>(
    "get",
    `/api/ai/mes/work-orders/${id}`
  );
};

export const getWorkOrderHistory = (id: number) => {
  return http.request<ApiResult<WorkOrderHistoryItem[]>>(
    "get",
    `/api/ai/mes/work-orders/${id}/history`
  );
};

export const createWorkOrder = (payload: WorkOrderPayload) => {
  return http.request<ApiResult<WorkOrderItem>>(
    "post",
    "/api/ai/mes/work-orders",
    { data: payload }
  );
};

export const updateWorkOrder = (id: number, payload: WorkOrderPayload) => {
  return http.request<ApiResult<WorkOrderItem>>(
    "patch",
    `/api/ai/mes/work-orders/${id}`,
    { data: payload }
  );
};

export const deleteWorkOrder = (id: number) => {
  return http.request<void>("delete", `/api/ai/mes/work-orders/${id}`);
};

export const getWorkOrderAssignees = () => {
  return http.request<ApiResult<WorkOrderAssignee[]>>(
    "get",
    "/api/ai/mes/assignees"
  );
};

export const getEquipments = (params: EquipmentQuery = {}) => {
  return http.request<EquipmentList>("get", "/api/ai/mes/equipments", {
    params
  });
};

export const createEquipment = (payload: EquipmentPayload) => {
  return http.request<ApiResult<EquipmentItem>>(
    "post",
    "/api/ai/mes/equipments",
    { data: payload }
  );
};

export const updateEquipment = (id: number, payload: EquipmentPayload) => {
  return http.request<ApiResult<EquipmentItem>>(
    "patch",
    `/api/ai/mes/equipments/${id}`,
    { data: payload }
  );
};

export const deleteEquipment = (id: number) => {
  return http.request<void>("delete", `/api/ai/mes/equipments/${id}`);
};

export interface MaintenanceLogItem {
  id: number;
  equipment_id: number;
  equipment_no: string;
  start_time: string;
  end_time: string | null;
  reason: string;
  created_by: number;
  created_at: string;
}

export const getMaintenanceLogs = (equipmentId: number) => {
  return http.request<{ success: boolean; data: MaintenanceLogItem[] }>(
    "get",
    `/api/ai/mes/equipments/${equipmentId}/maintenance-logs`
  );
};

export interface DashboardData {
  work_order_total: number;
  work_order_in_progress: number;
  work_order_completed: number;
  equipment_total: number;
  equipment_idle: number;
  equipment_in_use: number;
  equipment_maintenance: number;
  total_reported_quantity: number;
  weekly_reported: { date: string; quantity: number }[];
}

export const getDashboard = () => {
  return http.request<{ success: boolean; data: DashboardData }>(
    "get",
    "/api/ai/mes/dashboard"
  );
};

export const getProductionLogs = (workOrderId: number) => {
  return http.request<ProductionLogList>(
    "get",
    `/api/ai/mes/work-orders/${workOrderId}/logs`
  );
};

export const createProductionLog = (
  workOrderId: number,
  payload: { quantity: number; remark?: string }
) => {
  return http.request<ApiResult<ProductionLogItem>>(
    "post",
    `/api/ai/mes/work-orders/${workOrderId}/logs`,
    { data: payload }
  );
};
