export default {
  path: "/knowledge",
  name: "KnowledgeManagement",
  component: () => import("@/layout/index.vue"),
  meta: { title: "知识管理", icon: "ri:book-open-line", rank: 65 },
  children: [
    {
      path: "/knowledge/connections",
      name: "KnowledgeConnections",
      component: () =>
        import("@plugins/knowledge/web/src/views/knowledge/connections.vue"),
      meta: {
        title: "知识库引擎",
        permissions: ["knowledge:connection:manage"],
      },
    },
    {
      path: "/knowledge/authorization",
      name: "KnowledgeAuthorization",
      component: () =>
        import("@plugins/knowledge/web/src/views/knowledge/authorization.vue"),
      meta: {
        title: "知识库文档",
        icon: "ri/file-paper-2-line",
        permissions: ["knowledge:read", "knowledge:contribute", "knowledge:authorization:manage"],
      },
    },
  ],
} satisfies RouteConfigsTable;
