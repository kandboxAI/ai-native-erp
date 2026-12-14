import { useRouter } from "vue-router";
import { useMultiTagsStoreHook } from "@/store/modules/multiTags";

const MAIN_PATH = "/education/teaching-quality-evaluation";

/** 复用已授权的业务路由，任务 ID 进入查询与标签身份，分别缓存详情。 */
export function useQualityNavigation() {
  const router = useRouter();
  const sourcePath = router.currentRoute.value.fullPath;
  async function open(
    view: "tasks" | "overview" | "config",
    task?: { id: string; title: string }
  ) {
    if (router.currentRoute.value.fullPath !== sourcePath) return;
    const target = router
      .getRoutes()
      .find(
        item =>
          item.meta.menuGroup === "EduTeachingQualityEvaluation" &&
          item.meta.menuView === view
      );
    if (!target) throw new Error("当前账号没有该功能的菜单入口，请联系管理员");
    const query = task ? { task_id: task.id } : {};
    const failure = await router.push({ path: target.path, query });
    if (
      failure ||
      router.currentRoute.value.path !== target.path ||
      (task && router.currentRoute.value.query.task_id !== task.id)
    )
      return;
    const tag = {
      path: target.path,
      name: target.name,
      query,
      meta: {
        title: task
          ? `${task.title} · 评估详情`
          : view === "config"
            ? "评估指标配置"
            : "评估任务管理",
        activePath: MAIN_PATH,
        showLink: true
      }
    };
    const tags = useMultiTagsStoreHook();
    const existing = tags.multiTags.some(
      item =>
        item.path === target.path &&
        (item.query?.task_id || "") === (task?.id || "")
    );
    if (existing)
      tags.handleTags(
        "equal",
        tags.multiTags.map(item =>
          item.path === target.path &&
          (item.query?.task_id || "") === (task?.id || "")
            ? tag
            : item
        )
      );
    else tags.handleTags("push", tag);
  }
  return {
    openTaskEvaluation: (task: { id: string; title: string }) =>
      open("overview", task),
    openQualityTasks: () => open("tasks"),
    openQualityConfig: () => open("config")
  };
}
