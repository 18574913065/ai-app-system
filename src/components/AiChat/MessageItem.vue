<script setup lang="ts">
import { computed, ref } from "vue";
import MarkdownRenderer from "./MarkdownRenderer.vue";
import SourceList from "./SourceList.vue";
import ToolCallList from "./ToolCallList.vue";
import type { ChatMessage } from "@/store/modules/aiChat";
import Robot from "~icons/ri/robot-2-line";
import UserIcon from "~icons/ri/user-3-line";
import Refresh from "~icons/ri/refresh-line";

defineOptions({ name: "AiMessageItem" });

const props = defineProps<{ message: ChatMessage }>();
const emit = defineEmits<{
  retry: [];
  confirm: [decision: "accept" | "reject"];
}>();

const sourceListRef = ref<InstanceType<typeof SourceList>>();
const citationNumbers = computed(() =>
  (props.message.sources ?? []).map(
    (source, index) => source.ref_index ?? index + 1
  )
);

function handleCitationClick(number: number) {
  sourceListRef.value?.focusRef(number);
}
</script>

<template>
  <div
    class="message-row"
    :class="message.role === 'user' ? 'is-user' : 'is-assistant'"
  >
    <div class="avatar" :class="message.role">
      <UserIcon v-if="message.role === 'user'" />
      <Robot v-else />
    </div>
    <div class="body">
      <div class="bubble" :class="message.role">
        <template v-if="message.role === 'user'">
          <p class="user-text">{{ message.content }}</p>
        </template>
        <template v-else>
          <MarkdownRenderer
            :content="message.content"
            :streaming="message.status === 'streaming'"
            :citations="citationNumbers"
            @citation-click="handleCitationClick"
          />
          <span v-if="message.status === 'streaming'" class="typing-cursor" />
        </template>
      </div>
      <ToolCallList
        v-if="message.role === 'assistant' && message.tools?.length"
        :tools="message.tools"
        :pause="message.pause"
        @confirm="emit('confirm', 'accept')"
        @reject="emit('confirm', 'reject')"
      />
      <SourceList
        v-if="message.role === 'assistant' && message.sources?.length"
        ref="sourceListRef"
        :sources="message.sources"
      />
      <div class="meta">
        <el-tag
          v-if="message.status === 'paused'"
          size="small"
          type="warning"
          effect="plain"
        >
          等待确认
        </el-tag>
        <el-tag
          v-else-if="message.status === 'cancelled'"
          size="small"
          type="info"
          effect="plain"
        >
          已停止
        </el-tag>
        <el-tag
          v-else-if="message.status === 'error'"
          size="small"
          type="danger"
          effect="plain"
        >
          生成失败
        </el-tag>
        <el-button
          v-if="message.role === 'assistant' && message.status === 'error'"
          link
          type="primary"
          size="small"
          :icon="Refresh"
          @click="emit('retry')"
        >
          重试
        </el-button>
        <span v-if="message.usage" class="usage">
          tokens {{ message.usage.tokens_in }} / {{ message.usage.tokens_out }}
        </span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.message-row {
  display: flex;
  gap: 10px;
  padding: 8px 0;
}

.message-row.is-user {
  flex-direction: row-reverse;
}

.avatar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-size: 18px;
  border-radius: 50%;
}

.avatar.user {
  color: #fff;
  background: var(--el-color-primary);
}

.avatar.assistant {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-width: min(78%, 860px);
}

.is-user .body {
  align-items: flex-end;
}

.bubble {
  padding: 10px 14px;
  border-radius: 10px;
}

.bubble.user {
  color: #fff;
  background: var(--el-color-primary);
}

.bubble.assistant {
  width: 100%;
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-lighter);
}

.user-text {
  margin: 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.meta {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 18px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.usage {
  user-select: none;
}

.typing-cursor {
  display: inline-block;
  width: 6px;
  height: 1em;
  margin-left: 2px;
  vertical-align: text-bottom;
  background: var(--el-color-primary);
  animation: blink 1s steps(2, start) infinite;
}

@keyframes blink {
  50% {
    opacity: 0;
  }
}
</style>
