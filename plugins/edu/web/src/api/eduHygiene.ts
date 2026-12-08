import { http } from "@/utils/http/index";
import type { FileItem } from "@plugins/edu/web/src/api/eduFile";
export type HygieneSlotKey = "am" | "noon" | "eve";
export type HygieneStatus = "已报备" | "迟到报备";
export type HygieneSource = "mobile" | "pc";
export type Option = {
  value: string;
  label: string;
  area?: string;
  assignment_version?: number | null;
};
export type HygieneRecord = {
  id: string;
  class_id: string;
  class_name: string;
  date: string;
  slot_key: HygieneSlotKey;
  area: string;
  duty_student_id: string | null;
  duty_student: string;
  reporter: string;
  reported_at: string;
  remark: string;
  status: HygieneStatus;
  source: HygieneSource;
  version: number;
  photos?: FileItem[];
  photo_count: number;
};
export type SaveHygiene = {
  class_id: string;
  date: string;
  slot_key: HygieneSlotKey;
  duty_student_id: string | null;
  remark: string;
  photo_ids: string[];
  expected_version?: number;
};
export type HygieneOptions = {
  classes: Option[];
  slots: {
    key: HygieneSlotKey;
    label: string;
    time: string;
    deadline: string;
  }[];
  reporter: string;
  today: string;
};
export const slotOptions = [
  { value: "am", label: "早查 07:50" },
  { value: "noon", label: "午查 14:10" },
  { value: "eve", label: "晚查 17:30" }
];
export const statusOptions = ["已报备", "迟到报备"].map(value => ({
  label: value,
  value
}));
export const slotLabel = (slot: string) =>
  slotOptions.find(s => s.value === slot)?.label || slot;
export const sourceLabel = (source: string) =>
  source === "mobile" ? "手机上报" : "PC补录";
export function todayText() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
export const suggestSlot = (): HygieneSlotKey =>
  new Date().getHours() < 12
    ? "am"
    : new Date().getHours() < 16
      ? "noon"
      : "eve";
type Response<T> = { code: number; message: string; data: T };
const base = "/api/hygiene";
const clean = (p: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(p).filter(([, v]) => v !== "" && v != null)
  );
export const hygieneOptions = () =>
  http.request<Response<HygieneOptions>>("get", `${base}/options`);
export const assignmentOptions = () =>
  http.request<Response<HygieneOptions>>("get", `${base}/assignment/options`);
export const assignArea = (data: {
  class_id: string;
  area: string;
  expected_version?: number | null;
}) => http.request<Response<unknown>>("put", `${base}/assignment`, { data });
export const hygieneStudents = (class_id: string, day: string) =>
  http.request<Response<Option[]>>("get", `${base}/students`, {
    params: { class_id, day }
  });
export const listHygiene = (params: Record<string, unknown>) =>
  http.request<Response<{ items: HygieneRecord[]; total: number }>>(
    "get",
    base,
    { params: clean(params) }
  );
export const getHygiene = (id: string) =>
  http.request<Response<HygieneRecord>>("get", `${base}/${id}`, {
    timeout: 30000
  });
export const saveHygiene = (data: SaveHygiene, id?: string) =>
  http.request<Response<HygieneRecord>>(
    id ? "put" : "post",
    id ? `${base}/${id}` : base,
    { data, timeout: 30000 }
  );
export const removeHygiene = (row: HygieneRecord) =>
  http.request<Response<unknown>>("delete", `${base}/${row.id}`, {
    params: { expected_version: row.version }
  });
