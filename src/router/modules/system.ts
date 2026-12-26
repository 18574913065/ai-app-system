const Layout = () => import("@/layout/index.vue");

export default {
  path: "/system",
  name: "System",
  component: Layout,
  redirect: "/system/roles",
  meta: {
    icon: "ep/setting",
    title: "系统管理",
    rank: 3
  },
  children: [
    {
      path: "/system/roles",
      name: "SystemRoles",
      component: () => import("@/views/system/roles/index.vue"),
      meta: {
        title: "角色管理",
        icon: "ep/avatar",
        roles: ["admin"],
        auths: ["system:role:view"],
        keepAlive: false
      }
    },
    {
      path: "/system/users",
      name: "SystemUsers",
      component: () => import("@/views/system/users/index.vue"),
      meta: {
        title: "用户管理",
        icon: "ep/user",
        roles: ["admin"],
        auths: ["system:user:view"],
        keepAlive: false
      }
    }
  ]
} satisfies RouteConfigsTable;
