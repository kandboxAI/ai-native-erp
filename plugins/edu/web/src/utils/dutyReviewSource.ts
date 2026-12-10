import { onMounted, watch } from "vue";
import { useRoute } from "vue-router";
import type { DutyReviewTask } from "@plugins/edu/web/src/api/eduDutyReview";

const SUPPLEMENT_TYPES: Record<string, string> = {
  wake: "催促早起",
  exercise: "陪同跑操",
  reading: "带领早读",
  study: "自习课守堂",
  nap: "管理午休",
  campus_patrol: "校园安全巡查",
};
const LOG_TYPES: Record<string, string> = {
  ...SUPPLEMENT_TYPES,
  talk: "访谈",
  class_meeting: "主题班会",
  dorm_hygiene: "寝室卫生检查",
  prohibited_items: "违禁物品清查",
  safety_education: "安全教育",
  safety_inspection: "安全隐患排查",
};

/** 前端热更新时，已加载待办可能没有新版填写地址，用原地址和业务标识补齐。 */
export function reviewTaskTarget(
  task: DutyReviewTask,
  entry = false,
): string | null {
  if (entry && task.web_entry_target) return task.web_entry_target;
  if (!task.web_target) return null;
  if (!entry) return task.web_target;
  const target = new URL(task.web_target, "http://local.invalid");
  const key = task.rule_key || target.searchParams.get("rule_key") || "";
  if (SUPPLEMENT_TYPES[key]) target.pathname = "/students/tasks";
  const params = target.searchParams;
  params.set("duty_review", "1");
  params.set("open_create", "1");
  if (task.class_id) params.set("class_id", task.class_id);
  params.set("class_name", task.class_name);
  params.set("date", task.period_start);
  params.set("date_from", task.period_start);
  params.set("date_to", task.period_end);
  params.set("entry_date", task.period_start);
  params.set("entry_title", `${task.title}工作记录`);
  if (LOG_TYPES[key]) params.set("log_type", LOG_TYPES[key]);
  if (key.startsWith("hygiene_"))
    params.set("slot_key", key.slice("hygiene_".length));
  if (key) params.set("rule_key", key);
  return `${target.pathname}?${params.toString()}`;
}

/** 仅接收履职待办带入的查询条件；接口仍执行原有权限和数据范围校验。 */
export function useDutyReviewSource(
  apply: (query: Record<string, string>) => void,
  reload: () => unknown,
) {
  const route = useRoute();
  const pagePath = route.path;
  const sync = () => {
    if (route.path !== pagePath || route.query.duty_review !== "1")
      return false;
    const query = Object.fromEntries(
      Object.entries(route.query).filter(
        (entry): entry is [string, string] => typeof entry[1] === "string",
      ),
    );
    apply(query);
    return true;
  };
  // 先设置筛选，再由页面原有的 onMounted 加载；同页切换时重新查询。
  onMounted(sync);
  watch(
    () => route.fullPath,
    () => {
      if (sync()) void reload();
    },
  );
}
