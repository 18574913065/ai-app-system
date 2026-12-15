<script setup lang="ts">
import { ref } from "vue";
import type { InputInstance } from "element-plus";
import Send from "~icons/ri/send-plane-2-line";
import Stop from "~icons/ri/stop-circle-line";

defineOptions({ name: "AiChatInput" });

const props = defineProps<{
  running: boolean;
  disabled?: boolean;
}>();

const emit = defineEmits<{
  send: [content: string];
  stop: [];
}>();

const text = ref("");
const inputRef = ref<InputInstance>();

function focus() {
  inputRef.value?.focus();
}

function submit() {
  const value = text.value.trim();
  if (!value || props.running || props.disabled) return;
  emit("send", value);
  text.value = "";
  focus();
}

function handleStop() {
  emit("stop");
  focus();
}

function onKeydown(event: KeyboardEvent) {
  if (
    event.key === "Enter" &&
    !event.shiftKey &&
    !event.isComposing &&
    !props.running
  ) {
    event.preventDefault();
    submit();
  }
}

function fillText(value: string) {
  text.value = value;
}

defineExpose({ fillText, focus });
</script>

<template>
  <div class="chat-input">
    <el-input
      ref="inputRef"
      v-model="text"
      type="textarea"
      :rows="3"
      resize="none"
      maxlength="4000"
      show-word-limit
      :disabled="disabled"
      placeholder="输入问题，Enter 发送，Shift + Enter 换行"
      @keydown="onKeydown"
    />
    <div class="actions">
      <span class="hint">回答由 AI 生成，请核对关键信息</span>
      <div class="buttons">
        <el-button
          v-if="running"
          type="danger"
          plain
          :icon="Stop"
          @click="handleStop"
        >
          停止生成
        </el-button>
        <el-button
          type="primary"
          :icon="Send"
          :disabled="!text.trim() || running || disabled"
          @click="submit"
        >
          发送
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chat-input {
  padding: 12px 16px 14px;
  background: var(--el-bg-color);
  border-top: 1px solid var(--el-border-color-lighter);
}

.actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
}

.hint {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.buttons {
  display: flex;
  gap: 8px;
}
</style>
