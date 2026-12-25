import type { LocationQueryRaw, Router } from "vue-router";

export const projectViews = ["overview", "materials", "requirements", "list", "board", "wbs", "gantt", "calendar", "milestones", "progress", "collaboration", "settings"];

export function projectSection(view: string) {
  if (["list", "board", "wbs"].includes(view)) return "list";
  return view === "calendar" ? "gantt" : view;
}

export function projectLocation(router: Router, id: string, view: string, query: LocationQueryRaw = {}) {
  // 仅有本人任务权限的成员以及尚未同步菜单的租户沿用原入口。
  if (router.hasRoute("MiniProjectSpace") && router.hasRoute("MiniProject")) {
    return { name: "MiniProjectSpace", params: { project_id: id }, query: { ...query, project_id: undefined, view } };
  }
  return { name: "MiniTask", query: { ...query, project_id: id, view } };
}
