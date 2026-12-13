<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";
import dayjs from "dayjs";
import {
  createProductionLog,
  getProductionLogs,
  getWorkOrders,
  type ProductionLogItem,
  type WorkOrderItem,
  type WorkOrderStatus
} from "@/api/ai";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";

import Search from "~icons/ri/search-line";
import Restart from "~icons/ri/restart-line";

defineOptions({ name: "MesReports" });

// ── 待报工列表 ────────────────────────────────────────────────────────────────

const userStore = useUserStoreHook();
const isAdmin = computed(() =>
  (userStore.roles as string[])?.includes("admin")
);

const orders = ref<WorkOrderItem[]>([]);
const loading = ref(false);
const total = ref(0);
const page = ref(1);
const pageSize = ref(10);

const filterForm = reactive({ keyword: "", production_line: "" });
const appliedKeyword = ref("");
const appliedLine = ref("");

watch(page, () => void loadOrders());
watch(pageSize, () => {
  if (page.value !== 1) page.value = 1;
  else void loadOrders();
});

function readableError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "操作失败，请稍后重试";
}

async function loadOrders(silent = false) {
  if (!silent) loading.value = true;
  try {
    const result = await getWorkOrders({
      keyword: appliedKeyword.value || undefined,
      status: "in_progress" as WorkOrderStatus,
      production_line: appliedLine.value || undefined,
      page: page.value,
      page_size: pageSize.value
    });
    orders.value = result.data;
    total.value = result.total;
    if (orders.value.length === 0 && total.value > 0 && page.value > 1) {
      page.value = Math.max(1, Math.ceil(total.value / pageSize.value));
    }
  } catch (error) {
    if (!silent) ElMessage.error(readableError(error));
  } finally {
    if (!silent) loading.value = false;
  }
}

function applyFilters() {
  appliedKeyword.value = filterForm.keyword.trim();
  appliedLine.value = filterForm.production_line.trim();
  if (page.value !== 1) page.value = 1;
  else void loadOrders();
}

function resetFilters() {
  filterForm.keyword = "";
  filterForm.production_line = "";
  appliedKeyword.value = "";
  appliedLine.value = "";
  if (page.value !== 1) page.value = 1;
  else void loadOrders();
}

const canReset = computed(
  () =>
    Boolean(appliedKeyword.value || appliedLine.value) ||
    Boolean(filterForm.keyword || filterForm.production_line)
);

function formatProgress(row: WorkOrderItem): string {
  return `${row.completed_quantity ?? 0}/${Number(row.quantity)} ${row.unit}`;
}

function canReport(row: WorkOrderItem): boolean {
  return isAdmin.value || userStore.username === row.assignee_name;
}

// ── 报工弹窗 ──────────────────────────────────────────────────────────────────

const reportVisible = ref(false);
const reportRef = ref<FormInstance>();
const reportSubmitting = ref(false);
const reportOrder = ref<WorkOrderItem | null>(null);
const reportForm = reactive({ quantity: 1, remark: "" });
const reportRules: FormRules = {
  quantity: [{ required: true, message: "请输入报工数量", trigger: "blur" }]
};

function openReport(row: WorkOrderItem) {
  reportOrder.value = row;
  reportForm.quantity = 1;
  reportForm.remark = "";
  reportVisible.value = true;
}

async function submitReport() {
  if (!reportRef.value || !reportOrder.value) return;
  try {
    await reportRef.value.validate();
  } catch {
    return;
  }
  reportSubmitting.value = true;
  try {
    await createProductionLog(reportOrder.value.id, {
      quantity: reportForm.quantity,
      remark: reportForm.remark.trim()
    });
    ElMessage.success("报工成功");
    reportVisible.value = false;
    await loadOrders(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    reportSubmitting.value = false;
  }
}

// ── 报工历史 ──────────────────────────────────────────────────────────────────

const historyTab = ref<"pending" | "history">("pending");
const logs = ref<ProductionLogItem[]>([]);
const logsLoading = ref(false);
const logsTotalQty = ref(0);

watch(historyTab, tab => {
  if (tab === "history" && !logs.value.length) void loadHistory();
});

async function loadHistory() {
  logsLoading.value = true;
  logs.value = [];
  logsTotalQty.value = 0;
  try {
    const result = await getWorkOrders({
      status: "in_progress" as WorkOrderStatus,
      page: 1,
      page_size: 100
    });
    const allLogs: ProductionLogItem[] = [];
    let sum = 0;
    await Promise.all(
      result.data.map(async order => {
        try {
          const logsResult = await getProductionLogs(order.id);
          allLogs.push(...logsResult.data);
          sum += Number(logsResult.total_quantity);
        } catch {
          // 跳过加载失败的工单
        }
      })
    );
    allLogs.sort(
      (a, b) =>
        new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );
    logs.value = allLogs.slice(0, 50);
    logsTotalQty.value = sum;
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    logsLoading.value = false;
  }
}

function formatDate(value: string | null | undefined): string {
  return value ? dayjs(value).format("YYYY-MM-DD HH:mm") : "—";
}

onMounted(() => {
  void loadOrders();
});
</script>

<template>
  <div class="mes-page">
    <header class="page-header">
      <div class="page-heading">
        <h2 class="page-title">生产报工</h2>
        <p class="page-desc">对进行中的工单进行完工报工，记录生产数量。</p>
      </div>
    </header>

    <el-tabs v-model="historyTab" class="page-tabs">
      <!-- ── 待报工 ── -->
      <el-tab-pane label="待报工" name="pending">
        <el-card shadow="never" class="register">
          <div class="table-toolbar">
            <el-form
              :inline="true"
              class="filter-form"
              @submit.prevent="applyFilters"
            >
              <el-form-item label="关键词">
                <el-input
                  v-model="filterForm.keyword"
                  class="filter-form__input"
                  clearable
                  placeholder="工单号 / 产品编码 / 名称"
                  :prefix-icon="useRenderIcon(Search)"
                  @keyup.enter="applyFilters"
                />
              </el-form-item>
              <el-form-item label="产线">
                <el-input
                  v-model="filterForm.production_line"
                  class="filter-form__line"
                  clearable
                  placeholder="产线"
                />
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
            :data="orders"
            row-key="id"
            size="default"
          >
            <el-table-column label="工单号">
              <template #default="{ row }">
                <span class="mono">{{ row.work_order_no }}</span>
              </template>
            </el-table-column>
            <el-table-column label="产品">
              <template #default="{ row }">
                {{ row.product_name }}（{{ row.product_code }}）
              </template>
            </el-table-column>
            <el-table-column label="进度">
              <template #default="{ row }">
                <span class="mono">{{ formatProgress(row) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="产线">
              <template #default="{ row }">
                {{ row.production_line || "—" }}
              </template>
            </el-table-column>
            <el-table-column label="负责人">
              <template #default="{ row }">
                {{ row.assignee_name || "—" }}
              </template>
            </el-table-column>
            <el-table-column label="计划完成">
              <template #default="{ row }">{{
                formatDate(row.planned_end)
              }}</template>
            </el-table-column>
            <el-table-column label="操作">
              <template #default="{ row }">
                <el-button
                  v-if="canReport(row)"
                  type="primary"
                  link
                  @click="openReport(row)"
                >
                  报工
                </el-button>
                <span v-else class="no-perm">仅负责人可报工</span>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty description="没有进行中的工单" />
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
      </el-tab-pane>

      <!-- ── 报工记录 ── -->
      <el-tab-pane label="报工记录" name="history">
        <el-card shadow="never" class="register">
          <div v-if="logs.length" class="log-summary">
            累计完工：<strong>{{ logsTotalQty }}</strong> 件（进行中工单）
          </div>
          <el-table
            v-loading="logsLoading"
            :data="logs"
            row-key="id"
            size="default"
          >
            <el-table-column label="报工时间">
              <template #default="{ row }">
                {{ formatDate(row.created_at) }}
              </template>
            </el-table-column>
            <el-table-column label="工单号">
              <template #default="{ row }">
                <span class="mono">{{ row.work_order_no }}</span>
              </template>
            </el-table-column>
            <el-table-column label="数量">
              <template #default="{ row }">
                {{ Number(row.quantity) }} 件
              </template>
            </el-table-column>
            <el-table-column label="报工人">
              <template #default="{ row }">
                {{ row.reporter_name || "—" }}
              </template>
            </el-table-column>
            <el-table-column label="备注">
              <template #default="{ row }">{{ row.remark || "—" }}</template>
            </el-table-column>
            <template #empty>
              <el-empty description="暂无报工记录" />
            </template>
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- ── 报工弹窗 ── -->
    <el-dialog v-model="reportVisible" title="生产报工" width="420px">
      <p v-if="reportOrder" class="report-order-info">
        工单 <strong>{{ reportOrder.work_order_no }}</strong> （{{
          reportOrder.product_name
        }}），已完工
        <strong>{{ reportOrder.completed_quantity ?? 0 }}</strong> /
        {{ Number(reportOrder.quantity) }} {{ reportOrder.unit }}
      </p>
      <el-form
        ref="reportRef"
        :model="reportForm"
        :rules="reportRules"
        label-width="80px"
      >
        <el-form-item label="报工数量" prop="quantity">
          <el-input-number
            v-model="reportForm.quantity"
            :min="0.01"
            :precision="2"
            :step="1"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="reportForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="reportSubmitting" @click="reportVisible = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="reportSubmitting"
          @click="submitReport"
        >
          提交
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  gap: 24px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 16px;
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

.page-tabs {
  margin-top: 0;
}

.table-toolbar {
  padding: 14px 20px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.filter-form :deep(.el-form-item) {
  margin-right: 12px;
  margin-bottom: 0;
}

.filter-form__input {
  width: 220px;
}

.filter-form__line {
  width: 120px;
}

.register :deep(.el-card__body) {
  padding: 0;
}

.register-footer {
  display: flex;
  justify-content: flex-end;
  padding: 12px 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.mono {
  font-family: var(--el-font-family-mono, monospace);
  font-size: 13px;
}

.no-perm {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.log-summary {
  padding: 14px 20px 0;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.report-order-info {
  margin: 0 0 16px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}
</style>
