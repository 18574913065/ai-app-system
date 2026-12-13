const Layout = () => import("@/layout/index.vue");

export default {
  path: "/mes",
  name: "Mes",
  component: Layout,
  redirect: "/mes/workorders",
  meta: {
    icon: "ep/tickets",
    title: "生产管理",
    rank: 2
  },
  children: [
    {
      path: "/mes/workorders",
      name: "MesWorkOrders",
      component: () => import("@/views/mes/index.vue"),
      meta: {
        title: "MES 工单",
        icon: "ep/tickets",
        roles: ["admin", "common"],
        keepAlive: false
      }
    }
  ]
} satisfies RouteConfigsTable;
