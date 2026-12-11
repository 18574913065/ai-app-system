const Layout = () => import("@/layout/index.vue");

export default {
  path: "/ai",
  name: "AI",
  component: Layout,
  redirect: "/ai/chat",
  meta: {
    icon: "ep/chat-dot-round",
    title: "AI 智能体",
    rank: 1
  },
  children: [
    {
      path: "/ai/chat",
      name: "AiChat",
      component: () => import("@/views/ai/chat/index.vue"),
      meta: {
        title: "AI 工作台",
        roles: ["admin", "common"],
        keepAlive: false
      }
    }
  ]
} satisfies RouteConfigsTable;
