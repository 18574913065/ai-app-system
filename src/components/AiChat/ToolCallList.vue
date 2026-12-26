<script setup lang="ts">
import { computed } from "vue";
import type { ChatPause, ChatToolCall } from "@/api/ai";

defineOptions({ name: "AiToolCallList" });

const props = defineProps<{ tools: ChatToolCall[]; pause?: ChatPause }>();
const emit = defineEmits<{ confirm: []; reject: [] }>();

const toolLabels: Record<string, string> = {
  mes_work_order_query: "查询工单",
  mes_work_order_create: "创建工单",
  mes_work_order_update: "修改工单",
  mes_work_order_close: "关闭工单"
};
const statusLabels: Record<ChatToolCall["status"], string> = {
  pending: "待确认",
  running: "调用中",
  success: "完成",
  error: "失败",
  rejected: "已取消"
};
const statusTypes: Record<
  ChatToolCall["status"],
  "warning" | "success" | "danger" | "info"
> = {
  pending: "warning",
  running: "warning",
  success: "success",
  error: "danger",
  rejected: "info"
};

const pendingTool = computed(() =>
  props.pause
    ? props.tools.find(
        tool =>
          tool.tool_call_id === props.pause?.tool_call_id &&
          tool.status === "pending"
      )
    : undefined
);

function formatArgs(args: Record<string, unknown> | null | undefined): string {
  if (!args || Object.keys(args).length === 0) return "无";
  return JSON.stringify(args, null, 2);
}
</script>

<template>
  <el-collapse v-if="tools.length" class="tool-list">
    <el-collapse-item
      v-for="tool in tools"
      :key="tool.tool_call_id"
      :name="tool.tool_call_id"
    >
      <template #title>
        <span class="tool-title">
          <span>{{ toolLabels[tool.name] ?? tool.name }}</span>
          <el-tag size="small" :type="statusTypes[tool.status]" effect="plain">
            {{ statusLabels[tool.status] }}
          </el-tag>
          <span v-if="tool.duration_ms" class="tool-duration">
            {{ tool.duration_ms }}ms
          </span>
        </span>
      </template>
      <div class="tool-body">
        <p class="tool-section">参数</p>
        <pre class="tool-pre">{{ formatArgs(tool.args) }}</pre>
        <template v-if="tool.summary">
          <p class="tool-section">结果</p>
          <pre class="tool-pre">{{ tool.summary }}</pre>
        </template>
      </div>
    </el-collapse-item>
  </el-collapse>
  <div v-if="pendingTool" class="tool-confirm">
    <p class="tool-confirm-title">
      {{ toolLabels[pendingTool.name] ?? pendingTool.name }} · 需要确认
    </p>
    <p class="tool-confirm-desc">该操作会修改业务数据，确认后才会执行。</p>
    <pre class="tool-pre">{{ formatArgs(pendingTool.args) }}</pre>
    <div class="tool-confirm-actions">
      <el-button type="primary" size="small" @click="emit('confirm')">
        确认执行
      </el-button>
      <el-button size="small" @click="emit('reject')">取消</el-button>
    </div>
  </div>
</template>

<style scoped>
.tool-list {
  margin-top: 4px;
}

.tool-title {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 13px;
}

.tool-duration {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.tool-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.tool-section {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.tool-pre {
  max-height: 200px;
  padding: 8px 10px;
  margin: 0 0 4px;
  overflow: auto;
  font-family: var(--el-font-family-mono, monospace);
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  background: var(--el-fill-color-lighter);
  border-radius: var(--el-border-radius-base);
}

.tool-confirm {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  margin-top: 8px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-color-warning-light-5);
  border-radius: var(--el-border-radius-base);
}

.tool-confirm-title {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.tool-confirm-desc {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.tool-confirm-actions {
  display: flex;
  gap: 8px;
}
</style>
