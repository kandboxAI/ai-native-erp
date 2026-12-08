import type { MyLesson } from "@plugins/edu/web/src/api/educationScheduling";

export type WorkloadKey = "base" | "added" | "reduced" | "actual";
export type WorkloadDay = { date: string; lessons: MyLesson[]; error: string };
export function summarizeWorkload(days: WorkloadDay[], scope: "elapsed" | "month", now = new Date()) {
  const rows: (MyLesson & { date: string; accounting: NonNullable<MyLesson["accounting"]> })[] = [];
  const total = { base: 0, added: 0, reduced: 0, actual: 0 };
  const seen = new Set<string>();
  let incomplete = false;
  for (const day of days) {
    if (scope === "elapsed" && new Date(`${day.date}T00:00:00`) > now) continue;
    if (day.error) incomplete = true;
    for (const lesson of day.lessons) {
      if (scope === "elapsed") {
        const end = new Date(`${day.date}T${lesson.end_time}`);
        if (!lesson.end_time || Number.isNaN(end.getTime())) { incomplete = true; continue; }
        if (end > now) continue;
      }
      const key = [day.date, lesson.joint_group_no ? `joint:${lesson.joint_group_no}:${lesson.course_name}` : lesson.occurrence_key || lesson.schedule_entry_id,
        lesson.start_time, lesson.change_type_code || "regular"].join("|");
      if (seen.has(key)) continue;
      seen.add(key);
      const actual = lesson.is_teaching === false ? 0 : lesson.periods || 1;
      const incoming = ["moved_in", "extra"].includes(lesson.change_type_code || "") || lesson.role_code === "substitute";
      const base = incoming ? 0 : lesson.periods || 1;
      const accounting = lesson.accounting || { base, added: Math.max(actual - base, 0), reduced: Math.max(base - actual, 0), actual, reason: lesson.change_label || "原排授课" };
      for (const k of ["base", "added", "reduced", "actual"] as const) total[k] += accounting[k];
      if (accounting.base || accounting.actual) rows.push({ ...lesson, date: day.date, accounting });
    }
  }
  return { total, rows, incomplete };
}
