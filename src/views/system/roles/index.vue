<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import {
  ElMessage,
  ElMessageBox,
  type FormInstance,
  type FormRules
} from "element-plus";
import dayjs from "dayjs";
import type { PaginationProps } from "@pureadmin/table";
import { PureTableBar } from "@/components/RePureTableBar";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createRole,
  deleteRole,
  getPermissionTree,
  getRoles,
  updateRole,
  type PermissionNode,
  type RoleItem,
  type RolePayload
} from "@/api/system";

import Plus from "~icons/ri/add-line";
import Search from "~icons/ri/search-line";
import Restart from "~icons/ri/restart-line";

defineOptions({ name: "SystemRoles" });

const ALL_PERMISSION = "*:*:*";

interface PermissionMeta {
  id: number;
  name: string;
  type: PermissionNode["type"];
  depth: number;
}

interface TreeInstance {
  setChecked: (key: number, checked: boolean, deep: boolean) => void;
  setCheckedKeys: (keys: number[]) => void;
  getCheckedKeys: (leafOnly?: boolean) => number[];
  getHalfCheckedKeys: () => number[];
}

const permissionTree = ref<PermissionNode[]>([]);
const permissionTreeRef = ref<TreeInstance>();
const permissionIndex = computed(() => {
  const byCode = new Map<string, PermissionMeta>();
  const codeById = new Map<number, string>();
  const walk = (nodes: PermissionNode[], depth: number) => {
    for (const node of nodes) {
      if (node.code) {
        byCode.set(node.code, {
          id: node.id,
          name: node.name,
          type: node.type,
          depth
        });
        codeById.set(node.id, node.code);
      }
      walk(node.children ?? [], depth + 1);
    }
  };
  walk(permissionTree.value, 0);
  return { byCode, codeById };
});

const roles = ref<RoleItem[]>([]);
const loading = ref(false);
const filterFormRef = ref<FormInstance>();

const pagination = reactive<PaginationProps>({
  total: 0,
  pageSize: 10,
  currentPage: 1,
  background: true,
  pageSizes: [10, 20, 50]
});

const filterForm = reactive({ keyword: "" });
const appliedKeyword = ref("");

function readableError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "操作失败，请稍后重试";
}

async function loadRoles(silent = false) {
  if (!silent) loading.value = true;
  try {
    const result = await getRoles({
      keyword: appliedKeyword.value || undefined,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    roles.value = result.data;
    pagination.total = result.total;
    if (
      roles.value.length === 0 &&
      pagination.total > 0 &&
      pagination.currentPage > 1
    ) {
      pagination.currentPage = Math.max(
        1,
        Math.ceil(pagination.total / pagination.pageSize)
      );
      return loadRoles(silent);
    }
  } catch (error) {
    if (!silent) ElMessage.error(readableError(error));
  } finally {
    if (!silent) loading.value = false;
  }
}

async function loadPermissionTree() {
  try {
    const result = await getPermissionTree();
    permissionTree.value = result.data;
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

function applyFilters() {
  appliedKeyword.value = filterForm.keyword.trim();
  pagination.currentPage = 1;
  void loadRoles();
}

function resetFilters() {
  filterFormRef.value?.resetFields();
  appliedKeyword.value = "";
  pagination.currentPage = 1;
  void loadRoles();
}

function handleSizeChange(val: number) {
  pagination.pageSize = val;
  pagination.currentPage = 1;
  void loadRoles();
}

function handleCurrentChange(val: number) {
  pagination.currentPage = val;
  void loadRoles();
}

const hasFilters = computed(() => Boolean(appliedKeyword.value));

const rolePermissionSummary = computed(() => {
  const { byCode } = permissionIndex.value;
  const summary = new Map<
    number,
    {
      all: boolean;
      menus: { code: string; name: string }[];
      buttons: { code: string; name: string }[];
    }
  >();
  for (const row of roles.value) {
    const menus: { code: string; name: string }[] = [];
    const buttons: { code: string; name: string }[] = [];
    for (const code of row.permissions) {
      if (code === ALL_PERMISSION) continue;
      const meta = byCode.get(code);
      const item = { code, name: meta?.name ?? code };
      if (meta?.type === "button") buttons.push(item);
      else menus.push(item);
    }
    summary.set(row.id, {
      all: row.permissions.includes(ALL_PERMISSION),
      menus,
      buttons
    });
  }
  return summary;
});

function permissionSummaryOf(row: RoleItem) {
  return rolePermissionSummary.value.get(row.id);
}

const columns: TableColumnList = [
  { label: "角色编码", prop: "code", slot: "code" },
  { label: "角色名称", prop: "name" },
  {
    label: "描述",
    prop: "description",
    formatter: row => row.description || "—"
  },
  { label: "权限", prop: "permissions", slot: "permissions" },
  { label: "数据范围", prop: "data_scope", slot: "data_scope" },
  { label: "状态", prop: "enabled", slot: "enabled" },
  {
    label: "创建时间",
    prop: "created_at",
    formatter: row =>
      row.created_at ? dayjs(row.created_at).format("YYYY-MM-DD HH:mm") : "—"
  },
  { label: "操作", fixed: "right", width: 140, slot: "operation" }
];

const dialogVisible = ref(false);
const roleFormRef = ref<FormInstance>();
const formSubmitting = ref(false);
const editingId = ref<number | null>(null);
const editingCode = ref("");
const roleForm = reactive({
  code: "",
  name: "",
  description: "",
  permissions: [] as string[],
  data_scope: "own_or_assigned" as "all" | "own_or_assigned",
  enabled: true
});
const roleRules: FormRules = {
  code: [
    { required: true, message: "请输入角色编码", trigger: "blur" },
    {
      pattern: /^[a-z][a-z0-9_-]{1,31}$/,
      message: "小写字母开头，仅含小写字母、数字、下划线或短横线",
      trigger: "blur"
    }
  ],
  name: [{ required: true, message: "请输入角色名称", trigger: "blur" }]
};
const isEditing = computed(() => editingId.value !== null);
const isAdminRole = computed(() => editingCode.value === "admin");

function resetRoleForm() {
  roleForm.code = "";
  roleForm.name = "";
  roleForm.description = "";
  roleForm.permissions = [];
  roleForm.data_scope = "own_or_assigned";
  roleForm.enabled = true;
}

const pendingPermissionCodes = ref<string[]>([]);

function applyPermissionChecks(codes: string[]) {
  const tree = permissionTreeRef.value;
  if (!tree) return;
  tree.setCheckedKeys([]);
  const { byCode } = permissionIndex.value;
  codes
    .map(code => byCode.get(code))
    .filter((meta): meta is PermissionMeta => Boolean(meta))
    .sort((a, b) => a.depth - b.depth)
    .forEach(meta => tree.setChecked(meta.id, true, false));
}

function handleDialogOpened() {
  if (!isAdminRole.value) applyPermissionChecks(pendingPermissionCodes.value);
}

function collectPermissionCodes(): string[] {
  const tree = permissionTreeRef.value;
  if (!tree) return roleForm.permissions;
  const { codeById } = permissionIndex.value;
  const codes = new Set<string>();
  for (const key of [
    ...tree.getCheckedKeys(false),
    ...tree.getHalfCheckedKeys()
  ]) {
    const code = codeById.get(Number(key));
    if (code) codes.add(code);
  }
  return [...codes];
}

async function openCreate() {
  editingId.value = null;
  editingCode.value = "";
  resetRoleForm();
  pendingPermissionCodes.value = [];
  dialogVisible.value = true;
  await nextTick();
  roleFormRef.value?.clearValidate();
}

async function openEdit(row: RoleItem) {
  editingId.value = row.id;
  editingCode.value = row.code;
  roleForm.code = row.code;
  roleForm.name = row.name;
  roleForm.description = row.description;
  roleForm.permissions = [...row.permissions];
  roleForm.data_scope = row.data_scope;
  roleForm.enabled = row.enabled;
  pendingPermissionCodes.value = [...row.permissions];
  dialogVisible.value = true;
  await nextTick();
  roleFormRef.value?.clearValidate();
}

async function submitRoleForm() {
  if (!roleFormRef.value) return;
  try {
    await roleFormRef.value.validate();
  } catch {
    return;
  }
  if (!isAdminRole.value && permissionTree.value.length) {
    roleForm.permissions = collectPermissionCodes();
  }
  formSubmitting.value = true;
  const payload: RolePayload = {
    name: roleForm.name.trim(),
    description: roleForm.description.trim(),
    permissions: roleForm.permissions,
    data_scope: roleForm.data_scope,
    enabled: roleForm.enabled
  };
  try {
    if (editingId.value) {
      await updateRole(editingId.value, payload);
      ElMessage.success("已保存，权限变更需相关用户重新登录后生效");
    } else {
      await createRole({ ...payload, code: roleForm.code.trim() });
      ElMessage.success("已创建角色");
    }
    dialogVisible.value = false;
    await loadRoles(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    formSubmitting.value = false;
  }
}

async function handleDeleteRole(row: RoleItem) {
  try {
    await ElMessageBox.confirm(
      `确认删除角色 ${row.name}（${row.code}）？删除后不可恢复。`,
      "删除角色",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" }
    );
  } catch {
    return;
  }
  try {
    await deleteRole(row.id);
    ElMessage.success("已删除");
    await loadRoles(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

onMounted(() => {
  void loadPermissionTree();
  void loadRoles();
});
</script>

<template>
  <div class="system-page">
    <el-form
      ref="filterFormRef"
      :inline="true"
      :model="filterForm"
      class="search-form bg-bg_color w-full overflow-auto pl-8 pt-3"
      @submit.prevent="applyFilters"
    >
      <el-form-item label="关键词" prop="keyword">
        <el-input
          v-model="filterForm.keyword"
          placeholder="角色编码 / 名称"
          clearable
          class="w-42.5!"
          @keyup.enter="applyFilters"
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

    <PureTableBar :columns="columns" @refresh="loadRoles">
      <template #title>
        <div>
          <p class="table-title">角色管理</p>
          <p class="table-desc">
            管理角色及其功能权限，内置角色不可删除或禁用。
          </p>
        </div>
      </template>
      <template #buttons>
        <el-button
          v-perms="'system:role:manage'"
          type="primary"
          :icon="useRenderIcon(Plus)"
          @click="openCreate"
        >
          新增角色
        </el-button>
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
          :data="roles"
          :columns="dynamicColumns"
          :pagination="{ ...pagination, size }"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)'
          }"
          @page-size-change="handleSizeChange"
          @page-current-change="handleCurrentChange"
        >
          <template #code="{ row }">
            <span class="order-no">{{ row.code }}</span>
          </template>
          <template #permissions="{ row }">
            <div v-if="permissionSummaryOf(row)?.all">
              <el-tag size="small" effect="plain">全部权限</el-tag>
            </div>
            <div
              v-else-if="
                permissionSummaryOf(row)?.menus.length ||
                permissionSummaryOf(row)?.buttons.length
              "
              class="permission-summary"
            >
              <div
                v-if="permissionSummaryOf(row)?.menus.length"
                class="permission-line"
              >
                <span class="permission-line__label">页面</span>
                <el-space wrap size="small">
                  <el-tag
                    v-for="item in permissionSummaryOf(row)?.menus"
                    :key="item.code"
                    size="small"
                    effect="plain"
                  >
                    {{ item.name }}
                  </el-tag>
                </el-space>
              </div>
              <div
                v-if="permissionSummaryOf(row)?.buttons.length"
                class="permission-line"
              >
                <span class="permission-line__label">操作</span>
                <el-space wrap size="small">
                  <el-tag
                    v-for="item in permissionSummaryOf(row)?.buttons"
                    :key="item.code"
                    size="small"
                    type="info"
                    effect="plain"
                  >
                    {{ item.name }}
                  </el-tag>
                </el-space>
              </div>
            </div>
            <span v-else>—</span>
          </template>
          <template #data_scope="{ row }">
            <el-tag size="small" effect="plain">
              {{ row.data_scope === "all" ? "全部数据" : "本人/被指派" }}
            </el-tag>
          </template>
          <template #enabled="{ row }">
            <el-tag size="small" :type="row.enabled ? 'success' : 'info'">
              {{ row.enabled ? "启用" : "禁用" }}
            </el-tag>
          </template>
          <template #operation="{ row }">
            <el-button
              v-perms="'system:role:manage'"
              link
              type="primary"
              :size="size"
              @click="openEdit(row)"
            >
              编辑
            </el-button>
            <el-button
              v-if="row.code !== 'admin'"
              v-perms="'system:role:manage'"
              link
              type="danger"
              :size="size"
              @click="handleDeleteRole(row)"
            >
              删除
            </el-button>
          </template>
          <template #empty>
            <el-empty
              :description="hasFilters ? '没有匹配的角色' : '还没有角色'"
            />
          </template>
        </pure-table>
      </template>
    </PureTableBar>

    <el-dialog
      v-model="dialogVisible"
      :title="isEditing ? '编辑角色' : '新增角色'"
      width="520px"
      @opened="handleDialogOpened"
    >
      <el-form
        ref="roleFormRef"
        :model="roleForm"
        :rules="roleRules"
        label-width="80px"
      >
        <el-form-item label="角色编码" prop="code">
          <el-input
            v-model="roleForm.code"
            :disabled="isEditing"
            placeholder="如 operator"
          />
        </el-form-item>
        <el-form-item label="角色名称" prop="name">
          <el-input v-model="roleForm.name" placeholder="如 操作员" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input
            v-model="roleForm.description"
            type="textarea"
            :rows="2"
            placeholder="角色用途说明"
          />
        </el-form-item>
        <el-form-item label="权限">
          <div v-if="isAdminRole" class="permission-tip">
            内置管理员角色拥有全部权限
          </div>
          <div v-else class="permission-tree">
            <el-tree
              ref="permissionTreeRef"
              :data="permissionTree"
              node-key="id"
              show-checkbox
              default-expand-all
              :expand-on-click-node="false"
              :props="{ label: 'name', children: 'children' }"
            >
              <template #default="{ data }">
                <span class="permission-node">
                  <span>{{ data.name }}</span>
                  <span v-if="data.code" class="permission-node__code">
                    {{ data.code }}
                  </span>
                </span>
              </template>
            </el-tree>
          </div>
        </el-form-item>
        <el-form-item label="数据范围">
          <el-select
            v-model="roleForm.data_scope"
            :disabled="isAdminRole"
            class="w-full!"
          >
            <el-option label="全部数据" value="all" />
            <el-option label="本人创建或被指派" value="own_or_assigned" />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-switch
            v-model="roleForm.enabled"
            :disabled="isAdminRole"
            active-text="启用"
            inactive-text="禁用"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="formSubmitting" @click="dialogVisible = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="formSubmitting"
          @click="submitRoleForm"
        >
          保存
        </el-button>
      </template>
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

.permission-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
  text-align: left;
}

.permission-line {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}

.permission-line__label {
  flex: none;
  font-size: 12px;
  line-height: 24px;
  color: var(--el-text-color-secondary);
}

.permission-tip {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.permission-tree {
  width: 100%;
  max-height: 280px;
  padding: 8px;
  overflow: auto;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
}

.permission-node {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

.permission-node__code {
  font-family: var(--el-font-family-mono, monospace);
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
