import { http } from "@/utils/http";
import type { WorkflowTimelineItem } from "@/api/workflowTask";
import type { FileItem } from "@/api/systemFile";

export type Reimbursement = {
  id: string;
  document_no: string;
  title: string;
  description: string;
  applicant_name_snapshot: string;
  department_name_snapshot: string;
  expense_date: string;
  amount: string;
  paid_amount: string;
  unpaid_amount: string;
  status_code: string;
  payment_status: string;
  files: FileItem[];
  timeline: WorkflowTimelineItem[];
  can_edit: boolean;
  can_withdraw: boolean;
  tasks: { id: string; name: string }[];
  payments: { id: string; paid_date: string; amount: string; remark: string }[];
};
type Result<T> = { code: number; message: string; data: T };
const base = "/api/finance/reimbursements";
export const listClaims = (params: Record<string, unknown>) =>
  http.request<Result<{ list: Reimbursement[]; total: number }>>("get", base, {
    params,
  });
export const getClaim = (id: string) =>
  http.request<Result<Reimbursement>>("get", `${base}/${id}`);
export const saveClaim = (id: string, data: Record<string, unknown>) =>
  http.request<Result<{ id: string }>>(
    id ? "put" : "post",
    id ? `${base}/${id}` : base,
    { data },
  );
export const claimAction = (
  id: string,
  action: string,
  data?: Record<string, unknown>,
) =>
  http.request<Result<{ id: string }>>("post", `${base}/${id}/${action}`, {
    data,
  });

export const exportClaims = (params: Record<string, unknown>) =>
  http.request<Blob>("get", `${base}/export`, { params, responseType: "blob", timeout: 120000 });
