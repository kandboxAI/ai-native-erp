import { requestApi } from "@/api/client";
import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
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
  remark: string | null;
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
export type MyPhoneRecord = {
  id: string;
  batch_id: string;
  batch_no: string;
  class_name: string;
  date: string;
  session: PhoneSession;
  collected_at: string;
  returned_at: string | null;
};

export type PhoneWindows = Record<PhoneSession, string>;
export type PhoneClassCode = { class_name: string; token: string; windows: PhoneWindows };
const base = "/api/education/phone";
export const listMyPhoneRecords = (page = 1) =>
  requestApi<{ items: MyPhoneRecord[]; total: number }>({
    path: `${base}/mine`,
    data: { page, page_size: 20 },
  });
export const phoneOptions = () =>
  requestApi<PhoneClass[]>({ path: `${base}/options` });
export const listPhoneBatches = (params: Record<string, unknown>) =>
  requestApi<{ items: PhoneBatch[]; total: number }>({
    path: `${base}/batches`,
    data: compactQuery(params),
  });
export const getPhoneClassCode = (id: string) =>
  requestApi<PhoneClassCode>({ path: `${base}/classes/${id}/code` });
export const getPhoneBatch = (id: string) =>
  requestApi<PhoneBatch>({ path: `${base}/batches/${id}` });
export const updatePhoneMissingReason = (batchId: string, studentId: string, reason: string) =>
  requestApi<PhoneRecord>({
    method: "PUT",
    path: `${base}/batches/${batchId}/records/${studentId}/reason`,
    data: { reason },
  });
export const scanPhone = (token: string) =>
  requestApi<{ duplicated: boolean; record: PhoneRecord }>({
    method: "POST",
    path: `${base}/scan`,
    data: { token },
  });
export const sessionOptions: Array<{ label: string; value: PhoneSession }> = [
  { label: "早间", value: "morning" },
  { label: "午间", value: "noon" },
  { label: "晚间", value: "evening" },
];
export const statusOptions = [
  { label: "进行中", value: "active" },
  { label: "已结束", value: "closed" },
];
export const sessionLabel = (value: string) =>
  sessionOptions.find((item) => item.value === value)?.label || value;
export const statusLabel = (value: string) => value === "scheduled" ? "未开始" :
  statusOptions.find((item) => item.value === value)?.label || value;
export const progressText = (batch: PhoneBatch) =>
  `${batch.collected_count} / ${batch.expected_count}`;
export const pendingStudents = (batch: PhoneBatch | null) =>
  batch?.roster?.filter((row) => !row.collected_at) || [];
