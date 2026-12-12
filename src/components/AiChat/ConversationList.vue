<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessageBox } from "element-plus";
import type { ConversationItem } from "@/api/ai";
import Add from "~icons/ri/add-line";
import Search from "~icons/ri/search-line";
import ChatLineRound from "~icons/ep/chat-line-round";
import Edit from "~icons/ri/edit-line";
import Delete from "~icons/ri/delete-bin-6-line";

defineOptions({ name: "AiConversationList" });

const props = defineProps<{
  conversations: ConversationItem[];
  currentId: number | null;
  loading?: boolean;
  busy?: boolean;
}>();

const emit = defineEmits<{
  select: [id: number];
  create: [];
  rename: [id: number, title: string];
  remove: [id: number];
}>();

const keyword = ref("");

const filtered = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  if (!query) return props.conversations;
  return props.conversations.filter(item =>
    item.title.toLowerCase().includes(query)
  );
});

async function handleRename(item: ConversationItem) {
  try {
    const { value } = await ElMessageBox.prompt(
      "请输入新的会话名称",
      "重命名会话",
      {
        inputValue: item.title,
        inputValidator: (value: string) => !!value?.trim() || "名称不能为空",
        confirmButtonText: "保存",
        cancelButtonText: "取消"
      }
    );
    emit("rename", item.id, value.trim());
  } catch {
    // 用户取消
  }
}

async function handleDelete(item: ConversationItem) {
  try {
    await ElMessageBox.confirm(
      `确定删除会话「${item.title}」？删除后无法恢复。`,
      "删除会话",
      {
        type: "warning",
        confirmButtonText: "删除",
        cancelButtonText: "取消"
      }
    );
    emit("remove", item.id);
  } catch {
    // 用户取消
  }
}
</script>

<template>
  <aside class="conversation-list">
    <div class="list-header">
      <el-button
        type="primary"
        class="w-full"
        :icon="Add"
        @click="emit('create')"
      >
        新建会话
      </el-button>
      <el-input
        v-model="keyword"
        class="mt-3"
        size="small"
        clearable
        placeholder="搜索会话"
        :prefix-icon="Search"
      />
    </div>
    <el-scrollbar class="list-body">
      <div v-if="loading" class="list-state">加载中…</div>
      <div v-else-if="!filtered.length" class="list-state">
        {{ keyword ? "没有匹配的会话" : "还没有会话，从右侧开始提问吧" }}
      </div>
      <div
        v-for="item in filtered"
        :key="item.id"
        class="conversation-item"
        :class="{ active: item.id === currentId }"
        @click="!busy && emit('select', item.id)"
      >
        <ChatLineRound class="item-icon" />
        <span class="item-title" :title="item.title">{{ item.title }}</span>
        <span v-if="!busy && item.id === currentId" class="item-actions">
          <el-icon @click.stop="handleRename(item)"><Edit /></el-icon>
          <el-icon @click.stop="handleDelete(item)"><Delete /></el-icon>
        </span>
      </div>
    </el-scrollbar>
  </aside>
</template>

<style scoped>
.conversation-list {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  width: 260px;
  background: var(--el-bg-color);
  border-right: 1px solid var(--el-border-color-lighter);
}

.list-header {
  padding: 14px 12px 10px;
}

.list-body {
  flex: 1;
  padding: 0 8px 12px;
}

.list-state {
  padding: 24px 12px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
  text-align: center;
}

.conversation-item {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 9px 10px;
  margin-bottom: 2px;
  font-size: 14px;
  color: var(--el-text-color-regular);
  cursor: pointer;
  border-radius: 6px;
  transition: background-color 0.2s;
}

.conversation-item:hover {
  background: var(--el-fill-color-light);
}

.conversation-item.active {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.item-icon {
  flex-shrink: 0;
  font-size: 16px;
  opacity: 0.75;
}

.item-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-actions {
  display: flex;
  gap: 6px;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.item-actions .el-icon:hover {
  color: var(--el-color-primary);
}
</style>
