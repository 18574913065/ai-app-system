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
      component: () => import("@/views/mes/workorders.vue"),
      meta: {
        title: "生产工单",
        icon: "ep/tickets",
        roles: ["admin", "common"],
        keepAlive: false
      }
    },
    {
      path: "/mes/equipments",
      name: "MesEquipments",
      component: () => import("@/views/mes/equipments.vue"),
      meta: {
        title: "设备台账",
        icon: "ep/cpu",
        roles: ["admin", "common"],
        keepAlive: false
      }
    },
    {
      path: "/mes/reports",
      name: "MesReports",
      component: () => import("@/views/mes/reports.vue"),
      meta: {
        title: "生产报工",
        icon: "ep/edit-pen",
        roles: ["admin", "common"],
        keepAlive: false
      }
    }
  ]
} satisfies RouteConfigsTable;
