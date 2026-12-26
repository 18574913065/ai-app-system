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
import { useUserStoreHook } from "@/store/modules/user";
import {
  createUser,
  deleteUser,
  getRoles,
  getUsers,
  resetUserPassword,
  updateUser,
  type RoleItem,
  type UserCreatePayload,
  type UserItem,
  type UserUpdatePayload
} from "@/api/system";

import Plus from "~icons/ri/add-line";
import Search from "~icons/ri/search-line";
import Restart from "~icons/ri/restart-line";

defineOptions({ name: "SystemUsers" });

const userStore = useUserStoreHook();

const users = ref<UserItem[]>([]);
const loading = ref(false);
const filterFormRef = ref<FormInstance>();
const roleOptions = ref<RoleItem[]>([]);

const pagination = reactive<PaginationProps>({
  total: 0,
  pageSize: 10,
  currentPage: 1,
  background: true,
  pageSizes: [10, 20, 50]
});

const filterForm = reactive({
  keyword: "",
  role: "",
  is_active: "" as "" | boolean
});
const appliedKeyword = ref("");
const appliedRole = ref("");
const appliedStatus = ref<"" | boolean>("");

function readableError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "操作失败，请稍后重试";
}

function roleName(code: string): string {
  return roleOptions.value.find(item => item.code === code)?.name ?? code;
}

async function loadRoleOptions() {
  try {
    const result = await getRoles({ page: 1, page_size: 100 });
    roleOptions.value = result.data;
  } catch {
    roleOptions.value = [];
  }
}

async function loadUsers(silent = false) {
  if (!silent) loading.value = true;
  try {
    const result = await getUsers({
      keyword: appliedKeyword.value || undefined,
      role: appliedRole.value || undefined,
      is_active: appliedStatus.value === "" ? undefined : appliedStatus.value,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    users.value = result.data;
    pagination.total = result.total;
    if (
      users.value.length === 0 &&
      pagination.total > 0 &&
      pagination.currentPage > 1
    ) {
      pagination.currentPage = Math.max(
        1,
        Math.ceil(pagination.total / pagination.pageSize)
      );
      return loadUsers(silent);
    }
  } catch (error) {
    if (!silent) ElMessage.error(readableError(error));
  } finally {
    if (!silent) loading.value = false;
  }
}

function applyFilters() {
  appliedKeyword.value = filterForm.keyword.trim();
  appliedRole.value = filterForm.role;
  appliedStatus.value = filterForm.is_active;
  pagination.currentPage = 1;
  void loadUsers();
}

function resetFilters() {
  filterFormRef.value?.resetFields();
  appliedKeyword.value = "";
  appliedRole.value = "";
  appliedStatus.value = "";
  pagination.currentPage = 1;
  void loadUsers();
}

function handleSizeChange(val: number) {
  pagination.pageSize = val;
  pagination.currentPage = 1;
  void loadUsers();
}

function handleCurrentChange(val: number) {
  pagination.currentPage = val;
  void loadUsers();
}

const hasFilters = computed(() =>
  Boolean(
    appliedKeyword.value || appliedRole.value || appliedStatus.value !== ""
  )
);

function isSelf(row: UserItem): boolean {
  return row.username === userStore.username;
}

const columns: TableColumnList = [
  { label: "用户名", prop: "username", slot: "username" },
  { label: "昵称", prop: "nickname" },
  { label: "角色", prop: "roles", slot: "roles" },
  { label: "状态", prop: "is_active", slot: "status" },
  {
    label: "创建时间",
    prop: "created_at",
    formatter: row =>
      row.created_at ? dayjs(row.created_at).format("YYYY-MM-DD HH:mm") : "—"
  },
  { label: "操作", fixed: "right", width: 200, slot: "operation" }
];

const dialogVisible = ref(false);
const userFormRef = ref<FormInstance>();
const formSubmitting = ref(false);
const editingId = ref<number | null>(null);
const userForm = reactive({
  username: "",
  nickname: "",
  password: "",
  roles: [] as string[],
  is_active: true
});
const isEditing = computed(() => editingId.value !== null);
const editingIsSelf = computed(() => userForm.username === userStore.username);
const userRules = computed<FormRules>(() => ({
  username: [
    { required: true, message: "请输入用户名", trigger: "blur" },
    {
      pattern: /^[A-Za-z][A-Za-z0-9_]{2,49}$/,
      message: "以字母开头，3-50 位字母、数字或下划线",
      trigger: "blur"
    }
  ],
  nickname: [{ required: true, message: "请输入昵称", trigger: "blur" }],
  ...(isEditing.value
    ? {}
    : {
        password: [
          { required: true, message: "请输入初始密码", trigger: "blur" },
          {
            min: 8,
            max: 128,
            message: "密码长度为 8-128 位",
            trigger: "blur"
          }
        ]
      })
}));

function resetUserForm() {
  userForm.username = "";
  userForm.nickname = "";
  userForm.password = "";
  userForm.roles = [];
  userForm.is_active = true;
}

async function openCreate() {
  editingId.value = null;
  resetUserForm();
  dialogVisible.value = true;
  await nextTick();
  userFormRef.value?.clearValidate();
}

async function openEdit(row: UserItem) {
  editingId.value = row.id;
  userForm.username = row.username;
  userForm.nickname = row.nickname;
  userForm.password = "";
  userForm.roles = [...row.roles];
  userForm.is_active = row.is_active;
  dialogVisible.value = true;
  await nextTick();
  userFormRef.value?.clearValidate();
}

async function submitUserForm() {
  if (!userFormRef.value) return;
  try {
    await userFormRef.value.validate();
  } catch {
    return;
  }
  formSubmitting.value = true;
  try {
    if (editingId.value) {
      const payload: UserUpdatePayload = {
        nickname: userForm.nickname.trim(),
        roles: userForm.roles,
        is_active: userForm.is_active
      };
      await updateUser(editingId.value, payload);
      ElMessage.success("已保存，权限变更需相关用户重新登录后生效");
    } else {
      const payload: UserCreatePayload = {
        username: userForm.username.trim(),
        nickname: userForm.nickname.trim(),
        password: userForm.password,
        roles: userForm.roles,
        is_active: userForm.is_active
      };
      await createUser(payload);
      ElMessage.success("已创建用户");
    }
    dialogVisible.value = false;
    await loadUsers(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    formSubmitting.value = false;
  }
}

const resetVisible = ref(false);
const resetFormRef = ref<FormInstance>();
const resetSubmitting = ref(false);
const resetTarget = ref<UserItem | null>(null);
const resetForm = reactive({ password: "", confirm: "" });
const resetRules: FormRules = {
  password: [
    { required: true, message: "请输入新密码", trigger: "blur" },
    { min: 8, max: 128, message: "密码长度为 8-128 位", trigger: "blur" }
  ],
  confirm: [
    { required: true, message: "请再次输入新密码", trigger: "blur" },
    {
      validator: (_rule, value, callback) => {
        if (value !== resetForm.password) {
          callback(new Error("两次输入的密码不一致"));
        } else {
          callback();
        }
      },
      trigger: "blur"
    }
  ]
};

async function openResetPassword(row: UserItem) {
  resetTarget.value = row;
  resetForm.password = "";
  resetForm.confirm = "";
  resetVisible.value = true;
  await nextTick();
  resetFormRef.value?.clearValidate();
}

async function submitResetPassword() {
  if (!resetFormRef.value || !resetTarget.value) return;
  try {
    await resetFormRef.value.validate();
  } catch {
    return;
  }
  resetSubmitting.value = true;
  try {
    await resetUserPassword(resetTarget.value.id, {
      password: resetForm.password
    });
    ElMessage.success("密码已重置");
    resetVisible.value = false;
  } catch (error) {
    ElMessage.error(readableError(error));
  } finally {
    resetSubmitting.value = false;
  }
}

async function handleDeleteUser(row: UserItem) {
  try {
    await ElMessageBox.confirm(
      `确认删除用户 ${row.username}（${row.nickname}）？删除后该用户的关联数据将一并清理，且不可恢复。`,
      "删除用户",
      { type: "warning", confirmButtonText: "删除", cancelButtonText: "取消" }
    );
  } catch {
    return;
  }
  try {
    await deleteUser(row.id);
    ElMessage.success("已删除");
    await loadUsers(true);
  } catch (error) {
    ElMessage.error(readableError(error));
  }
}

onMounted(() => {
  void loadRoleOptions();
  void loadUsers();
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
          placeholder="用户名 / 昵称"
          clearable
          class="w-42.5!"
          @keyup.enter="applyFilters"
        />
      </el-form-item>
      <el-form-item label="角色" prop="role">
        <el-select
          v-model="filterForm.role"
          placeholder="全部角色"
          clearable
          class="w-42.5!"
        >
          <el-option
            v-for="item in roleOptions"
            :key="item.code"
            :label="item.name"
            :value="item.code"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="状态" prop="is_active">
        <el-select
          v-model="filterForm.is_active"
          placeholder="全部状态"
          clearable
          class="w-42.5!"
        >
          <el-option label="启用" :value="true" />
          <el-option label="禁用" :value="false" />
        </el-select>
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

    <PureTableBar :columns="columns" @refresh="loadUsers">
      <template #title>
        <div>
          <p class="table-title">用户管理</p>
          <p class="table-desc">管理登录账号、角色分配与启用状态。</p>
        </div>
      </template>
      <template #buttons>
        <el-button
          v-perms="'system:user:manage'"
          type="primary"
          :icon="useRenderIcon(Plus)"
          @click="openCreate"
        >
          新增用户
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
          :data="users"
          :columns="dynamicColumns"
          :pagination="{ ...pagination, size }"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)'
          }"
          @page-size-change="handleSizeChange"
          @page-current-change="handleCurrentChange"
        >
          <template #username="{ row }">
            <span class="order-no">{{ row.username }}</span>
          </template>
          <template #roles="{ row }">
            <el-space wrap size="small">
              <el-tag
                v-for="code in row.roles"
                :key="code"
                size="small"
                effect="plain"
              >
                {{ roleName(code) }}
              </el-tag>
            </el-space>
          </template>
          <template #status="{ row }">
            <el-tag size="small" :type="row.is_active ? 'success' : 'info'">
              {{ row.is_active ? "启用" : "禁用" }}
            </el-tag>
          </template>
          <template #operation="{ row }">
            <el-button
              v-perms="'system:user:manage'"
              link
              type="primary"
              :size="size"
              @click="openEdit(row)"
            >
              编辑
            </el-button>
            <el-button
              v-perms="'system:user:manage'"
              link
              type="primary"
              :size="size"
              @click="openResetPassword(row)"
            >
              重置密码
            </el-button>
            <el-button
              v-perms="'system:user:manage'"
              link
              type="danger"
              :size="size"
              :disabled="isSelf(row)"
              @click="handleDeleteUser(row)"
            >
              删除
            </el-button>
          </template>
          <template #empty>
            <el-empty
              :description="hasFilters ? '没有匹配的用户' : '还没有用户'"
            />
          </template>
        </pure-table>
      </template>
    </PureTableBar>

    <el-dialog
      v-model="dialogVisible"
      :title="isEditing ? '编辑用户' : '新增用户'"
      width="480px"
    >
      <el-form
        ref="userFormRef"
        :model="userForm"
        :rules="userRules"
        label-width="80px"
      >
        <el-form-item label="用户名" prop="username">
          <el-input
            v-model="userForm.username"
            :disabled="isEditing"
            placeholder="3-50 位字母、数字或下划线"
          />
        </el-form-item>
        <el-form-item label="昵称" prop="nickname">
          <el-input v-model="userForm.nickname" placeholder="如 张三" />
        </el-form-item>
        <el-form-item v-if="!isEditing" label="初始密码" prop="password">
          <el-input
            v-model="userForm.password"
            type="password"
            show-password
            placeholder="至少 8 位"
          />
        </el-form-item>
        <el-form-item label="角色" prop="roles">
          <el-select
            v-model="userForm.roles"
            multiple
            placeholder="选择角色"
            class="w-full!"
          >
            <el-option
              v-for="item in roleOptions"
              :key="item.code"
              :label="item.name"
              :value="item.code"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-switch
            v-model="userForm.is_active"
            :disabled="editingIsSelf"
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
          @click="submitUserForm"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resetVisible" title="重置密码" width="420px">
      <p v-if="resetTarget" class="dialog-hint">
        账号：{{ resetTarget.username }}（{{ resetTarget.nickname }}）
      </p>
      <el-form
        ref="resetFormRef"
        :model="resetForm"
        :rules="resetRules"
        label-width="90px"
      >
        <el-form-item label="新密码" prop="password">
          <el-input
            v-model="resetForm.password"
            type="password"
            show-password
            placeholder="至少 8 位"
          />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirm">
          <el-input
            v-model="resetForm.confirm"
            type="password"
            show-password
            placeholder="再次输入新密码"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="resetSubmitting" @click="resetVisible = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="resetSubmitting"
          @click="submitResetPassword"
        >
          确定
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

.dialog-hint {
  margin: 0 0 16px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
</style>
