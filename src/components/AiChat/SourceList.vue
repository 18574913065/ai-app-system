<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import type { ChatSource } from "@/api/ai";
import ArrowDown from "~icons/ri/arrow-down-s-line";

defineOptions({ name: "AiSourceList" });

const props = defineProps<{ sources: ChatSource[] }>();

const expanded = ref(false);
const activeNumber = ref<number | null>(null);
const expandedNumbers = ref<number[]>([]);
const itemRefs = new Map<number, HTMLElement>();

interface SourceItem {
  number: number;
  source: ChatSource;
}

interface SourceGroup {
  filename: string;
  items: SourceItem[];
}

const groups = computed<SourceGroup[]>(() => {
  const result: SourceGroup[] = [];
  const indexByFile = new Map<string, SourceGroup>();
  props.sources.forEach((source, index) => {
    const number = source.ref_index ?? index + 1;
    let group = indexByFile.get(source.filename);
    if (!group) {
      group = { filename: source.filename, items: [] };
      indexByFile.set(source.filename, group);
      result.push(group);
    }
    group.items.push({ number, source });
  });
  return result;
});

function similarityPercent(source: ChatSource): number {
  return Math.round(source.similarity * 100);
}

function canExpand(snippet: string): boolean {
  return snippet.length > 60;
}

function isExpanded(number: number): boolean {
  return expandedNumbers.value.includes(number);
}

function toggleExpand(number: number) {
  expandedNumbers.value = isExpanded(number)
    ? expandedNumbers.value.filter(item => item !== number)
    : [...expandedNumbers.value, number];
}

function setItemRef(number: number, element: unknown) {
  if (element instanceof HTMLElement) {
    itemRefs.set(number, element);
  } else {
    itemRefs.delete(number);
  }
}

function focusRef(number: number) {
  const exists = props.sources.some(
    (source, index) => (source.ref_index ?? index + 1) === number
  );
  if (!exists) return;
  expanded.value = true;
  activeNumber.value = number;
  void nextTick(() => {
    const reduced = window.matchMedia(
      "(prefers-reduced-motion: reduce)"
    ).matches;
    itemRefs.get(number)?.scrollIntoView({
      block: "nearest",
      behavior: reduced ? "auto" : "smooth"
    });
  });
}

defineExpose({ focusRef });
</script>

<template>
  <section v-if="sources.length" class="source-panel">
    <button
      type="button"
      class="source-toggle"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
    >
      <span>已引用 {{ sources.length }} 条来源</span>
      <ArrowDown class="source-toggle__icon" :class="{ 'is-open': expanded }" />
    </button>
    <div v-show="expanded" class="source-groups">
      <section
        v-for="group in groups"
        :key="group.filename"
        class="source-group"
      >
        <header class="source-file">{{ group.filename }}</header>
        <ol class="source-items">
          <li
            v-for="item in group.items"
            :key="item.source.chunk_id"
            :ref="element => setItemRef(item.number, element)"
            class="source-item"
            :class="{ 'is-active': activeNumber === item.number }"
          >
            <span class="source-ref">[{{ item.number }}]</span>
            <div class="source-main">
              <div class="source-meta">
                <el-tag
                  v-if="item.source.page"
                  size="small"
                  type="info"
                  effect="plain"
                >
                  第 {{ item.source.page }} 页
                </el-tag>
                <span class="source-similarity">
                  相关度 {{ similarityPercent(item.source) }}%
                </span>
              </div>
              <p
                class="source-snippet"
                :class="{ 'is-expanded': isExpanded(item.number) }"
              >
                {{ item.source.snippet }}
              </p>
              <el-button
                v-if="canExpand(item.source.snippet)"
                class="source-expand"
                link
                type="primary"
                size="small"
                @click="toggleExpand(item.number)"
              >
                {{ isExpanded(item.number) ? "收起" : "展开全文" }}
              </el-button>
            </div>
          </li>
        </ol>
      </section>
    </div>
  </section>
</template>

<style scoped>
.source-panel {
  margin-top: 8px;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.source-toggle {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 8px 12px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: none;
  border: none;
  transition: color 0.2s;
}

.source-toggle:hover {
  color: var(--el-color-primary);
}

.source-toggle:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}

.source-toggle__icon {
  flex-shrink: 0;
  transition: transform 0.2s;
}

.source-toggle__icon.is-open {
  transform: rotate(180deg);
}

.source-groups {
  padding: 4px 12px 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.source-group + .source-group {
  margin-top: 12px;
}

.source-file {
  margin: 8px 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.source-items {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.source-item {
  display: flex;
  gap: 8px;
  padding: 8px 10px;
  background: var(--el-fill-color-lighter);
  border: 1px solid transparent;
  border-radius: 6px;
  transition:
    background-color 0.2s,
    border-color 0.2s;
}

.source-item.is-active {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}

.source-ref {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
  color: var(--el-color-primary);
}

.source-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.source-meta {
  display: flex;
  gap: 8px;
  align-items: center;
}

.source-similarity {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.source-snippet {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
  white-space: normal;
  -webkit-box-orient: vertical;
}

.source-snippet.is-expanded {
  display: block;
  overflow: visible;
  -webkit-line-clamp: unset;
}

.source-expand {
  align-self: flex-start;
  height: auto;
  padding: 0;
  font-size: 12px;
}

@media (prefers-reduced-motion: reduce) {
  .source-toggle,
  .source-toggle__icon,
  .source-item {
    transition: none;
  }
}
</style>
