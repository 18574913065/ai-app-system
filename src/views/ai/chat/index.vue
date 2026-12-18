<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from "vue";
import { useRoute } from "vue-router";
import { useAiChatStoreHook, type ChatMessage } from "@/store/modules/aiChat";
import ConversationList from "@/components/AiChat/ConversationList.vue";
import MessageItem from "@/components/AiChat/MessageItem.vue";
import ChatInput from "@/components/AiChat/ChatInput.vue";
import workspaceIllustration from "@/assets/ai/workspace-illustration.webp";

defineOptions({ name: "AiChat" });

const store = useAiChatStoreHook();
const route = useRoute();

const scrollRef = ref<HTMLElement>();
const chatInputRef = ref<InstanceType<typeof ChatInput>>();
const stickToBottom = ref(true);

function fillExample(text: string) {
  chatInputRef.value?.fillText(text);
  chatInputRef.value?.focus();
}

const currentTitle = computed(() => {
  if (!store.currentId) return "新会话";
  return (
    store.conversations.find(item => item.id === store.currentId)?.title ??
    "新会话"
  );
});

function scrollToBottom(force = false) {
  if (!force && !stickToBottom.value) return;
  const el = scrollRef.value;
  if (el) el.scrollTop = el.scrollHeight;
}

function onScroll() {
  const el = scrollRef.value;
  if (!el) return;
  stickToBottom.value = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
}

/**
 * 只改写地址栏的 `?id=`，不触发 vue-router 跳转。
 * 布局层以 fullPath 作为视图 key，走 router.replace 会重建整个页面。
 */
function syncUrl(id: number | null) {
  const href = window.location.href;
  const hashIndex = href.indexOf("#");
  if (hashIndex === -1) return;
  const prefix = href.slice(0, hashIndex);
  const hashPath = href.slice(hashIndex + 1);
  const queryIndex = hashPath.indexOf("?");
  const path = queryIndex === -1 ? hashPath : hashPath.slice(0, queryIndex);
  const search = queryIndex === -1 ? "" : hashPath.slice(queryIndex + 1);
  const params = new URLSearchParams(search);
  if (id) params.set("id", String(id));
  else params.delete("id");
  const query = params.toString();
  const nextHash = query ? `${path}?${query}` : path;
  if (nextHash === hashPath) return;
  window.history.replaceState(
    window.history.state,
    "",
    `${prefix}#${nextHash}`
  );
}

async function handleSelect(id: number) {
  // 先聚焦再拉历史消息，避免用户点完会话要等接口回来才有光标
  chatInputRef.value?.focus();
  await store.selectConversation(id);
  await nextTick();
  scrollToBottom(true);
}

function handleRetry() {
  void store.regenerate();
  chatInputRef.value?.focus();
}

function handleCreate() {
  store.startNewChat();
  syncUrl(null);
  chatInputRef.value?.focus();
}

function handleRename(id: number, title: string) {
  void store.renameConversation(id, title);
}

function handleRemove(id: number) {
  void store.removeConversation(id);
}

function handleSend(content: string) {
  stickToBottom.value = true;
  void store.send(content);
}

function handleConfirm(message: ChatMessage, decision: "accept" | "reject") {
  void store.resume(message, decision);
}

const lastContent = computed(
  () => store.messages[store.messages.length - 1]?.content ?? ""
);

watch([() => store.messages.length, lastContent], async () => {
  await nextTick();
  scrollToBottom();
});

watch(
  () => store.currentId,
  async id => {
    syncUrl(id);
    await nextTick();
    scrollToBottom(true);
  }
);

onMounted(async () => {
  await store.loadConversations();
  const queryId = Number(route.query.id);
  if (Number.isInteger(queryId) && queryId > 0) {
    await handleSelect(queryId);
    syncUrl(queryId);
  } else if (store.currentId) {
    syncUrl(store.currentId);
    // 组件重新挂载时 store 里仍保留会话和消息，需补一次滚动到底部。
    await nextTick();
    scrollToBottom(true);
  } else {
    scrollToBottom(true);
  }
});

onBeforeUnmount(() => {
  store.stop();
});
</script>

<template>
  <div class="ai-workbench">
    <ConversationList
      :conversations="store.conversations"
      :current-id="store.currentId"
      :loading="store.loadingConversations"
      :busy="store.running"
      @select="handleSelect"
      @create="handleCreate"
      @rename="handleRename"
      @remove="handleRemove"
    />
    <section class="chat-panel">
      <header class="chat-header">
        <div class="title-line">
          <span class="title">{{ currentTitle }}</span>
          <el-tag
            v-if="store.running"
            size="small"
            type="success"
            effect="plain"
          >
            生成中
          </el-tag>
        </div>
        <span class="subtitle">
          {{
            store.running
              ? "正在流式生成，可随时停止"
              : "Enter 发送，Shift + Enter 换行"
          }}
        </span>
      </header>

      <div ref="scrollRef" class="message-scroll" @scroll="onScroll">
        <div v-if="!store.messages.length" class="empty-state">
          <div class="empty-illustration">
            <img :src="workspaceIllustration" alt="" />
          </div>
          <p class="empty-title">AI 工作台</p>
          <p class="empty-desc">
            向助手提问，回答会实时流式输出；刷新页面或切换会话后历史消息不会丢失。
          </p>
          <div class="empty-examples">
            <span
              class="example"
              @click="fillExample('解释一下 MES 生产工单的状态流转')"
            >
              解释一下 MES 生产工单的状态流转
            </span>
            <span
              class="example"
              @click="fillExample('帮我把这段需求拆成实施步骤')"
            >
              帮我把这段需求拆成实施步骤
            </span>
          </div>
        </div>
        <template v-else>
          <MessageItem
            v-for="message in store.messages"
            :key="message.id"
            :message="message"
            @retry="handleRetry"
            @confirm="decision => handleConfirm(message, decision)"
          />
        </template>
      </div>

      <el-alert
        v-if="store.error"
        class="mx-4 mb-2"
        type="error"
        :title="store.error"
        show-icon
        closable
        @close="store.error = ''"
      />

      <ChatInput
        ref="chatInputRef"
        :running="store.running"
        @send="handleSend"
        @stop="store.stop()"
      />
    </section>
  </div>
</template>

<style scoped>
.ai-workbench {
  display: flex;
  height: calc(100vh - 170px);
  min-height: 480px;
  overflow: hidden;
  background: var(--el-bg-color-page);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.chat-panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  background: var(--el-bg-color);
}

.chat-header {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.title-line {
  display: flex;
  gap: 8px;
  align-items: center;
}

.title {
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.subtitle {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.message-scroll {
  flex: 1;
  padding: 12px 20px;
  overflow-y: auto;
}

.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 24px;
  text-align: center;
}

.empty-illustration {
  width: min(280px, 72vw);
  overflow: hidden;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.empty-illustration img {
  display: block;
  width: 100%;
  height: auto;
}

.empty-title {
  margin: 14px 0 6px;
  font-size: 17px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.empty-desc {
  max-width: 420px;
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

.empty-examples {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  margin-top: 18px;
}

.example {
  padding: 6px 12px;
  font-size: 12px;
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-fill-color-light);
  border-radius: 999px;
  transition:
    color 0.2s,
    background-color 0.2s;
}

.example:hover {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}
</style>
