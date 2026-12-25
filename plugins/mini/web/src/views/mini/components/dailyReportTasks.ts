import type { DailyReportTaskLink as Task } from "@plugins/mini/web/src/api/miniDailyReport";

export type TargetSection = "work_content" | "next_plan";
export const priorityLabels: Record<string, string> = {
  urgent: "紧急", high: "高", normal: "普通", low: "低",
};
const priorities = ["urgent", "high", "normal", "low"];
const day = 86400000;
const beijing = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" });

export function dueInfo(item: Task, date: string) {
  if (!item.planned_end_at) return { days: Infinity, label: "未排期" };
  const due = beijing.format(new Date(item.planned_end_at));
  const days = (Date.parse(due) - Date.parse(date)) / day;
  const label = days < 0 ? `逾期 ${-days} 天` : days === 0 ? "今天截止"
    : days === 1 ? "明天截止" : `${days} 天后截止`;
  return { days, label: `${due.slice(5)} · ${label}` };
}

export function pendingTasks(tasks: Task[], date: string) {
  return tasks.filter(t => ["todo", "in_progress"].includes(t.status_code)).map(item => {
    const { days, label } = dueInfo(item, date);
    const rank = days < 0 ? 0 : days <= 1 ? 1 : item.status_code === "in_progress" ? 2 :
      item.pending_predecessors ? 4 : 3;
    return { item, days, label, rank };
  }).sort((a, b) => a.rank - b.rank || a.days - b.days ||
    priorities.indexOf(a.item.priority_code) - priorities.indexOf(b.item.priority_code));
}

export function taskLine(task: Task) {
  return `【${task.project_name}】${task.task_name}`.replace(/\s+/g, " ").trim();
}

export function previousLabel(date: string, earlier: string) {
  return Date.parse(date) - Date.parse(earlier) === day ? "昨日计划回顾" : "上次计划回顾";
}

export function feedbackRows(items: Task[]) {
  return items.filter(task => !task.is_synced && task.updated_at && task.status_code !== "cancelled" &&
    (task.sections.includes("work_content") || task.sections.includes("blockers"))).map(task => {
    const suggestion = task.suggestion;
    const work = task.sections.includes("work_content");
    return {
      task, work, selected: false,
      status: work ? suggestion?.status_code || "" : "blocked",
      rate: work ? suggestion?.progress_rate ?? undefined : undefined,
      hours: work ? Number(suggestion?.added_hours || 0) : 0,
      blocker: suggestion?.blocker || "",
    };
  });
}

export function feedbackUpdates(rows: ReturnType<typeof feedbackRows>) {
  return rows.filter(row => row.selected).map(row => ({
    task_id: row.task.id,
    updated_at: row.task.updated_at!,
    status_code: row.status || null,
    progress_rate: !row.work ? null : row.status === "done" ? 100 : row.rate ?? null,
    added_hours: row.hours || 0,
    blocker: row.status === "blocked" ? row.blocker.trim() : "",
  }));
}
