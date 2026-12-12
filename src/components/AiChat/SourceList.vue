<script setup lang="ts">
import { ref } from "vue";
import type { ChatSource } from "@/api/ai";
import ArrowDown from "~icons/ri/arrow-down-s-line";

defineOptions({ name: "AiSourceList" });
defineProps<{ sources: ChatSource[] }>();

const expanded = ref(false);
</script>

<template>
  <div v-if="sources.length" class="source-list">
    <button type="button" class="source-toggle" @click="expanded = !expanded">
      <span>引用来源 {{ sources.length }}</span>
      <ArrowDown class="source-toggle__icon" :class="{ 'is-open': expanded }" />
    </button>
    <ol v-show="expanded" class="source-items">
      <li v-for="(source, index) in sources" :key="source.chunk_id">
        <span class="source-index">[{{ index + 1 }}]</span>
        <el-popover placement="top-start" :width="360" trigger="click">
          <template #reference>
            <button type="button" class="source-link">
              {{ source.filename }}
              <span v-if="source.page">· 第 {{ source.page }} 页</span>
            </button>
          </template>
          <div class="source-popover">
            <p class="source-popover__title">
              {{ source.filename }}
              <span v-if="source.page">· 第 {{ source.page }} 页</span>
            </p>
            <p class="source-popover__body">{{ source.snippet }}</p>
            <p class="source-popover__meta">
              相似度 {{ Math.round(source.similarity * 100) }}%
            </p>
          </div>
        </el-popover>
      </li>
    </ol>
  </div>
</template>

<style scoped>
.source-list {
  margin-top: 6px;
}

.source-toggle {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: none;
  border: none;
}

.source-toggle:hover {
  color: var(--el-color-primary);
}

.source-toggle:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
  border-radius: 4px;
}

.source-toggle__icon {
  transition: transform 0.2s;
}

.source-toggle__icon.is-open {
  transform: rotate(180deg);
}

.source-items {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 0;
  margin: 6px 0 0;
  list-style: none;
}

.source-items li {
  display: flex;
  gap: 6px;
  align-items: baseline;
  font-size: 12px;
}

.source-index {
  flex-shrink: 0;
  color: var(--el-text-color-secondary);
}

.source-link {
  padding: 0;
  color: var(--el-text-color-regular);
  text-align: left;
  cursor: pointer;
  background: none;
  border: none;
}

.source-link:hover {
  color: var(--el-color-primary);
  text-decoration: underline;
}

.source-link:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
  border-radius: 4px;
}

.source-popover__title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.source-popover__body {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.source-popover__meta {
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
