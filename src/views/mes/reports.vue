<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";
import dayjs from "dayjs";
import type { PaginationProps } from "@pureadmin/table";
import { PureTableBar } from "@/components/RePureTableBar";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { hasPerms } from "@/utils/auth";
import { useUserStoreHook } from "@/store/modules/user";
import {
  createProductionLog,
  getProductionLogs,
  getWorkOrders,
  type ProductionLogItem,
  type WorkOrderItem,
  type WorkOrderStatus
} from "@/api/ai";

import Search from "~icons/ri/search-line";
import Restart from "~icons/ri/restart-line";

defineOptions({ name: "MesReports" });

// ── 待报工列表 ────────────────────────────────────────────────────────────────

const userStore = useUserStoreHook();

const orders = ref<WorkOrderItem[]>([]);
const loading = ref(false);
const formRef = ref<FormInstance>();

const pagination = reactive<PaginationProps>({
  total: 0,
  pageSize: 10,
  currentPage: 1,
  background: true,
  pageSizes: [10, 20, 50]
});

const filterForm = reactive({ keyword: "", production_line: "" });
const appliedKeyword = ref("");
const appliedLine = ref("");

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
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    orders.value = result.data;
    pagination.total = result.total;
    if (
      orders.value.length === 0 &&
      pagination.total > 0 &&
      pagination.currentPage > 1
    ) {
      pagination.currentPage = Math.max(
        1,
        Math.ceil(pagination.total / pagination.pageSize)
      );
      return loadOrders(silent);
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
  pagination.currentPage = 1;
  void loadOrders();
}

function resetFilters() {
  formRef.value?.resetFields();
  appliedKeyword.value = "";
  appliedLine.value = "";
  pagination.currentPage = 1;
  void loadOrders();
}

function handleSizeChange(val: number) {
  pagination.pageSize = val;
  pagination.currentPage = 1;
  void loadOrders();
}

function handleCurrentChange(val: number) {
  pagination.currentPage = val;
  void loadOrders();
}

function formatProgress(row: WorkOrderItem): string {
  return `${row.completed_quantity ?? 0}/${Number(row.quantity)} ${row.unit}`;
}

const orderColumns: TableColumnList = [
  { label: "工单号", prop: "work_order_no", slot: "work_order_no" },
  { label: "产品", prop: "product_name", slot: "product" },
  { label: "进度", prop: "completed_quantity", slot: "progress" },
  {
    label: "产线",
    prop: "production_line",
    formatter: row => row.production_line || "—"
  },
  {
    label: "负责人",
    prop: "assignee_name",
    formatter: row => row.assignee_name || "—"
  },
  {
    label: "计划完成",
    prop: "planned_end",
    formatter: row => formatDate(row.planned_end)
  },
  { label: "操作", fixed: "right", slot: "operation" }
];

const logColumns: TableColumnList = [
  {
    label: "报工时间",
    prop: "created_at",
    formatter: row => formatDate(row.created_at)
  },
  { label: "工单号", prop: "work_order_no", slot: "work_order_no" },
  {
    label: "数量",
    prop: "quantity",
    formatter: row => `${Number(row.quantity)} 件`
  },
  {
    label: "报工人",
    prop: "reporter_name",
    formatter: row => row.reporter_name || "—"
  },
  { label: "备注", prop: "remark", formatter: row => row.remark || "—" }
];

function canReport(row: WorkOrderItem): boolean {
  if (!hasPerms("mes:report:create")) return false;
  return userStore.dataScope === "all" || row.assignee_id === userStore.id;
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
    <el-tabs v-model="historyTab" class="page-tabs">
      <!-- ── 待报工 ── -->
      <el-tab-pane label="待报工" name="pending">
        <el-form
          ref="formRef"
          :inline="true"
          :model="filterForm"
          class="search-form bg-bg_color w-full overflow-auto pl-8 pt-3"
          @submit.prevent="applyFilters"
        >
          <el-form-item label="关键词" prop="keyword">
            <el-input
              v-model="filterForm.keyword"
              placeholder="工单号 / 产品编码 / 名称"
              clearable
              :prefix-icon="useRenderIcon(Search)"
              class="w-55!"
              @keyup.enter="applyFilters"
            />
          </el-form-item>
          <el-form-item label="产线" prop="production_line">
            <el-input
              v-model="filterForm.production_line"
              placeholder="请输入产线"
              clearable
              class="w-42.5!"
            />
          </el-form-item>
          <el-form-item>
            <el-button
              type="primary"
              :icon="useRenderIcon(Search)"
              :loading="loading"
              @click="applyFilters"
            >
              搜索
            </el-button>
            <el-button :icon="useRenderIcon(Restart)" @click="resetFilters">
              重置
            </el-button>
          </el-form-item>
        </el-form>

        <PureTableBar :columns="orderColumns" @refresh="loadOrders">
          <template #title>
            <div>
              <p class="table-title">生产报工</p>
              <p class="table-desc">
                对进行中的工单进行完工报工，记录生产数量。
              </p>
            </div>
          </template>
          <template #default="{ size, dynamicColumns }">
            <pure-table
              row-key="id"
              align-whole="center"
              table-layout="auto"
              :loading="loading"
              :size="size"
              adaptive
              :adaptiveConfig="{ offsetBottom: 108 }"
              :data="orders"
              :columns="dynamicColumns"
              :pagination="{ ...pagination, size }"
              :header-cell-style="{
                background: 'var(--el-fill-color-light)',
                color: 'var(--el-text-color-primary)'
              }"
              @page-size-change="handleSizeChange"
              @page-current-change="handleCurrentChange"
            >
              <template #work_order_no="{ row }">
                <span class="mono">{{ row.work_order_no }}</span>
              </template>
              <template #product="{ row }">
                {{ row.product_name }}（{{ row.product_code }}）
              </template>
              <template #progress="{ row }">
                <span class="mono">{{ formatProgress(row) }}</span>
              </template>
              <template #operation="{ row }">
                <el-button
                  v-if="canReport(row)"
                  type="primary"
                  link
                  :size="size"
                  @click="openReport(row)"
                >
                  报工
                </el-button>
                <span v-else class="no-perm">仅负责人可报工</span>
              </template>
              <template #empty>
                <el-empty description="没有进行中的工单" />
              </template>
            </pure-table>
          </template>
        </PureTableBar>
      </el-tab-pane>

      <!-- ── 报工记录 ── -->
      <el-tab-pane label="报工记录" name="history">
        <PureTableBar :columns="logColumns" @refresh="loadHistory">
          <template #title>
            <div>
              <p class="table-title">报工记录</p>
              <p v-if="logs.length" class="table-desc">
                累计完工：<strong>{{ logsTotalQty }}</strong> 件（进行中工单）
              </p>
            </div>
          </template>
          <template #default="{ size, dynamicColumns }">
            <pure-table
              row-key="id"
              align-whole="center"
              table-layout="auto"
              :loading="logsLoading"
              :size="size"
              adaptive
              :adaptiveConfig="{ offsetBottom: 108 }"
              :data="logs"
              :columns="dynamicColumns"
              :header-cell-style="{
                background: 'var(--el-fill-color-light)',
                color: 'var(--el-text-color-primary)'
              }"
            >
              <template #work_order_no="{ row }">
                <span class="mono">{{ row.work_order_no }}</span>
              </template>
              <template #empty>
                <el-empty description="暂无报工记录" />
              </template>
            </pure-table>
          </template>
        </PureTableBar>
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

<style lang="scss" scoped>
.page-tabs {
  margin-top: 0;
}

.search-form {
  :deep(.el-form-item) {
    margin-bottom: 12px;
  }
}

.table-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 22px;
  color: var(--el-text-color-primary);
}

.table-desc {
  margin: 2px 0 0;
  font-size: 13px;
  line-height: 18px;
  color: var(--el-text-color-secondary);
}

.mono {
  font-family: var(--el-font-family-mono, monospace);
  font-size: 13px;
}

.no-perm {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.report-order-info {
  margin: 0 0 16px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}
</style>
