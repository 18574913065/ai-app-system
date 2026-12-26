import { http } from "@/utils/http";

export interface RoleItem {
  id: number;
  code: string;
  name: string;
  description: string;
  permissions: string[];
  data_scope: "all" | "own_or_assigned";
  enabled: boolean;
  user_count: number;
  created_at: string;
  updated_at: string;
}

export interface RoleQuery {
  keyword?: string;
  page?: number;
  page_size?: number;
}

export interface RolePayload {
  code?: string;
  name?: string;
  description?: string;
  permissions?: string[];
  data_scope?: "all" | "own_or_assigned";
  enabled?: boolean;
}

export interface RoleList {
  success: boolean;
  data: RoleItem[];
  total: number;
}

export interface PermissionNode {
  id: number;
  type: "directory" | "menu" | "button";
  name: string;
  code: string | null;
  children: PermissionNode[];
}

export interface UserItem {
  id: number;
  username: string;
  nickname: string;
  roles: string[];
  permissions: string[];
  is_active: boolean;
  created_at: string;
}

export interface UserQuery {
  keyword?: string;
  role?: string;
  is_active?: boolean;
  page?: number;
  page_size?: number;
}

export interface UserCreatePayload {
  username: string;
  nickname: string;
  password: string;
  roles: string[];
  is_active: boolean;
}

export interface UserUpdatePayload {
  nickname?: string;
  roles?: string[];
  is_active?: boolean;
}

export interface UserList {
  success: boolean;
  data: UserItem[];
  total: number;
}

export interface ApiResult<T> {
  success: boolean;
  data: T;
}

export const getRoles = (params: RoleQuery = {}) => {
  return http.request<RoleList>("get", "/api/ai/system/roles", { params });
};

export const getPermissionTree = () => {
  return http.request<ApiResult<PermissionNode[]>>(
    "get",
    "/api/ai/system/permissions/tree"
  );
};

export const createRole = (data: RolePayload) => {
  return http.request<ApiResult<RoleItem>>("post", "/api/ai/system/roles", {
    data
  });
};

export const updateRole = (id: number, data: RolePayload) => {
  return http.request<ApiResult<RoleItem>>(
    "patch",
    `/api/ai/system/roles/${id}`,
    { data }
  );
};

export const deleteRole = (id: number) => {
  return http.request<ApiResult<{ id: number }>>(
    "delete",
    `/api/ai/system/roles/${id}`
  );
};

export const getUsers = (params: UserQuery = {}) => {
  return http.request<UserList>("get", "/api/ai/system/users", { params });
};

export const createUser = (data: UserCreatePayload) => {
  return http.request<ApiResult<UserItem>>("post", "/api/ai/system/users", {
    data
  });
};

export const updateUser = (id: number, data: UserUpdatePayload) => {
  return http.request<ApiResult<UserItem>>(
    "patch",
    `/api/ai/system/users/${id}`,
    { data }
  );
};

export const resetUserPassword = (id: number, data: { password: string }) => {
  return http.request<ApiResult<{ id: number }>>(
    "post",
    `/api/ai/system/users/${id}/reset-password`,
    { data }
  );
};

export const deleteUser = (id: number) => {
  return http.request<ApiResult<{ id: number }>>(
    "delete",
    `/api/ai/system/users/${id}`
  );
};
