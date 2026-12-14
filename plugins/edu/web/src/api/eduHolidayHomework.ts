import { http, getHttpErrorMessage } from "@/utils/http/index";
import type { FileItem } from "@/api/systemFile";
export { getHttpErrorMessage };
export type DayStatus = "future" | "pending" | "submitted" | "late" | "missed";
export type HolidayKind = "winter" | "summer";
export type OptionItem = {
  label: string;
  value: string;
  academic_year?: string;
  org_id?: string;
};
export type HolidayBatch = {
  id: string;
  academic_year: string;
  academic_term: string;
  kind: HolidayKind;
  title: string;
  start_date: string;
  end_date: string;
  class_ids: string[];
  class_names: string[];
  classes: OptionItem[];
  alert_days: number;
  deadline: string;
  status: "draft" | "active" | "closed";
  assignment: string;
  attachments: FileItem[];
  version: number;
  can_edit: boolean;
};
export type DayRecord = {
  status: DayStatus;
  submitted_at: string;
  photo_count: number;
  version: number | null;
};
export type StudentLinkRow = {
  student_id: string;
  student_no: string;
  student_name: string;
  class_id: string;
  class_name: string;
  guardian_name: string;
  relation: string;
  mobile: string;
  submitted_count: number;
  missed_count: number;
  due_count: number;
  streak: number;
  last_submitted: string;
  alert: boolean;
  days: Record<string, DayRecord>;
};
export type Submission = {
  id: string;
  student_id: string;
  date: string;
  photos: string[];
  note: string;
  source: "student" | "parent" | "homeroom";
  submitted_at: string;
  version: number;
};
export type HomeworkOptions = {
  classes: OptionItem[];
  academicYear: OptionItem[];
  academicTerm: OptionItem[];
  current_academic_year: string;
  current_academic_term: string;
  server_time: string;
};
type Response<T> = { code: number; message: string; data: T };
const base = "/api/holiday_homework";
export const getHomeworkOptions = (
  action: "list" | "create" | "update" = "list"
) =>
  http.request<Response<HomeworkOptions>>("get", `${base}/options`, {
    params: { action }
  });
export const listHomeworkBatches = () =>
  http.request<Response<HolidayBatch[]>>("get", `${base}/batches`);
export const getHomeworkTracking = (id: string, classId = "") =>
  http.request<Response<{ items: StudentLinkRow[]; server_time: string }>>(
    "get",
    `${base}/batches/${id}/tracking`,
    { params: classId ? { class_id: classId } : {}, timeout: 30000 }
  );
export const getHomeworkRecord = (id: string, studentId: string, day: string) =>
  http.request<
    Response<{
      record: Submission | null;
      guardian_name: string;
      relation: string;
      mobile: string;
    }>
  >("get", `${base}/batches/${id}/students/${studentId}/record`, {
    params: { day },
    timeout: 30000
  });
export const saveHomeworkBatch = (data: object, id = "") =>
  http.request<Response<{
    id: string;
    version: number;
    knowledge_archive?: {
      archived: number;
      message: string;
      target?: { knowledge_base_id: string; version_id: string } | null;
    };
  }>>(
    id ? "put" : "post",
    id ? `${base}/batches/${id}` : `${base}/batches`,
    { data, timeout: 120000 }
  );
export const statusLabel = (status: HolidayBatch["status"]) =>
  ({ draft: "未开始", active: "进行中", closed: "已结束" })[status];
export const kindOptions = [
  { label: "寒假", value: "winter" as HolidayKind },
  { label: "暑假", value: "summer" as HolidayKind }
];
export function todayText(d = new Date()) {
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).format(d);
}
export function addDaysText(day: string, amount: number) {
  const d = new Date(`${day}T12:00:00+08:00`);
  d.setUTCDate(d.getUTCDate() + amount);
  return todayText(d);
}
export function dateRange(start: string, end: string) {
  const result: string[] = [];
  if (!start || !end) return result;
  for (let day = start; day <= end; day = addDaysText(day, 1)) result.push(day);
  return result;
}
export function asOfDate(batch: HolidayBatch, now = new Date()) {
  const day = todayText(now);
  return day > batch.end_date ? batch.end_date : day;
}
