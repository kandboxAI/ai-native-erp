import { http } from "@/utils/http/index";
export type StatusRow = {
  id: string;
  student_id: string;
  student_name: string;
  student_no: string;
  change_type: string;
  change_type_code: string;
  effective_date: string;
  reason: string;
  end_date?: string;
  guardian_name?: string;
  guardian_mobile?: string;
  transfer_school?: string;
  is_applicant: boolean;
  status_code: string;
  execution_status: string;
  exit_id?: string;
  timeline?: {
    items: Array<{
      action_label: string;
      actor_name?: string;
      comment?: string;
      occurred_at: string;
    }>;
  };
};
type Response<T> = { code: number; message: string; data: T };
export type StatusStudentOption = {
  id: string;
  full_name: string;
  student_no: string;
};
export type StatusGuardianOption = {
  id: string;
  full_name: string;
  mobile: string;
  relation_code: string;
};
const base = "/api/education/status-applications";
export const getStatusStudents = (keyword = "") =>
  http.request<Response<StatusStudentOption[]>>("get", `${base}/students`, {
    params: { keyword }
  });
export const getStatusGuardians = (studentId: string) =>
  http.request<Response<StatusGuardianOption[]>>(
    "get",
    `${base}/students/${studentId}/guardians`
  );
export const listStatusApplications = (params: Record<string, unknown>) =>
  http.request<Response<{ items: StatusRow[]; total: number }>>("get", base, {
    params
  });
export const getStatusApplication = (id: string) =>
  http.request<Response<StatusRow>>("get", `${base}/${id}`);
export const createStatusApplication = (data: Record<string, unknown>) =>
  http.request<Response<StatusRow>>("post", base, { data });
export const actStatusApplication = (
  id: string,
  action: "cancel" | "execute"
) => http.request<Response<StatusRow>>("post", `${base}/${id}/${action}`);
export const updateStatusApplication = (
  id: string,
  data: Record<string, unknown>
) => http.request<Response<StatusRow>>("put", `${base}/${id}`, { data });
export const resubmitStatusApplication = (id: string) =>
  http.request<Response<unknown>>(
    "post",
    `/api/workflow_task/business/registration_change/${id}/resubmit`,
    { data: { comment: "修改后重新提交学籍变更" } }
  );
