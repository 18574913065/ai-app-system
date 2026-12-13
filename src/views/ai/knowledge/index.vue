<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { UploadFile } from "element-plus";
import dayjs from "dayjs";
import {
  deleteKnowledgeDocument,
  getKnowledgeDocuments,
  previewKnowledgeDocument,
  rebuildKnowledgeDocument,
  uploadKnowledgeDocument,
  type KnowledgeDocumentItem
} from "@/api/ai";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";

import Upload from "~icons/ri/upload-cloud-2-line";
import Restart from "~icons/ri/restart-line";
import ArrowDown from "~icons/ri/arrow-down-s-line";
import Document from "~icons/ri/file-text-line";
import Search from "~icons/ri/search-line";

defineOptions({ name: "AiKnowledge" });

type KnowledgeStatusFilter = "" | "processing" | "ready" | "failed";

type BatchFileStatus = "ready" | "uploading" | "done" | "error" | "invalid";

interface BatchFileItem {
  key: string;
  file: File;
  status: BatchFileStatus;
  message: string;
}

const MAX_BATCH_FILES = 20;
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const ALLOWED_SUFFIXES = [".pdf", ".docx", ".md", ".txt"];

const documents = ref<KnowledgeDocumentItem[]>([]);
const loading = ref(false);
const uploaderRef = ref();
const uploadDialogVisible = ref(false);
const batchFiles = ref<BatchFileItem[]>([]);
const batchUploading = ref(false);

const batchStatusLabels: Record<BatchFileStatus, string> = {
  ready: "待上传",
  uploading: "上传中",
  done: "已提交",
  error: "失败",
  invalid: "不可上传"
};
const batchStatusTypes: Record<
  BatchFileStatus,
  "info" | "warning" | "success" | "danger"
> = {
  ready: "info",
  uploading: "warning",
  done: "success",
  error: "danger",
  invalid: "info"
};
const errorLabels: Record<string, string> = {
  scanned_pdf_unsupported: "PDF 无文字层（扫描件），暂不支持解析",
  embedding_not_configured: "服务端未配置向量化服务"
};

const filterForm = ref<{ keyword: string; status: KnowledgeStatusFilter }>({
  keyword: "",
  status: ""
});
const appliedKeyword = ref("");
const appliedStatus = ref<KnowledgeStatusFilter>("");
const page = ref(1);
const pageSize = ref(10);
const total = ref(0);
const readyCount = ref(0);
const processingCount = ref(0);

const pendingStatuses = new Set(["pending", "parsing", "embedding"]);
const statusLabels: Record<string, string> = {
  pending: "排队中",
  parsing: "解析中",
  embedding: "向量化",
  ready: "可检索",
  failed: "失败"
};
const filterStatusOptions = [
  { value: "processing", label: "处理中" },
  { value: "ready", label: "可检索" },
  { value: "failed", label: "失败" }
];

const hasFilters = computed(() =>
  Boolean(appliedKeyword.value || appliedStatus.value)
);
const hasUploadableFiles = computed(() =>
  batchFiles.value.some(
    item => item.status === "ready" || item.status === "error"
  )
);
const canReset = computed(() =>
  Boolean(
    filterForm.value.keyword ||
      filterForm.value.status ||
      appliedKeyword.value ||
      appliedStatus.value
  )
);

let timer: ReturnType<typeof setInterval> | undefined;
let dragDepth = 0;
const dragging = ref(false);

watch(page, () => void loadDocuments());
watch(pageSize, () => {
  if (page.value !== 1) page.value = 1;
  else void loadDocuments();
});

function readableError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "操作失败，请稍后重试";
}

function applyFilters() {
  appliedKeyword.value = filterForm.value.keyword.trim();
  appliedStatus.value = filterForm.value.status;
  if (page.value !== 1) page.value = 1;
  else void loadDocuments();
}

function resetFilters() {
  filterForm.value.keyword = "";
  filterForm.value.status = "";
  appliedKeyword.value = "";
  appliedStatus.value = "";
  if (page.value !== 1) page.value = 1;
  else void loadDocuments();
}

function fileType(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot === -1 ? "file" : filename.slice(dot + 1).toLowerCase();
}

function stopPolling() {
  if (timer) {
    clearInterval(timer);
    timer = undefined;
  }
}

function ensurePolling() {
  if (timer) return;
  timer = setInterval(async () => {
    await loadDocuments(true);
    if (processingCount.value === 0) stopPolling();
  }, 3000);
}

async function loadDocuments(silent = false) {
  if (!silent) loading.value = true;
  try {
    const result = await getKnowledgeDocuments({
      keyword: appliedKeyword.value || undefined,
      status: appliedStatus.value || undefined,
      page: page.value,
      page_size: pageSize.value
    });
    documents.value = result.data;
    total.value = result.total;
    readyCount.value = result.ready;
    processingCount.value = result.processing;
    if (documents.value.length === 0 && total.value > 0 && page.value > 1) {
      page.value = Math.max(1, Math.ceil(total.value / pageSize.value));
    }
  } catch (error) {
    if (!silent) ElMessage.error(readableError(error));
  } finally {
    if (!silent) loading.value = false;
  }
}

function validateFile(file: File): string {
  if (!ALLOWED_SUFFIXES.includes(`.${fileType(file.name)}`)) {
    return "仅支持 PDF、DOCX、MD、TXT";
  }
  if (file.size > MAX_UPLOAD_BYTES) return "单个文件不能超过 20MB";
  return "";
}

function errorLabel(code: string | null): string {
  if (!code) return "";
  return errorLabels[code] ?? code;
}

function openUploadDialog(files: File[] = []) {
  if (batchUploading.value) {
    if (files.length) ElMessage.warning("正在上传，请完成后再添加文件");
    return;
  }
  batchFiles.value = [];
  uploadDialogVisible.value = true;
  addFiles(files);
}

function addFiles(files: File[]) {
  if (!files.length) return;
  let rejected = 0;
  for (const file of files) {
    if (batchFiles.value.length >= MAX_BATCH_FILES) {
      ElMessage.warning(`一次最多上传 ${MAX_BATCH_FILES} 个文件`);
      break;
    }
    const key = `${file.name}|${file.size}|${file.lastModified}`;
    if (batchFiles.value.some(item => item.key === key)) continue;
    const invalid = validateFile(file);
    if (invalid) rejected += 1;
    batchFiles.value.push({
      key,
      file,
      status: invalid ? "invalid" : "ready",
      message: invalid
    });
  }
  if (rejected) {
    ElMessage.warning(`${rejected} 个文件不符合上传要求，请检查列表`);
  }
}

function onFileChange(uploadFile: UploadFile) {
  if (uploadFile.raw) addFiles([uploadFile.raw]);
  void nextTick(() => uploaderRef.value?.clearFiles());
}

function removeBatchFile(item: BatchFileItem) {
  if (batchUploading.value) return;
  batchFiles.value = batchFiles.value.filter(file => file.key !== item.key);
}

async function uploadOne(item: BatchFileItem): Promise<boolean> {
  item.status = "uploading";
  item.message = "";
  try {
    await uploadKnowledgeDocument(item.file);
    item.status = "done";
    return true;
  } catch (error) {
    item.status = "error";
    item.message = readableError(error);
    return false;
  }
}

async function refreshAfterUpload() {
  if (page.value !== 1) page.value = 1;
  else await loadDocuments(true);
  ensurePolling();
}

async function startBatchUpload() {
  const targets = batchFiles.value.filter(
    item => item.status === "ready" || item.status === "error"
  );
  if (!targets.length) return;
  batchUploading.value = true;
  let succeeded = 0;
  try {
    for (const item of targets) {
      if (await uploadOne(item)) succeeded += 1;
    }
  } finally {
    batchUploading.value = false;
  }
  if (!succeeded) {
    ElMessage.error("上传失败，请检查文件后重试");
    return;
  }
  const failed = targets.length - succeeded;
  ElMessage.success(
    failed
      ? `已提交 ${succeeded} 个文件，${failed} 个失败可重试`
      : `已提交 ${succeeded} 个文件，正在后台解析`
  );
  if (!failed) uploadDialogVisible.value = false;
  await refreshAfterUpload();
}

async function retryBatchFile(item: BatchFileItem) {
  if (batchUploading.value) return;
  batchUploading.value = true;
  let uploaded = false;
  try {
    uploaded = await uploadOne(item);
  } finally {
    batchUploading.value = false;
  }
  if (!uploaded) return;
  ElMessage.success("已提交，正在后台解析");
  if (!hasUploadableFiles.value) uploadDialogVisible.value = false;
  await refreshAfterUpload();
}

function handleBeforeClose(done: () => void) {
  if (batchUploading.value) {
    ElMessage.warning("正在上传，请等待完成后再关闭");
    return;
  }
  done();
}

function hasFiles(event: DragEvent): boolean {
  return Array.from(event.dataTransfer?.types ?? []).includes("Files");
}

function onDragEnter(event: DragEvent) {
  if (!hasFiles(event)) return;
  event.preventDefault();
  dragDepth += 1;
  dragging.value = true;
}

function onDragOver(event: DragEvent) {
  if (!hasFiles(event)) return;
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
}

function onDragLeave() {
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0) dragging.value = false;
}

function onDrop(event: DragEvent) {
  event.preventDefault();
  dragDepth = 0;
  dragging.value = false;
  const files = Array.from(event.dataTransfer?.files ?? []);
  if (!files.length) return;
  openUploadDialog(files);
}

async function removeDocument(document: KnowledgeDocumentItem) {
  try {
    await ElMessageBox.confirm(
      `删除「${document.filename}」及其全部切片？`,
      "删除文档",
      {
        type: "warning",
        confirmButtonText: "删除",
        cancelButtonText: "取消"
      }
    );
  } catch {
    return;
  }
  try {
    await deleteKnowledgeDocument(document.id);
    ElMessage.success("已删除");
    await loadDocuments(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

const previewingId = ref<number>();

async function previewDocument(document: KnowledgeDocumentItem) {
  if (previewingId.value) return;
  previewingId.value = document.id;
  try {
    const blob = await previewKnowledgeDocument(document.id);
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank");
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    previewingId.value = undefined;
  }
}

async function rebuildDocument(document: KnowledgeDocumentItem) {
  try {
    await rebuildKnowledgeDocument(document.id);
    ElMessage.success("已提交重新解析");
    await loadDocuments(true);
    ensurePolling();
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

function onMoreCommand(command: string, document: KnowledgeDocumentItem) {
  if (command === "rebuild") void rebuildDocument(document);
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function formatTime(value: string): string {
  return dayjs(value).format("YYYY-MM-DD HH:mm");
}

onMounted(async () => {
  await loadDocuments();
  if (processingCount.value > 0) ensurePolling();
});

onBeforeUnmount(stopPolling);
</script>

<template>
  <div
    class="knowledge-page"
    @dragenter="onDragEnter"
    @dragover="onDragOver"
    @dragleave="onDragLeave"
    @drop="onDrop"
  >
    <header class="page-header">
      <div class="page-heading">
        <h2 class="page-title">知识库管理</h2>
        <p class="page-desc">
          管理 AI 问答使用的内部资料。上传后自动解析、切片并建立索引。
        </p>
      </div>
      <div class="page-actions">
        <span class="page-summary">
          共 {{ total }} 份文档，{{ readyCount }} 份可检索
        </span>
        <el-button
          v-perms="'ai:knowledge:manage'"
          type="primary"
          :icon="useRenderIcon(Upload)"
          @click="openUploadDialog()"
        >
          上传文档
        </el-button>
      </div>
    </header>

    <el-card shadow="never" class="register">
      <div class="table-toolbar">
        <el-form
          :inline="true"
          class="filter-form"
          @submit.prevent="applyFilters"
        >
          <el-form-item label="文件名">
            <el-input
              v-model="filterForm.keyword"
              class="filter-form__input"
              clearable
              placeholder="搜索文件名"
              :prefix-icon="useRenderIcon(Search)"
              @keyup.enter="applyFilters"
            />
          </el-form-item>
          <el-form-item label="状态">
            <el-select
              v-model="filterForm.status"
              class="filter-form__select"
              clearable
              placeholder="全部状态"
            >
              <el-option
                v-for="item in filterStatusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button
              :icon="useRenderIcon(Restart)"
              :disabled="!canReset"
              @click="resetFilters"
            >
              重置
            </el-button>
            <el-button
              type="primary"
              :icon="useRenderIcon(Search)"
              @click="applyFilters"
            >
              搜索
            </el-button>
          </el-form-item>
        </el-form>
      </div>
      <el-table
        v-loading="loading"
        :data="documents"
        row-key="id"
        size="default"
        :empty-text="hasFilters ? '没有匹配的文档' : '还没有文档'"
      >
        <el-table-column label="文件">
          <template #default="{ row }">
            <div class="file-cell">
              <Document class="file-icon" />
              <el-link
                type="primary"
                :underline="false"
                class="file-name"
                :title="row.filename"
                :disabled="previewingId === row.id"
                @click="previewDocument(row)"
              >
                {{ row.filename }}
              </el-link>
            </div>
            <span v-if="row.error" class="file-error">
              {{ errorLabel(row.error) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="状态">
          <template #default="{ row }">
            <span class="status" :class="`is-${row.status}`">
              <i class="status__dot" />
              {{ statusLabels[row.status] ?? row.status }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="大小">
          <template #default="{ row }">{{ formatSize(row.size) }}</template>
        </el-table-column>
        <el-table-column label="更新时间">
          <template #default="{ row }">
            {{ formatTime(row.updated_at) }}
          </template>
        </el-table-column>
        <el-table-column label="操作">
          <template #default="{ row }">
            <el-space size="small">
              <el-button
                v-if="row.status === 'failed'"
                v-perms="'ai:knowledge:manage'"
                link
                type="primary"
                @click="rebuildDocument(row)"
              >
                重试
              </el-button>
              <el-button
                v-perms="'ai:knowledge:manage'"
                link
                type="danger"
                @click="removeDocument(row)"
              >
                删除
              </el-button>
              <el-dropdown
                v-if="
                  row.status !== 'failed' && !pendingStatuses.has(row.status)
                "
                v-perms="'ai:knowledge:manage'"
                trigger="click"
                @command="command => onMoreCommand(command, row)"
              >
                <el-button link type="primary">
                  更多
                  <ArrowDown class="more-arrow" />
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="rebuild">
                      重建索引
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </el-space>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty :description="hasFilters ? '没有匹配的文档' : '还没有文档'">
            <el-button
              v-if="!hasFilters"
              v-perms="'ai:knowledge:manage'"
              type="primary"
              plain
              @click="openUploadDialog()"
            >
              上传第一份文档
            </el-button>
          </el-empty>
        </template>
      </el-table>
      <footer class="register-footer">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          background
          :page-sizes="[10, 20, 50]"
          :total="total"
          layout="sizes, prev, pager, next"
        />
      </footer>
    </el-card>

    <el-dialog
      v-model="uploadDialogVisible"
      title="上传文档"
      width="560px"
      :close-on-click-modal="!batchUploading"
      :before-close="handleBeforeClose"
    >
      <el-upload
        ref="uploaderRef"
        drag
        multiple
        :auto-upload="false"
        :show-file-list="false"
        :on-change="onFileChange"
        :disabled="batchUploading"
        accept=".pdf,.docx,.md,.txt"
      >
        <el-icon class="el-icon--upload"><Upload /></el-icon>
        <div class="el-upload__text">将文件拖到此处，或<em>点击选择</em></div>
        <template #tip>
          <div class="el-upload__tip">
            支持 PDF、DOCX、MD、TXT；单个文件不超过 20MB；一次最多 20
            个文件。上传后自动解析、切片并建立索引。
          </div>
        </template>
      </el-upload>

      <el-table
        v-if="batchFiles.length"
        :data="batchFiles"
        size="small"
        max-height="260"
        class="batch-table"
      >
        <el-table-column label="文件">
          <template #default="{ row }">
            <span class="batch-name" :title="row.file.name">
              {{ row.file.name }}
            </span>
            <span v-if="row.message" class="file-error">{{ row.message }}</span>
          </template>
        </el-table-column>
        <el-table-column label="大小">
          <template #default="{ row }">{{
            formatSize(row.file.size)
          }}</template>
        </el-table-column>
        <el-table-column label="状态">
          <template #default="{ row }">
            <el-tag size="small" :type="batchStatusTypes[row.status]">
              {{ batchStatusLabels[row.status] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" align="right">
          <template #default="{ row }">
            <el-space size="small">
              <el-button
                v-if="row.status === 'error'"
                link
                type="primary"
                :disabled="batchUploading"
                @click="retryBatchFile(row)"
              >
                重试
              </el-button>
              <el-button
                v-if="row.status !== 'uploading'"
                link
                type="danger"
                :disabled="batchUploading"
                @click="removeBatchFile(row)"
              >
                移除
              </el-button>
            </el-space>
          </template>
        </el-table-column>
      </el-table>

      <template #footer>
        <el-button
          type="primary"
          :loading="batchUploading"
          :disabled="!hasUploadableFiles"
          @click="startBatchUpload"
        >
          开始上传
        </el-button>
      </template>
    </el-dialog>

    <div v-if="dragging" class="drop-overlay">
      <Upload class="drop-overlay__icon" />
      <p class="drop-overlay__text">松开鼠标，选择要上传的文件</p>
    </div>
  </div>
</template>

<style scoped>
.knowledge-page {
  position: relative;
  padding: 24px;
}

.page-header {
  display: flex;
  gap: 24px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 20px;
}

.page-title {
  margin: 0 0 4px;
  font-size: 20px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.page-desc {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.page-actions {
  display: flex;
  flex-shrink: 0;
  gap: 16px;
  align-items: center;
}

.page-summary {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.table-toolbar {
  padding: 14px 20px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.filter-form :deep(.el-form-item) {
  margin-right: 12px;
  margin-bottom: 0;
}

.filter-form :deep(.el-form-item:last-child) {
  margin-right: 0;
}

.filter-form__input {
  width: 260px;
}

.filter-form__select {
  width: 160px;
}

.more-arrow {
  margin-left: 2px;
  font-size: 12px;
}

.batch-table {
  margin-top: 12px;
}

.batch-name {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.register :deep(.el-card__body) {
  padding: 0;
}

.file-cell {
  display: flex;
  gap: 8px;
  align-items: center;
}

.file-icon {
  flex-shrink: 0;
  font-size: 16px;
  color: var(--el-color-primary);
}

.file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-type {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.file-error {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-color-danger);
}

.status {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.status__dot {
  width: 6px;
  height: 6px;
  background: var(--el-text-color-placeholder);
  border-radius: 50%;
}

.status.is-pending .status__dot,
.status.is-parsing .status__dot,
.status.is-embedding .status__dot {
  background: var(--el-color-warning);
}

.status.is-ready .status__dot {
  background: var(--el-color-success);
}

.status.is-failed {
  color: var(--el-color-danger);
}

.status.is-failed .status__dot {
  background: var(--el-color-danger);
}

.register-footer {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.drop-overlay {
  position: absolute;
  inset: 0;
  z-index: 20;
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
  justify-content: center;
  color: var(--el-color-primary);
  pointer-events: none;
  background: var(--el-color-primary-light-9);
  border: 2px dashed var(--el-color-primary);
  border-radius: 8px;
  animation: drop-fade-in 0.15s ease-out;
}

.drop-overlay__icon {
  font-size: 36px;
}

.drop-overlay__text {
  margin: 0;
  font-size: 14px;
}

@keyframes drop-fade-in {
  from {
    opacity: 0;
  }

  to {
    opacity: 1;
  }
}

@media screen and (width <= 768px) {
  .knowledge-page {
    padding: 16px;
  }

  .page-header {
    flex-direction: column;
    gap: 12px;
  }

  .page-actions {
    justify-content: space-between;
    width: 100%;
  }

  .filter-form :deep(.el-form-item) {
    display: block;
    margin-right: 0;
  }

  .filter-form__input,
  .filter-form__select {
    width: 100%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .drop-overlay {
    animation: none;
  }
}
</style>
