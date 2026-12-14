import { requestApi } from "@/api/client";
import type { FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";
export { dateKey, timeText } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
export type HygieneSlotKey = "am" | "noon" | "eve";
export type Option = {
  value: string;
  label: string;
  area?: string;
  assignment_version?: number | null;
};
export type HygieneSlot = {
  key: HygieneSlotKey;
  label: string;
  time: string;
  deadline: string;
};
export type HygieneRecord = {
  id: string;
  date: string;
  class_id: string;
  class_name: string;
  area: string;
  slot_key: HygieneSlotKey;
  duty_student_id: string | null;
  duty_student: string;
  reporter: string;
  reported_at: string;
  status: "已报备" | "迟到报备";
  remark: string;
  photos: FileItem[];
  version: number;
};
const base = "/api/hygiene/teacher";
export const hygieneOptions = () =>
  requestApi<{
    classes: Option[];
    slots: HygieneSlot[];
    today: string;
    server_time: string;
  }>({ path: `${base}/options` });
export const hygieneStudents = (class_id: string, day: string) =>
  requestApi<Option[]>({ path: `${base}/students`, data: { class_id, day } });
export const todayHygiene = (class_id: string, date: string) =>
  requestApi<{ items: HygieneRecord[]; total: number }>({
    path: base,
    data: { class_id, date, page_size: 10 },
  });
export const saveHygiene = (data: {
  class_id: string;
  date: string;
  slot_key: HygieneSlotKey;
  duty_student_id: string | null;
  remark: string;
  photo_ids: string[];
}) =>
  requestApi<HygieneRecord>({
    path: base,
    method: "POST",
    data,
    timeout: 30000,
  });
