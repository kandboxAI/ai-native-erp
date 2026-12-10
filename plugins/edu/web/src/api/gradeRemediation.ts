import { http } from "@/utils/http";
type Result<T> = { code: number; message: string; data: T };
export type RemediationAttempt = {
  id: string;
  attempt_no: number;
  kind_key: "makeup" | "retake";
  kind_label: string;
  attempt_date: string;
  score_value: number | null;
  is_absent: boolean;
  is_passed: boolean;
  remark: string | null;
  actor_name: string | null;
  recorded_at: string;
};
export type RemediationRow = {
  score_id: string;
  student_no: string;
  student_name: string;
  source_score: number | null;
  source_is_absent: boolean;
  reason_label: string;
  state_key: string;
  state_label: string;
  can_edit: boolean;
  latest: RemediationAttempt | null;
  history: RemediationAttempt[];
};
export type RemediationData = {
  list: RemediationRow[];
  total: number;
  full_score: number;
  sheet_status: string;
  unclassified_count: number;
};
export type RemediationInput = {
  score_id: string;
  expected_latest_id: string | null;
  kind_key: "makeup" | "retake";
  attempt_date: string;
  score_value?: number | null;
  is_absent: boolean;
  remark?: string;
};
const base = (id: string) => `/api/education/grades/sheets/${id}/remediation`;
export const getRemediation = (id: string, page = 1) =>
  http.request<Result<RemediationData>>("get", base(id), {
    params: { page, page_size: 50 },
  });
export const saveRemediation = (id: string, rows: RemediationInput[]) =>
  http.request<Result<{ saved: number; unchanged: number }>>("post", base(id), {
    data: { rows },
  });
export const remediationTemplate = (id: string, page: number) =>
  http.request<Blob>("get", `${base(id)}/template`, {
    params: { page, page_size: 50 },
    responseType: "blob",
  });
export function importRemediation(id: string, file: File) {
  const data = new FormData();
  data.append("file", file);
  return http.request<
    Result<{
      valid: boolean;
      saved: number;
      unchanged: number;
      errors: { row_number: number; message: string }[];
    }>
  >(
    "post",
    `${base(id)}/import`,
    { data },
    { headers: { "Content-Type": "multipart/form-data" } },
  );
}
