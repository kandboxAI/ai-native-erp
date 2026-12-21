import type { GanttData, TaskNode } from "@plugins/mini/web/src/api/mini";

const DAY = 86400000;
export const scales = { day: 40, week: 12, month: 4 };
export type Scale = keyof typeof scales;

// 以北京时间的自然日作为横轴，浏览器所在时区不影响日期格。
export function dayOf(value: string | number) {
  const ms = typeof value === "string" ? Date.parse(value) : value;
  return Math.floor((ms + 8 * 3600000) / DAY);
}
export const dateOf = (day: number) => new Date(day * DAY).toISOString().slice(0, 10);
export function timeline(anchor: number, scale: Scale) {
  const start = new Date(anchor * DAY);
  if (scale === "month") start.setUTCDate(1);
  if (scale === "week") start.setUTCDate(start.getUTCDate() - (start.getUTCDay() + 6) % 7);
  const first = start.getTime() / DAY;
  const cells = [];
  const width = scales[scale];
  const count = { day: 42, week: 22, month: 16 }[scale];
  for (let i = 0; i < count; i++) {
    const day = start.getTime() / DAY;
    const date = dateOf(day);
    const weekend = scale === "day" && [0, 6].includes(start.getUTCDay());
    if (scale === "month") start.setUTCMonth(start.getUTCMonth() + 1);
    else start.setUTCDate(start.getUTCDate() + (scale === "day" ? 1 : 7));
    cells.push({
      day, weekend, width: (start.getTime() / DAY - day) * width,
      label: scale === "month" ? date.slice(0, 7) : date.slice(5).replace("-", "/"),
    });
  }
  const end = start.getTime() / DAY;
  return { first, end, cells, width, pixels: (end - first) * width };
}

export type Line = {
  task: TaskNode;
  start: number | null;
  end: number | null;
  complete: boolean;
  late: boolean;
  partial: boolean;
};
export function outlineLines(data: GanttData, folded: Set<string>, now: number) {
  const rows: Line[] = [];
  function visit(task: TaskNode, visible: boolean): Line {
    const plan = data.schedule[task.id];
    const start = plan?.planned_start_at ? dayOf(plan.planned_start_at) : null;
    const end = plan?.planned_end_at ? dayOf(plan.planned_end_at) : null;
    const row: Line = {
      task, start: start ?? end, end: end ?? start,
      complete: start !== null && end !== null,
      partial: start === null || end === null,
      late: !!plan?.planned_end_at && Date.parse(plan.planned_end_at) < now &&
        !["done", "cancelled"].includes(task.status_code),
    };
    if (visible) rows.push(row);
    if (task.children.length) {
      row.partial = false;
      for (const child of task.children) {
        const sub = visit(child, visible && !folded.has(task.id));
        row.partial ||= sub.partial;
        row.late ||= sub.late;
        if (sub.start !== null && (row.start === null || sub.start < row.start)) row.start = sub.start;
        if (sub.end !== null && (row.end === null || sub.end > row.end)) row.end = sub.end;
      }
    }
    return row;
  }
  data.items.forEach(task => visit(task, true));
  return rows;
}
