const supervision = () => import("@plugins/edu/web/src/views/head-teacher-supervision/index.vue");

export default {
  path: "/head-teacher-supervision",
  name: "HeadTeacherSupervision",
  redirect: "/head-teacher-supervision/monitor",
  meta: {
    icon: "ri:video-on-line",
    title: "班主任监督",
    rank: 6,
    permissions: ["head_teacher_supervision:view"]
  },
  children: [
    {
      path: "/head-teacher-supervision/monitor",
      name: "HeadTeacherSupervisionMonitor",
      component: supervision,
      meta: {
        icon: "ri:dashboard-3-line",
        title: "监督看板",
        permissions: ["head_teacher_supervision:view"]
      }
    }
  ]
} satisfies RouteConfigsTable;
