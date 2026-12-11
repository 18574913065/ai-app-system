<script setup lang="ts">
import { nextTick, ref, watch } from "vue";
import MarkdownIt from "markdown-it";
import DOMPurify from "dompurify";
import { highlightCode } from "@/utils/highlight";

defineOptions({ name: "MarkdownRenderer" });

const props = withDefaults(
  defineProps<{
    content: string;
    streaming?: boolean;
  }>(),
  { streaming: false }
);

const container = ref<HTMLElement>();
const html = ref("");
const md = new MarkdownIt({ html: false, linkify: true, breaks: true });

const defaultLinkOpen = md.renderer.rules.link_open;
md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  tokens[idx].attrSet("target", "_blank");
  tokens[idx].attrSet("rel", "noopener noreferrer");
  return defaultLinkOpen
    ? defaultLinkOpen(tokens, idx, options, env, self)
    : self.renderToken(tokens, idx, options);
};

let renderSeq = 0;

async function enhanceCodeBlocks() {
  const root = container.value;
  if (!root) return;
  const blocks = Array.from(root.querySelectorAll<HTMLElement>("pre > code"));
  await Promise.all(
    blocks.map(async code => {
      const pre = code.parentElement;
      if (!pre) return;
      const match = /language-([\w-]+)/.exec(code.className);
      const highlighted = await highlightCode(
        code.textContent ?? "",
        match?.[1] ?? "text"
      );
      if (!highlighted) return;
      const wrapper = document.createElement("div");
      wrapper.innerHTML = highlighted;
      const next = wrapper.firstElementChild;
      if (next) pre.replaceWith(next);
    })
  );
}

async function render() {
  const seq = ++renderSeq;
  html.value = DOMPurify.sanitize(md.render(props.content));
  await nextTick();
  // 流式过程中不做代码高亮，避免每次增量都触发 Shiki 渲染。
  if (props.streaming || seq !== renderSeq) return;
  await enhanceCodeBlocks();
}

watch(() => [props.content, props.streaming], render, { immediate: true });
</script>

<template>
  <div ref="container" class="md-body" v-html="html" />
</template>

<style scoped>
.md-body {
  line-height: 1.75;
  overflow-wrap: anywhere;
}

.md-body :deep(p) {
  margin: 0 0 0.75em;
}

.md-body :deep(p:last-child) {
  margin-bottom: 0;
}

.md-body :deep(h1),
.md-body :deep(h2),
.md-body :deep(h3),
.md-body :deep(h4) {
  margin: 1em 0 0.5em;
  font-weight: 600;
  line-height: 1.4;
}

.md-body :deep(h1) {
  font-size: 1.35rem;
}

.md-body :deep(h2) {
  font-size: 1.2rem;
}

.md-body :deep(h3) {
  font-size: 1.05rem;
}

.md-body :deep(ul),
.md-body :deep(ol) {
  padding-left: 1.4em;
  margin: 0 0 0.75em;
}

.md-body :deep(ul) {
  list-style: disc;
}

.md-body :deep(ol) {
  list-style: decimal;
}

.md-body :deep(li) {
  margin: 0.25em 0;
}

.md-body :deep(blockquote) {
  padding: 0.25em 0.9em;
  margin: 0 0 0.75em;
  color: var(--el-text-color-regular);
  border-left: 3px solid var(--el-border-color);
}

.md-body :deep(pre) {
  padding: 12px 14px;
  margin: 0 0 0.9em;
  overflow: auto;
  font-size: 0.85rem;
  line-height: 1.6;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}

.md-body :deep(pre code) {
  padding: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  background: transparent;
}

.md-body :deep(code) {
  padding: 0.15em 0.35em;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.9em;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.md-body :deep(table) {
  width: 100%;
  margin: 0 0 0.9em;
  border-collapse: collapse;
}

.md-body :deep(th),
.md-body :deep(td) {
  padding: 6px 10px;
  text-align: left;
  border: 1px solid var(--el-border-color-lighter);
}

.md-body :deep(th) {
  font-weight: 600;
  background: var(--el-fill-color-light);
}

.md-body :deep(a) {
  color: var(--el-color-primary);
  text-decoration: none;
}

.md-body :deep(a:hover) {
  text-decoration: underline;
}

.md-body :deep(.shiki) {
  overflow: auto;
  background: var(--el-fill-color-light);
}

.md-body :deep(.shiki span) {
  color: var(--shiki-light);
}

:global(html.dark) .md-body :deep(.shiki span) {
  color: var(--shiki-dark);
}
</style>
