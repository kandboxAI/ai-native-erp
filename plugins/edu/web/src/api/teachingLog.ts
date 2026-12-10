import { http } from "@/utils/http";
type Result<T> = { code: number; message: string; data: T };
export type TeachingLesson = {
  lesson_key: string;
  lesson_date: string;
  label: string;
};
export type TeachingLog = {
  id: string;
  lesson_date: string;
  course_name: string;
  class_name: string;
  teacher_name: string;
  version_no: number;
  can_edit: boolean;
  history?: Record<string, any>[];
  [key: string]: any;
};
const base = "/api/education/teaching-logs";
export type TeachingActorOptions = { can_select_teacher: boolean; teachers: { value: string; label: string }[] };
export const teachingLogOptions = () =>
  http.request<Result<TeachingActorOptions>>("get", `${base}/options`);
export const teachingLessons = (day: string, teacherId?: string) =>
  http.request<Result<{ list: TeachingLesson[] }>>("get", `${base}/lessons`, {
    params: { day, ...(teacherId ? { teacher_id: teacherId } : {}) },
    timeout: 120000,
  });
export const teachingLogs = (params: Record<string, unknown>) =>
  http.request<Result<{ list: TeachingLog[]; total: number }>>("get", base, {
    params,
  });
export const teachingLog = (id: string) =>
  http.request<Result<TeachingLog>>("get", `${base}/${id}`);
export const saveTeachingLog = (data: Record<string, unknown>, id?: string) =>
  http.request<Result<TeachingLog>>(
    id ? "put" : "post",
    id ? `${base}/${id}` : base,
    { data, timeout: 120000 },
  );
