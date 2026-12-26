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
        icon: "ep/chat-line-round",
        auths: ["ai:chat:use"],
        keepAlive: false
      }
    },
    {
      path: "/ai/knowledge",
      name: "AiKnowledge",
      component: () => import("@/views/ai/knowledge/index.vue"),
      meta: {
        title: "知识库管理",
        icon: "ep/reading",
        auths: ["ai:knowledge:view"],
        keepAlive: false
      }
    }
  ]
} satisfies RouteConfigsTable;
