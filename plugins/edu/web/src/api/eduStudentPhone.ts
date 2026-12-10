import { http } from "@/utils/http/index";

type Response<T> = { code: number; message: string; data: T };
export type PhoneSession = "morning" | "noon" | "evening";

export type PhoneBatchStatus = "active" | "closed" | "scheduled";
export type PhoneRecord = {
  student: string;
  student_id: string;
  student_name: string;
  student_no: string;
  collected_at: string | null;
  returned_at: string | null;
  scanned_at: string | null;
  source: "manual" | "scan" | null;
  return_source: "manual" | "scan" | null;
};
export type PhoneBatch = {
  id: string;
  batch_no: string;
  class_id: string;
  class_name: string;
  date: string;
  session: PhoneSession;
  action: "collect";
  teacher: string;
  status: PhoneBatchStatus;
  expected_count: number;
  collected_count: number;
  returned_count: number;
  pending_count: number;
  remark: string | null;
  created_at: string;
  closed_at: string | null;
  is_empty?: boolean;

  roster?: PhoneRecord[];
  scans?: PhoneRecord[];
};
export type PhoneClass = { value: string; label: string; teacher: string };
export type PhoneWindows = Record<PhoneSession, string>;
export type PhoneClassCode = { class_name: string; token: string; windows: PhoneWindows };
const base = "/api/education/phone";
const paramsOf = (params: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== "" && v != null)
  );
export const phoneOptions = (keyword = "") =>
  http.request<Response<PhoneClass[]>>("get", `${base}/options`, {
    params: { keyword }
  });
export const listPhoneBatches = (params: Record<string, unknown>) =>
  http.request<Response<{ items: PhoneBatch[]; total: number }>>(
    "get",
    `${base}/batches`,
    { params: paramsOf(params) }
  );
export const getPhoneClassCode = (id: string) =>
  http.request<Response<PhoneClassCode>>("get", `${base}/classes/${id}/code`);
export const updatePhoneWindows = (id: string, data: PhoneWindows) =>
  http.request<Response<PhoneWindows>>("put", `${base}/classes/${id}/windows`, { data });
export const getPhoneBatch = (id: string) =>
  http.request<Response<PhoneBatch>>("get", `${base}/batches/${id}`);
export const sessionOptions: Array<{ label: string; value: PhoneSession }> = [
  { label: "早间", value: "morning" },
  { label: "午间", value: "noon" },
  { label: "晚间", value: "evening" }
];
export const statusOptions = [
  { label: "进行中", value: "active" },
  { label: "已结束", value: "closed" }
];
export const sessionLabel = (value: string) =>
  sessionOptions.find(item => item.value === value)?.label || value;
export const statusLabel = (value: string) => value === "scheduled" ? "未开始" :
  statusOptions.find(item => item.value === value)?.label || value;
export const progressText = (batch: PhoneBatch) =>
  `${batch.collected_count} / ${batch.expected_count}`;
export const pendingStudents = (batch: PhoneBatch | null) =>
  batch?.roster?.filter(row => !row.collected_at) || [];
