<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import {
  ElMessage,
  ElMessageBox,
  type FormInstance,
  type FormRules
} from "element-plus";
import dayjs from "dayjs";
import {
  createEquipment,
  createProductionLog,
  createWorkOrder,
  getEquipments,
  getProductionLogs,
  getWorkOrder,
  getWorkOrderAssignees,
  getWorkOrderHistory,
  getWorkOrders,
  updateEquipment,
  updateWorkOrder,
  type EquipmentItem,
  type EquipmentPayload,
  type EquipmentStatus,
  type ProductionLogItem,
  type WorkOrderAssignee,
  type WorkOrderHistoryItem,
  type WorkOrderItem,
  type WorkOrderPriority,
  type WorkOrderStatus
} from "@/api/ai";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";

import Plus from "~icons/ri/add-line";
import Search from "~icons/ri/search-line";
import Restart from "~icons/ri/restart-line";

defineOptions({ name: "MesWorkOrders" });

type TagType = "primary" | "success" | "info" | "warning" | "danger";

// ── 工单常量 ──────────────────────────────────────────────────────────────────

const statusOptions: { value: WorkOrderStatus; label: string }[] = [
  { value: "draft", label: "草稿" },
  { value: "released", label: "已下达" },
  { value: "in_progress", label: "生产中" },
  { value: "completed", label: "已完工" },
  { value: "closed", label: "已关闭" }
];
const statusLabels: Record<WorkOrderStatus, string> = {
  draft: "草稿",
  released: "已下达",
  in_progress: "生产中",
  completed: "已完工",
  closed: "已关闭"
};
const statusTagTypes: Record<WorkOrderStatus, TagType> = {
  draft: "info",
  released: "primary",
  in_progress: "warning",
  completed: "success",
  closed: "info"
};
const priorityLabels: Record<WorkOrderPriority, string> = {
  low: "低",
  normal: "普通",
  high: "高",
  urgent: "紧急"
};
const priorityTagTypes: Record<WorkOrderPriority, TagType> = {
  low: "info",
  normal: "primary",
  high: "warning",
  urgent: "danger"
};
const nextStatusMap: Record<
  WorkOrderStatus,
  { status: WorkOrderStatus; label: string } | null
> = {
  draft: { status: "released", label: "下达" },
  released: { status: "in_progress", label: "开工" },
  in_progress: { status: "completed", label: "完工" },
  completed: { status: "closed", label: "关闭" },
  closed: null
};
const historyLabels: Record<string, string> = {
  "work_order.create": "创建工单",
  "work_order.update": "修改工单",
  "work_order.status": "状态流转",
  "work_order.assign": "指派负责人",
  "work_order.production_log": "生产报工"
};

// ── 设备常量 ──────────────────────────────────────────────────────────────────

const equipmentStatusOptions: { value: EquipmentStatus; label: string }[] = [
  { value: "idle", label: "空闲" },
  { value: "in_use", label: "使用中" },
  { value: "maintenance", label: "维护中" }
];
const equipmentStatusLabels: Record<EquipmentStatus, string> = {
  idle: "空闲",
  in_use: "使用中",
  maintenance: "维护中"
};
const equipmentStatusTagTypes: Record<EquipmentStatus, TagType> = {
  idle: "success",
  in_use: "warning",
  maintenance: "danger"
};

// ── 页面 Tab ──────────────────────────────────────────────────────────────────

const activeTab = ref<"orders" | "equipments">("orders");

// ── 权限 ──────────────────────────────────────────────────────────────────────

const userStore = useUserStoreHook();
const isAdmin = computed(() =>
  (userStore.roles as string[])?.includes("admin")
);

// ── 工单列表 ──────────────────────────────────────────────────────────────────

const orders = ref<WorkOrderItem[]>([]);
const loading = ref(false);
const total = ref(0);
const page = ref(1);
const pageSize = ref(10);

const filterForm = reactive({
  keyword: "",
  status: "" as WorkOrderStatus | "",
  production_line: "",
  dateRange: null as [string, string] | null
});
const appliedKeyword = ref("");
const appliedStatus = ref<WorkOrderStatus | "">("");
const appliedLine = ref("");
const appliedFrom = ref<string>();
const appliedTo = ref<string>();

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
      status: appliedStatus.value || undefined,
      production_line: appliedLine.value || undefined,
      date_from: appliedFrom.value,
      date_to: appliedTo.value,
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
  appliedStatus.value = filterForm.status;
  appliedLine.value = filterForm.production_line.trim();
  appliedFrom.value = filterForm.dateRange?.[0];
  appliedTo.value = filterForm.dateRange?.[1];
  if (page.value !== 1) page.value = 1;
  else void loadOrders();
}

function resetFilters() {
  filterForm.keyword = "";
  filterForm.status = "";
  filterForm.production_line = "";
  filterForm.dateRange = null;
  appliedKeyword.value = "";
  appliedStatus.value = "";
  appliedLine.value = "";
  appliedFrom.value = undefined;
  appliedTo.value = undefined;
  if (page.value !== 1) page.value = 1;
  else void loadOrders();
}

const hasFilters = computed(() =>
  Boolean(
    appliedKeyword.value ||
      appliedStatus.value ||
      appliedLine.value ||
      appliedFrom.value
  )
);
const canReset = computed(
  () =>
    hasFilters.value ||
    Boolean(
      filterForm.keyword ||
        filterForm.status ||
        filterForm.production_line ||
        filterForm.dateRange
    )
);

function formatDate(value: string | null | undefined): string {
  return value ? dayjs(value).format("YYYY-MM-DD HH:mm") : "—";
}

function formatQuantity(row: WorkOrderItem): string {
  return `${Number(row.quantity)} ${row.unit}`;
}

// ── 工单详情 ──────────────────────────────────────────────────────────────────

const detailVisible = ref(false);
const detail = ref<WorkOrderItem | null>(null);
const detailLoading = ref(false);
const history = ref<WorkOrderHistoryItem[]>([]);
const detailTab = ref<"info" | "logs">("info");

const nextAction = computed(() =>
  detail.value ? nextStatusMap[detail.value.status] : null
);

async function openDetail(row: WorkOrderItem) {
  detailVisible.value = true;
  detailTab.value = "info";
  detail.value = row;
  await loadDetail(row.id);
}

async function loadDetail(id: number) {
  detailLoading.value = true;
  try {
    const [detailResult, historyResult] = await Promise.all([
      getWorkOrder(id),
      getWorkOrderHistory(id)
    ]);
    detail.value = detailResult.data;
    history.value = historyResult.data;
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    detailLoading.value = false;
  }
}

async function advanceStatus() {
  if (!detail.value || !nextAction.value) return;
  const { status, label } = nextAction.value;
  try {
    await ElMessageBox.confirm(
      `确认将工单 ${detail.value.work_order_no} ${label}？`,
      `${label}工单`,
      { type: "warning", confirmButtonText: label, cancelButtonText: "取消" }
    );
  } catch {
    return;
  }
  try {
    await updateWorkOrder(detail.value.id, { status });
    ElMessage.success(`已${label}`);
    await loadOrders(true);
    if (detail.value) await loadDetail(detail.value.id);
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

function historyStatus(item: WorkOrderHistoryItem): string {
  const after = item.detail?.after as { status?: WorkOrderStatus } | undefined;
  return after?.status ? statusLabels[after.status] : "";
}

// ── 工单表单 ──────────────────────────────────────────────────────────────────

const formVisible = ref(false);
const formRef = ref<FormInstance>();
const formSubmitting = ref(false);
const editingId = ref<number | null>(null);
const editingStatus = ref<WorkOrderStatus | null>(null);
const assignees = ref<WorkOrderAssignee[]>([]);
const equipmentOptions = ref<EquipmentItem[]>([]);
const form = reactive({
  product_code: "",
  product_name: "",
  quantity: 1,
  unit: "件",
  priority: "normal" as WorkOrderPriority,
  production_line: "",
  planned_start: "",
  planned_end: "",
  assignee_id: null as number | null,
  equipment_id: null as number | null,
  remark: ""
});
const rules: FormRules = {
  product_code: [
    { required: true, message: "请输入产品编码", trigger: "blur" }
  ],
  product_name: [
    { required: true, message: "请输入产品名称", trigger: "blur" }
  ],
  quantity: [{ required: true, message: "请输入数量", trigger: "blur" }],
  unit: [{ required: true, message: "请输入单位", trigger: "blur" }]
};

const isEditing = computed(() => editingId.value !== null);
const canEditBase = computed(
  () => !isEditing.value || editingStatus.value === "draft"
);

async function loadAssignees() {
  if (assignees.value.length) return;
  try {
    assignees.value = (await getWorkOrderAssignees()).data;
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

async function loadEquipmentOptions() {
  try {
    const result = await getEquipments({ page_size: 100 });
    equipmentOptions.value = result.data;
  } catch {
    // 加载失败不阻塞表单
  }
}

function resetForm() {
  form.product_code = "";
  form.product_name = "";
  form.quantity = 1;
  form.unit = "件";
  form.priority = "normal";
  form.production_line = "";
  form.planned_start = "";
  form.planned_end = "";
  form.assignee_id = null;
  form.equipment_id = null;
  form.remark = "";
}

async function openCreate() {
  editingId.value = null;
  editingStatus.value = null;
  resetForm();
  formVisible.value = true;
  await Promise.all([loadAssignees(), loadEquipmentOptions()]);
}

function openEdit(row: WorkOrderItem) {
  editingId.value = row.id;
  editingStatus.value = row.status;
  form.product_code = row.product_code;
  form.product_name = row.product_name;
  form.quantity = Number(row.quantity);
  form.unit = row.unit;
  form.priority = row.priority;
  form.production_line = row.production_line ?? "";
  form.planned_start = row.planned_start
    ? dayjs(row.planned_start).format("YYYY-MM-DDTHH:mm:ss")
    : "";
  form.planned_end = row.planned_end
    ? dayjs(row.planned_end).format("YYYY-MM-DDTHH:mm:ss")
    : "";
  form.assignee_id = row.assignee_id;
  form.equipment_id = row.equipment_id;
  form.remark = row.remark;
  formVisible.value = true;
  void Promise.all([loadAssignees(), loadEquipmentOptions()]);
}

function buildPayload() {
  const common = {
    priority: form.priority,
    production_line: form.production_line.trim() || null,
    planned_start: form.planned_start || null,
    planned_end: form.planned_end || null,
    assignee_id: form.assignee_id,
    equipment_id: form.equipment_id,
    remark: form.remark.trim()
  };
  if (isEditing.value && !canEditBase.value) return common;
  return {
    ...common,
    product_code: form.product_code.trim(),
    product_name: form.product_name.trim(),
    quantity: form.quantity,
    unit: form.unit.trim()
  };
}

async function submitForm() {
  if (!formRef.value) return;
  try {
    await formRef.value.validate();
  } catch {
    return;
  }
  formSubmitting.value = true;
  try {
    if (editingId.value) {
      await updateWorkOrder(editingId.value, buildPayload());
      ElMessage.success("已保存");
    } else {
      await createWorkOrder(buildPayload());
      ElMessage.success("已创建工单");
    }
    formVisible.value = false;
    await loadOrders(true);
    if (detailVisible.value && detail.value) {
      await loadDetail(detail.value.id);
    }
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    formSubmitting.value = false;
  }
}

// ── 生产报工 ──────────────────────────────────────────────────────────────────

const logs = ref<ProductionLogItem[]>([]);
const totalLogQty = ref<number>(0);
const logsLoading = ref(false);
const logFormVisible = ref(false);
const logFormRef = ref<FormInstance>();
const logFormSubmitting = ref(false);
const logForm = reactive({ quantity: 1, remark: "" });
const logRules: FormRules = {
  quantity: [{ required: true, message: "请输入报工数量", trigger: "blur" }]
};

async function loadLogs(id: number) {
  logsLoading.value = true;
  try {
    const result = await getProductionLogs(id);
    logs.value = result.data;
    totalLogQty.value = Number(result.total_quantity);
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    logsLoading.value = false;
  }
}

watch(detailTab, tab => {
  if (tab === "logs" && detail.value) void loadLogs(detail.value.id);
});

function openLogForm() {
  logForm.quantity = 1;
  logForm.remark = "";
  logFormVisible.value = true;
}

async function submitLog() {
  if (!logFormRef.value || !detail.value) return;
  try {
    await logFormRef.value.validate();
  } catch {
    return;
  }
  logFormSubmitting.value = true;
  try {
    await createProductionLog(detail.value.id, {
      quantity: logForm.quantity,
      remark: logForm.remark.trim()
    });
    ElMessage.success("报工成功");
    logFormVisible.value = false;
    await loadLogs(detail.value.id);
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    logFormSubmitting.value = false;
  }
}

// ── 设备台账 ──────────────────────────────────────────────────────────────────

const equipments = ref<EquipmentItem[]>([]);
const equipLoading = ref(false);
const equipTotal = ref(0);
const equipPage = ref(1);
const equipPageSize = ref(20);

const equipFilterForm = reactive({
  production_line: "",
  status: "" as EquipmentStatus | ""
});
const equipAppliedLine = ref("");
const equipAppliedStatus = ref<EquipmentStatus | "">("");

watch(equipPage, () => void loadEquipments());
watch(equipPageSize, () => {
  if (equipPage.value !== 1) equipPage.value = 1;
  else void loadEquipments();
});

async function loadEquipments(silent = false) {
  if (!silent) equipLoading.value = true;
  try {
    const result = await getEquipments({
      production_line: equipAppliedLine.value || undefined,
      status: equipAppliedStatus.value || undefined,
      page: equipPage.value,
      page_size: equipPageSize.value
    });
    equipments.value = result.data;
    equipTotal.value = result.total;
  } catch (error) {
    if (!silent) ElMessage.error(readableError(error));
  } finally {
    if (!silent) equipLoading.value = false;
  }
}

function applyEquipFilters() {
  equipAppliedLine.value = equipFilterForm.production_line.trim();
  equipAppliedStatus.value = equipFilterForm.status;
  if (equipPage.value !== 1) equipPage.value = 1;
  else void loadEquipments();
}

function resetEquipFilters() {
  equipFilterForm.production_line = "";
  equipFilterForm.status = "";
  equipAppliedLine.value = "";
  equipAppliedStatus.value = "";
  if (equipPage.value !== 1) equipPage.value = 1;
  else void loadEquipments();
}

const equipCanReset = computed(
  () =>
    Boolean(equipAppliedLine.value || equipAppliedStatus.value) ||
    Boolean(equipFilterForm.production_line || equipFilterForm.status)
);

const equipHasFilters = computed(() =>
  Boolean(equipAppliedLine.value || equipAppliedStatus.value)
);

// ── 设备表单 ──────────────────────────────────────────────────────────────────

const equipFormVisible = ref(false);
const equipFormRef = ref<FormInstance>();
const equipFormSubmitting = ref(false);
const editingEquipId = ref<number | null>(null);
const equipForm = reactive({
  name: "",
  model: "",
  production_line: "",
  status: "idle" as EquipmentStatus,
  remark: ""
});
const equipRules: FormRules = {
  name: [{ required: true, message: "请输入设备名称", trigger: "blur" }],
  status: [{ required: true, message: "请选择状态", trigger: "change" }]
};

function openEquipCreate() {
  editingEquipId.value = null;
  equipForm.name = "";
  equipForm.model = "";
  equipForm.production_line = "";
  equipForm.status = "idle";
  equipForm.remark = "";
  equipFormVisible.value = true;
}

function openEquipEdit(row: EquipmentItem) {
  editingEquipId.value = row.id;
  equipForm.name = row.name;
  equipForm.model = row.model;
  equipForm.production_line = row.production_line ?? "";
  equipForm.status = row.status;
  equipForm.remark = row.remark;
  equipFormVisible.value = true;
}

async function submitEquipForm() {
  if (!equipFormRef.value) return;
  try {
    await equipFormRef.value.validate();
  } catch {
    return;
  }
  equipFormSubmitting.value = true;
  const payload: EquipmentPayload = {
    name: equipForm.name.trim(),
    model: equipForm.model.trim(),
    production_line: equipForm.production_line.trim() || null,
    status: equipForm.status,
    remark: equipForm.remark.trim()
  };
  try {
    if (editingEquipId.value) {
      await updateEquipment(editingEquipId.value, payload);
      ElMessage.success("已保存");
    } else {
      await createEquipment(payload);
      ElMessage.success("已创建设备");
    }
    equipFormVisible.value = false;
    await loadEquipments(true);
    equipmentOptions.value = [];
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    equipFormSubmitting.value = false;
  }
}

onMounted(() => {
  void loadOrders();
  void loadEquipments();
});
</script>

<template>
  <div class="mes-page">
    <header class="page-header">
      <div class="page-heading">
        <h2 class="page-title">MES 工单管理</h2>
        <p class="page-desc">
          管理生产工单与设备台账，支持对话查询与建单、改单、关单。
        </p>
      </div>
      <div class="page-actions">
        <el-button
          v-if="activeTab === 'orders'"
          v-perms="'mes:workorder:manage'"
          type="primary"
          :icon="useRenderIcon(Plus)"
          @click="openCreate"
        >
          新建工单
        </el-button>
        <el-button
          v-if="activeTab === 'equipments'"
          v-perms="'mes:workorder:manage'"
          type="primary"
          :icon="useRenderIcon(Plus)"
          @click="openEquipCreate"
        >
          新增设备
        </el-button>
      </div>
    </header>

    <el-tabs v-model="activeTab" class="page-tabs">
      <!-- ── 工单台账 Tab ── -->
      <el-tab-pane label="工单台账" name="orders">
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
              <el-form-item label="状态">
                <el-select
                  v-model="filterForm.status"
                  class="filter-form__select"
                  clearable
                  placeholder="全部状态"
                >
                  <el-option
                    v-for="item in statusOptions"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </el-select>
              </el-form-item>
              <el-form-item label="产线">
                <el-input
                  v-model="filterForm.production_line"
                  class="filter-form__line"
                  clearable
                  placeholder="产线"
                />
              </el-form-item>
              <el-form-item label="计划完成">
                <el-date-picker
                  v-model="filterForm.dateRange"
                  class="filter-form__date"
                  type="daterange"
                  value-format="YYYY-MM-DD"
                  start-placeholder="开始日期"
                  end-placeholder="结束日期"
                  clearable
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
                <span class="order-no">{{ row.work_order_no }}</span>
              </template>
            </el-table-column>
            <el-table-column label="产品">
              <template #default="{ row }">
                <div class="product-cell">
                  <span class="product-name">{{ row.product_name }}</span>
                  <span class="product-code">{{ row.product_code }}</span>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="数量">
              <template #default="{ row }">{{ formatQuantity(row) }}</template>
            </el-table-column>
            <el-table-column label="状态">
              <template #default="{ row }">
                <el-tag size="small" :type="statusTagTypes[row.status]">
                  {{ statusLabels[row.status] }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="优先级">
              <template #default="{ row }">
                <el-tag
                  size="small"
                  effect="plain"
                  :type="priorityTagTypes[row.priority]"
                >
                  {{ priorityLabels[row.priority] }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="产线">
              <template #default="{ row }">
                {{ row.production_line || "—" }}
              </template>
            </el-table-column>
            <el-table-column label="计划完成">
              <template #default="{ row }">{{
                formatDate(row.planned_end)
              }}</template>
            </el-table-column>
            <el-table-column label="负责人">
              <template #default="{ row }">
                {{ row.assignee_name || "—" }}
              </template>
            </el-table-column>
            <el-table-column label="操作">
              <template #default="{ row }">
                <el-space size="small">
                  <el-button link type="primary" @click="openDetail(row)">
                    详情
                  </el-button>
                  <el-button
                    v-if="['draft', 'released'].includes(row.status)"
                    v-perms="'mes:workorder:manage'"
                    link
                    type="primary"
                    @click="openEdit(row)"
                  >
                    编辑
                  </el-button>
                </el-space>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty
                :description="hasFilters ? '没有匹配的工单' : '还没有工单'"
              >
                <el-button
                  v-if="!hasFilters"
                  v-perms="'mes:workorder:manage'"
                  type="primary"
                  plain
                  @click="openCreate"
                >
                  新建第一张工单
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
      </el-tab-pane>

      <!-- ── 设备台账 Tab ── -->
      <el-tab-pane label="设备台账" name="equipments">
        <el-card shadow="never" class="register">
          <div class="table-toolbar">
            <el-form
              :inline="true"
              class="filter-form"
              @submit.prevent="applyEquipFilters"
            >
              <el-form-item label="产线">
                <el-input
                  v-model="equipFilterForm.production_line"
                  class="filter-form__line"
                  clearable
                  placeholder="产线"
                />
              </el-form-item>
              <el-form-item label="状态">
                <el-select
                  v-model="equipFilterForm.status"
                  class="filter-form__select"
                  clearable
                  placeholder="全部状态"
                >
                  <el-option
                    v-for="item in equipmentStatusOptions"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </el-select>
              </el-form-item>
              <el-form-item>
                <el-button
                  :icon="useRenderIcon(Restart)"
                  :disabled="!equipCanReset"
                  @click="resetEquipFilters"
                >
                  重置
                </el-button>
                <el-button
                  type="primary"
                  :icon="useRenderIcon(Search)"
                  @click="applyEquipFilters"
                >
                  搜索
                </el-button>
              </el-form-item>
            </el-form>
          </div>

          <el-table
            v-loading="equipLoading"
            :data="equipments"
            row-key="id"
            size="default"
          >
            <el-table-column label="设备编号">
              <template #default="{ row }">
                <span class="order-no">{{ row.equipment_no }}</span>
              </template>
            </el-table-column>
            <el-table-column label="名称" prop="name" />
            <el-table-column label="型号">
              <template #default="{ row }">{{ row.model || "—" }}</template>
            </el-table-column>
            <el-table-column label="产线">
              <template #default="{ row }">
                {{ row.production_line || "—" }}
              </template>
            </el-table-column>
            <el-table-column label="状态">
              <template #default="{ row }">
                <el-tag
                  size="small"
                  :type="equipmentStatusTagTypes[row.status as EquipmentStatus]"
                >
                  {{ equipmentStatusLabels[row.status as EquipmentStatus] }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="备注">
              <template #default="{ row }">{{ row.remark || "—" }}</template>
            </el-table-column>
            <el-table-column label="操作">
              <template #default="{ row }">
                <el-button
                  v-perms="'mes:workorder:manage'"
                  link
                  type="primary"
                  @click="openEquipEdit(row)"
                >
                  编辑
                </el-button>
              </template>
            </el-table-column>
            <template #empty>
              <el-empty
                :description="equipHasFilters ? '没有匹配的设备' : '还没有设备'"
              >
                <el-button
                  v-if="!equipHasFilters"
                  v-perms="'mes:workorder:manage'"
                  type="primary"
                  plain
                  @click="openEquipCreate"
                >
                  新增第一台设备
                </el-button>
              </el-empty>
            </template>
          </el-table>

          <footer class="register-footer">
            <el-pagination
              v-model:current-page="equipPage"
              v-model:page-size="equipPageSize"
              background
              :page-sizes="[20, 50, 100]"
              :total="equipTotal"
              layout="sizes, prev, pager, next"
            />
          </footer>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- ── 工单详情抽屉 ── -->
    <el-drawer
      v-model="detailVisible"
      title="工单详情"
      size="560px"
      :destroy-on-close="false"
    >
      <div v-loading="detailLoading">
        <template v-if="detail">
          <div class="detail-head">
            <div>
              <p class="detail-no">{{ detail.work_order_no }}</p>
              <p class="detail-product">
                {{ detail.product_name }}（{{ detail.product_code }}）
              </p>
            </div>
            <el-tag :type="statusTagTypes[detail.status]">
              {{ statusLabels[detail.status] }}
            </el-tag>
          </div>

          <div
            v-if="nextAction"
            v-perms="'mes:workorder:manage'"
            class="detail-actions"
          >
            <el-button type="primary" @click="advanceStatus">
              {{ nextAction.label }}
            </el-button>
            <el-button
              v-if="['draft', 'released'].includes(detail.status)"
              @click="openEdit(detail)"
            >
              编辑
            </el-button>
            <el-button
              v-if="detail.status === 'in_progress' && isAdmin"
              @click="openLogForm"
            >
              报工
            </el-button>
          </div>
          <div
            v-else-if="detail.status === 'in_progress' && isAdmin"
            class="detail-actions"
          >
            <el-button @click="openLogForm">报工</el-button>
          </div>

          <el-tabs v-model="detailTab" class="detail-tabs">
            <el-tab-pane label="基本信息" name="info">
              <el-descriptions :column="1" border class="detail-desc">
                <el-descriptions-item label="产品">
                  {{ detail.product_name }}（{{ detail.product_code }}）
                </el-descriptions-item>
                <el-descriptions-item label="数量">
                  {{ formatQuantity(detail) }}
                </el-descriptions-item>
                <el-descriptions-item label="优先级">
                  {{ priorityLabels[detail.priority] }}
                </el-descriptions-item>
                <el-descriptions-item label="产线">
                  {{ detail.production_line || "—" }}
                </el-descriptions-item>
                <el-descriptions-item label="关联设备">
                  {{ detail.equipment_no || "—" }}
                </el-descriptions-item>
                <el-descriptions-item label="负责人">
                  {{ detail.assignee_name || "—" }}
                </el-descriptions-item>
                <el-descriptions-item label="计划开始">
                  {{ formatDate(detail.planned_start) }}
                </el-descriptions-item>
                <el-descriptions-item label="计划结束">
                  {{ formatDate(detail.planned_end) }}
                </el-descriptions-item>
                <el-descriptions-item label="实际开始">
                  {{ formatDate(detail.actual_start) }}
                </el-descriptions-item>
                <el-descriptions-item label="实际结束">
                  {{ formatDate(detail.actual_end) }}
                </el-descriptions-item>
                <el-descriptions-item label="备注">
                  {{ detail.remark || "—" }}
                </el-descriptions-item>
              </el-descriptions>

              <h3 class="detail-subtitle">操作记录</h3>
              <el-timeline v-if="history.length">
                <el-timeline-item
                  v-for="(item, index) in history"
                  :key="item.id"
                  :timestamp="formatDate(item.created_at)"
                  :color="index === 0 ? 'var(--el-color-primary)' : ''"
                  :hollow="index !== 0"
                >
                  <span>{{ item.user_name }}</span>
                  <span class="history-action">
                    {{ historyLabels[item.action] ?? item.action }}
                  </span>
                  <span v-if="historyStatus(item)" class="history-status">
                    → {{ historyStatus(item) }}
                  </span>
                </el-timeline-item>
              </el-timeline>
              <el-empty v-else description="暂无操作记录" :image-size="64" />
            </el-tab-pane>

            <el-tab-pane label="报工记录" name="logs">
              <div v-loading="logsLoading">
                <div v-if="logs.length" class="log-summary">
                  累计完工：<strong>{{ totalLogQty }} {{ detail.unit }}</strong>
                  / 计划 {{ Number(detail.quantity) }} {{ detail.unit }}
                </div>
                <el-table :data="logs" size="small">
                  <el-table-column label="报工时间">
                    <template #default="{ row }">{{
                      formatDate(row.created_at)
                    }}</template>
                  </el-table-column>
                  <el-table-column label="数量">
                    <template #default="{ row }">
                      {{ Number(row.quantity) }} {{ detail.unit }}
                    </template>
                  </el-table-column>
                  <el-table-column label="报工人">
                    <template #default="{ row }">
                      {{ row.reporter_name || "—" }}
                    </template>
                  </el-table-column>
                  <el-table-column label="备注">
                    <template #default="{ row }">
                      {{ row.remark || "—" }}
                    </template>
                  </el-table-column>
                </el-table>
                <el-empty
                  v-if="!logsLoading && !logs.length"
                  description="暂无报工记录"
                  :image-size="64"
                />
              </div>
            </el-tab-pane>
          </el-tabs>
        </template>
      </div>
    </el-drawer>

    <!-- ── 工单表单 ── -->
    <el-dialog
      v-model="formVisible"
      :title="isEditing ? '编辑工单' : '新建工单'"
      width="560px"
    >
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="产品编码" prop="product_code">
          <el-input
            v-model="form.product_code"
            :disabled="!canEditBase"
            placeholder="如 P-100"
          />
        </el-form-item>
        <el-form-item label="产品名称" prop="product_name">
          <el-input
            v-model="form.product_name"
            :disabled="!canEditBase"
            placeholder="如 电机外壳"
          />
        </el-form-item>
        <el-form-item label="数量" prop="quantity">
          <el-input-number
            v-model="form.quantity"
            :min="0.01"
            :precision="2"
            :step="1"
            :disabled="!canEditBase"
          />
        </el-form-item>
        <el-form-item label="单位" prop="unit">
          <el-input
            v-model="form.unit"
            :disabled="!canEditBase"
            placeholder="件"
          />
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="form.priority">
            <el-option label="低" value="low" />
            <el-option label="普通" value="normal" />
            <el-option label="高" value="high" />
            <el-option label="紧急" value="urgent" />
          </el-select>
        </el-form-item>
        <el-form-item label="产线">
          <el-input v-model="form.production_line" placeholder="如 一号线" />
        </el-form-item>
        <el-form-item label="关联设备">
          <el-select
            v-model="form.equipment_id"
            clearable
            placeholder="选择设备"
          >
            <el-option
              v-for="item in equipmentOptions"
              :key="item.id"
              :label="`${item.equipment_no} ${item.name}`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="计划开始">
          <el-date-picker
            v-model="form.planned_start"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            placeholder="选择时间"
          />
        </el-form-item>
        <el-form-item label="计划结束">
          <el-date-picker
            v-model="form.planned_end"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            placeholder="选择时间"
          />
        </el-form-item>
        <el-form-item label="负责人">
          <el-select
            v-model="form.assignee_id"
            clearable
            placeholder="选择负责人"
          >
            <el-option
              v-for="item in assignees"
              :key="item.id"
              :label="item.nickname"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="formSubmitting" @click="formVisible = false">
          取消
        </el-button>
        <el-button type="primary" :loading="formSubmitting" @click="submitForm">
          保存
        </el-button>
      </template>
    </el-dialog>

    <!-- ── 报工表单 ── -->
    <el-dialog v-model="logFormVisible" title="生产报工" width="400px">
      <el-form
        ref="logFormRef"
        :model="logForm"
        :rules="logRules"
        label-width="80px"
      >
        <el-form-item label="报工数量" prop="quantity">
          <el-input-number
            v-model="logForm.quantity"
            :min="0.01"
            :precision="2"
            :step="1"
          />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="logForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button
          :disabled="logFormSubmitting"
          @click="logFormVisible = false"
        >
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="logFormSubmitting"
          @click="submitLog"
        >
          提交
        </el-button>
      </template>
    </el-dialog>

    <!-- ── 设备表单 ── -->
    <el-dialog
      v-model="equipFormVisible"
      :title="editingEquipId ? '编辑设备' : '新增设备'"
      width="480px"
    >
      <el-form
        ref="equipFormRef"
        :model="equipForm"
        :rules="equipRules"
        label-width="80px"
      >
        <el-form-item label="设备名称" prop="name">
          <el-input v-model="equipForm.name" placeholder="如 数控车床" />
        </el-form-item>
        <el-form-item label="型号">
          <el-input v-model="equipForm.model" placeholder="如 CKA6150" />
        </el-form-item>
        <el-form-item label="产线">
          <el-input
            v-model="equipForm.production_line"
            placeholder="如 一号线"
          />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-select v-model="equipForm.status">
            <el-option
              v-for="item in equipmentStatusOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="equipForm.remark" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button
          :disabled="equipFormSubmitting"
          @click="equipFormVisible = false"
        >
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="equipFormSubmitting"
          @click="submitEquipForm"
        >
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.mes-page {
  padding: 24px;
}

.page-header {
  display: flex;
  gap: 24px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 4px;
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

.page-tabs {
  margin-top: 16px;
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

.filter-form__select {
  width: 140px;
}

.filter-form__line {
  width: 120px;
}

.filter-form__date {
  width: 240px;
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

.order-no {
  font-family: var(--el-font-family-mono, monospace);
  font-size: 13px;
}

.product-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.product-name {
  color: var(--el-text-color-primary);
}

.product-code {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.detail-head {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  justify-content: space-between;
  padding-bottom: 12px;
}

.detail-no {
  margin: 0;
  font-family: var(--el-font-family-mono, monospace);
  font-size: 16px;
  font-weight: 600;
}

.detail-product {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.detail-actions {
  display: flex;
  gap: 8px;
  padding-bottom: 16px;
}

.detail-tabs {
  margin-top: 4px;
}

.detail-desc {
  margin-bottom: 20px;
}

.detail-subtitle {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 600;
}

.history-action {
  margin-left: 6px;
}

.history-status {
  margin-left: 6px;
  color: var(--el-text-color-secondary);
}

.log-summary {
  padding: 8px 0 12px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

@media screen and (width <= 768px) {
  .mes-page {
    padding: 16px;
  }

  .page-header {
    flex-direction: column;
    gap: 12px;
  }

  .filter-form :deep(.el-form-item) {
    display: block;
    margin-right: 0;
    margin-bottom: 12px;
  }

  .filter-form__input,
  .filter-form__select,
  .filter-form__line,
  .filter-form__date {
    width: 100%;
  }
}
</style>
