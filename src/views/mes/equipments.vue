<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import {
  ElMessage,
  ElMessageBox,
  type FormInstance,
  type FormRules
} from "element-plus";
import type { PaginationProps } from "@pureadmin/table";
import { PureTableBar } from "@/components/RePureTableBar";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createEquipment,
  deleteEquipment,
  getEquipments,
  getMaintenanceLogs,
  updateEquipment,
  type EquipmentItem,
  type EquipmentPayload,
  type EquipmentStatus,
  type MaintenanceLogItem
} from "@/api/ai";

import Plus from "~icons/ri/add-line";
import Search from "~icons/ri/search-line";
import Restart from "~icons/ri/restart-line";

defineOptions({ name: "MesEquipments" });

type TagType = "primary" | "success" | "info" | "warning" | "danger";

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

// ── 设备列表 ──────────────────────────────────────────────────────────────────

const equipments = ref<EquipmentItem[]>([]);
const equipLoading = ref(false);
const formRef = ref<FormInstance>();

const pagination = reactive<PaginationProps>({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true,
  pageSizes: [20, 50, 100]
});

const equipFilterForm = reactive({
  production_line: "",
  status: "" as EquipmentStatus | ""
});
const equipAppliedLine = ref("");
const equipAppliedStatus = ref<EquipmentStatus | "">("");

const columns: TableColumnList = [
  { label: "设备编号", prop: "equipment_no", slot: "equipment_no" },
  { label: "名称", prop: "name" },
  { label: "型号", prop: "model", formatter: row => row.model || "—" },
  {
    label: "产线",
    prop: "production_line",
    formatter: row => row.production_line || "—"
  },
  { label: "状态", prop: "status", slot: "status" },
  { label: "备注", prop: "remark", formatter: row => row.remark || "—" },
  { label: "操作", fixed: "right", slot: "operation" }
];

function readableError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "操作失败，请稍后重试";
}

async function loadEquipments(silent = false) {
  if (!silent) equipLoading.value = true;
  try {
    const result = await getEquipments({
      production_line: equipAppliedLine.value || undefined,
      status: equipAppliedStatus.value || undefined,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    equipments.value = result.data;
    pagination.total = result.total;
    if (
      equipments.value.length === 0 &&
      pagination.total > 0 &&
      pagination.currentPage > 1
    ) {
      pagination.currentPage = Math.max(
        1,
        Math.ceil(pagination.total / pagination.pageSize)
      );
      return loadEquipments(silent);
    }
  } catch (error) {
    if (!silent) ElMessage.error(readableError(error));
  } finally {
    if (!silent) equipLoading.value = false;
  }
}

function applyEquipFilters() {
  equipAppliedLine.value = equipFilterForm.production_line.trim();
  equipAppliedStatus.value = equipFilterForm.status;
  pagination.currentPage = 1;
  void loadEquipments();
}

function resetEquipFilters() {
  formRef.value?.resetFields();
  equipAppliedLine.value = "";
  equipAppliedStatus.value = "";
  pagination.currentPage = 1;
  void loadEquipments();
}

function handleSizeChange(val: number) {
  pagination.pageSize = val;
  pagination.currentPage = 1;
  void loadEquipments();
}

function handleCurrentChange(val: number) {
  pagination.currentPage = val;
  void loadEquipments();
}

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
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    equipFormSubmitting.value = false;
  }
}

const maintVisible = ref(false);
const maintLoading = ref(false);
const maintEquipNo = ref("");
const maintLogs = ref<MaintenanceLogItem[]>([]);

async function openMaintenanceLogs(row: EquipmentItem) {
  maintEquipNo.value = `${row.equipment_no}（${row.name}）`;
  maintVisible.value = true;
  maintLoading.value = true;
  maintLogs.value = [];
  try {
    const result = await getMaintenanceLogs(row.id);
    maintLogs.value = result.data;
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    maintLoading.value = false;
  }
}

function formatDateTime(value: string | null | undefined): string {
  return value ? value.replace("T", " ").slice(0, 16) : "—";
}

async function handleDeleteEquip(row: EquipmentItem) {
  try {
    await ElMessageBox.confirm(
      `确认删除设备 ${row.equipment_no}（${row.name}）？删除后不可恢复。`,
      "删除设备",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" }
    );
  } catch {
    return;
  }
  try {
    await deleteEquipment(row.id);
    ElMessage.success("已删除");
    await loadEquipments(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

onMounted(() => {
  void loadEquipments();
});
</script>

<template>
  <div class="mes-page">
    <el-form
      ref="formRef"
      :inline="true"
      :model="equipFilterForm"
      class="search-form bg-bg_color w-full overflow-auto pl-8 pt-3"
      @submit.prevent="applyEquipFilters"
    >
      <el-form-item label="产线" prop="production_line">
        <el-input
          v-model="equipFilterForm.production_line"
          placeholder="请输入产线"
          clearable
          class="w-42.5!"
        />
      </el-form-item>
      <el-form-item label="状态" prop="status">
        <el-select
          v-model="equipFilterForm.status"
          placeholder="全部状态"
          clearable
          class="w-42.5!"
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
          type="primary"
          :icon="useRenderIcon(Search)"
          :loading="equipLoading"
          @click="applyEquipFilters"
        >
          搜索
        </el-button>
        <el-button :icon="useRenderIcon(Restart)" @click="resetEquipFilters">
          重置
        </el-button>
      </el-form-item>
    </el-form>

    <PureTableBar :columns="columns" @refresh="loadEquipments">
      <template #title>
        <div>
          <p class="table-title">设备台账管理</p>
          <p class="table-desc">管理生产设备台账，支持新增、编辑、状态维护。</p>
        </div>
      </template>
      <template #buttons>
        <el-button
          v-perms="'mes:equipment:manage'"
          type="primary"
          :icon="useRenderIcon(Plus)"
          @click="openEquipCreate"
        >
          新增设备
        </el-button>
      </template>
      <template #default="{ size, dynamicColumns }">
        <pure-table
          row-key="id"
          align-whole="center"
          table-layout="auto"
          :loading="equipLoading"
          :size="size"
          adaptive
          :adaptiveConfig="{ offsetBottom: 108 }"
          :data="equipments"
          :columns="dynamicColumns"
          :pagination="{ ...pagination, size }"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)'
          }"
          @page-size-change="handleSizeChange"
          @page-current-change="handleCurrentChange"
        >
          <template #equipment_no="{ row }">
            <span class="order-no">{{ row.equipment_no }}</span>
          </template>
          <template #status="{ row }">
            <el-tag
              size="small"
              :type="equipmentStatusTagTypes[row.status as EquipmentStatus]"
            >
              {{ equipmentStatusLabels[row.status as EquipmentStatus] }}
            </el-tag>
          </template>
          <template #operation="{ row }">
            <el-button
              v-perms="'mes:equipment:manage'"
              link
              type="primary"
              :size="size"
              @click="openEquipEdit(row)"
            >
              编辑
            </el-button>
            <el-button
              link
              type="info"
              :size="size"
              @click="openMaintenanceLogs(row)"
            >
              维护记录
            </el-button>
            <el-button
              v-perms="'mes:equipment:manage'"
              link
              type="danger"
              :size="size"
              @click="handleDeleteEquip(row)"
            >
              删除
            </el-button>
          </template>
          <template #empty>
            <el-empty
              :description="equipHasFilters ? '没有匹配的设备' : '还没有设备'"
            >
              <el-button
                v-if="!equipHasFilters"
                v-perms="'mes:equipment:manage'"
                type="primary"
                plain
                @click="openEquipCreate"
              >
                新增第一台设备
              </el-button>
            </el-empty>
          </template>
        </pure-table>
      </template>
    </PureTableBar>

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

    <!-- ── 维护记录弹窗 ── -->
    <el-dialog v-model="maintVisible" title="设备维护记录" width="640px">
      <p class="maint-title">{{ maintEquipNo }}</p>
      <el-table v-loading="maintLoading" :data="maintLogs" size="small">
        <el-table-column label="维护开始">
          <template #default="{ row }">
            {{ formatDateTime(row.start_time) }}
          </template>
        </el-table-column>
        <el-table-column label="维护结束">
          <template #default="{ row }">
            <el-tag v-if="!row.end_time" size="small" type="warning">
              维护中
            </el-tag>
            <template v-else>{{ formatDateTime(row.end_time) }}</template>
          </template>
        </el-table-column>
        <el-table-column label="维护原因">
          <template #default="{ row }">{{ row.reason || "—" }}</template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无维护记录" :image-size="64" />
        </template>
      </el-table>
    </el-dialog>
  </div>
</template>

<style lang="scss" scoped>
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

.order-no {
  font-family: var(--el-font-family-mono, monospace);
  font-size: 13px;
}

.maint-title {
  margin: 0 0 12px;
  font-family: var(--el-font-family-mono, monospace);
  font-size: 13px;
  font-weight: 600;
}
</style>
