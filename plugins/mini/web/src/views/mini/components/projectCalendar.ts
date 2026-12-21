import type { GanttData } from "@plugins/mini/web/src/api/mini";
import { dateOf, dayOf, outlineLines } from "./ganttTimeline.ts";

export type Period = "month" | "week";
export type CalendarItem = {
  id: string;
  kind: "task" | "milestone";
  title: string;
  owner: string | null;
  status: string;
  late: boolean;
  start: number | null;
  end: number | null;
};

function monday(day: number) {
  return day - (new Date(dateOf(day)).getUTCDay() + 6) % 7;
}

export function adjacent(day: number, period: Period, direction: number) {
  if (period === "week") return day + 7 * direction;
  const date = new Date(dateOf(day));
  date.setUTCMonth(date.getUTCMonth() + direction, 1);
  return dayOf(date.getTime());
}

export function calendarDays(day: number, period: Period) {
  const first = monday(period === "week" ? day : adjacent(day, "month", 0));
  const count = period === "week" ? 7 : Math.ceil((adjacent(day, "month", 1) - first) / 7) * 7;
  return Array.from({ length: count }, (_, index) => first + index);
}

export function calendarItems(data: GanttData, now: number): CalendarItem[] {
  const today = dayOf(now);
  const items: CalendarItem[] = data.milestones.map(mark => ({
    id: mark.id, kind: "milestone", title: mark.title, owner: null,
    status: mark.status_code, start: null, end: dayOf(mark.due_date),
    late: mark.status_code === "active" && dayOf(mark.due_date) < today,
  }));
  for (const { task, late } of outlineLines(data, new Set(), now)) {
    if (task.children.length) continue;
    const plan = data.schedule[task.id];
    items.push({
      id: task.id, kind: "task", title: task.number + " " + task.task_name,
      owner: task.assignee_employee_id, status: task.status_code, late,
      start: plan?.planned_start_at ? dayOf(plan.planned_start_at) : null,
      end: plan?.planned_end_at ? dayOf(plan.planned_end_at) : null,
    });
  }
  return items;
}

export function calendarEntries(days: number[], items: CalendarItem[]) {
  const cells = days.map(day => ({ day, items: [] as CalendarItem[] }));
  for (const item of items) {
    const start = item.start ?? item.end;
    const end = item.end ?? item.start;
    if (start === null || end === null) continue;
    // 仅展开当前月或周内的部分，避免超长任务占用额外空间。
    const last = Math.min(end, days[days.length - 1]);
    for (let day = Math.max(start, days[0]); day <= last; day++)
      cells[day - days[0]].items.push(item);
  }
  for (const cell of cells) {
    const rank = (item: CalendarItem) => item.kind === "milestone" ? 0 :
      item.end === cell.day ? 1 : item.start === cell.day ? 2 : 3;
    cell.items.sort((a, b) => rank(a) - rank(b) || Number(b.late) - Number(a.late));
  }
  return cells;
}

export function dayLabel(item: CalendarItem, day: number) {
  if (item.kind === "milestone") return "◆";
  if (item.start === day && item.end === day) return "当天";
  if (item.end === day) return "截止";
  if (item.start === day) return "开始";
  return "跨日";
}
