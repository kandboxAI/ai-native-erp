import { hasPerms } from "@/utils/auth";
import { getMyCalendar } from "./educationScheduling";
import type { CalendarEvent } from "virtual:workbench-calendar";

export async function loadEvents(start: string, end: string): Promise<CalendarEvent[]> {
  if (!hasPerms("education:schedule:view")) return [];
  const { data } = await getMyCalendar(start, end);
  if (!data?.has_teacher) return [];
  return data.days.flatMap(day => (day.list || []).filter(lesson => lesson.is_teaching !== false).map(lesson => ({
    id: `${day.date}:${lesson.schedule_entry_id}:${lesson.class_id}:${lesson.start_time}`,
    date: day.date,
    time: `${lesson.start_time.slice(0, 5)}–${lesson.end_time.slice(0, 5)}`,
    title: lesson.course_name,
    description: [lesson.class_name, lesson.room_name, lesson.change_label].filter(Boolean).join(" · "),
    path: "/education/my-schedule"
  })));
}
