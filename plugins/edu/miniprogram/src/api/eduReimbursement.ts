import { requestApi } from "@/api/client";
import { fileUrl } from "@/api/systemFile";

export type Receipt = {
  id: string;
  file_name: string;
  file_kind: string;
  url: string;
};
export type Claim = {
  id: string;
  title: string;
  description: string;
  expense_date: string;
  amount: string;
  applicant_name_snapshot: string;
  department_name_snapshot: string;
  status_code: string;
  payment_status: string;
  paid_amount: string;
  unpaid_amount: string;
  can_edit: boolean;
  can_withdraw: boolean;
  files: Receipt[];
  tasks: { id: string; name: string }[];
  timeline: {
    action_label: string;
    task_name?: string;
    actor_name?: string;
    comment?: string;
    occurred_at?: string;
    assignee_names?: string[];
  }[];
  payments: { id: string; amount: string; paid_date: string; remark: string }[];
};
const base = "/api/finance/reimbursements";
export const listClaims = (data: Record<string, unknown>) =>
  requestApi<{ list: Claim[]; total: number }>({ path: base, data });
export async function getClaim(id: string) {
  const row = await requestApi<Claim>({
    path: `${base}/${encodeURIComponent(id)}`,
  });
  row.files = row.files.map((f) => ({ ...f, url: fileUrl(f.url) }));
  return row;
}
export const saveClaim = (id: string, data: Record<string, unknown>) =>
  requestApi<{ id: string }>({
    path: id ? `${base}/${encodeURIComponent(id)}` : base,
    method: id ? "PUT" : "POST",
    data,
  });
export const claimAction = (
  id: string,
  action: string,
  data?: Record<string, unknown>,
) =>
  requestApi<{ id: string }>({
    path: `${base}/${encodeURIComponent(id)}/${action}`,
    method: "POST",
    data,
    timeout: 120000,
  });
export const statuses: Record<string, string> = {
  draft: "草稿",
  pending: "审批中",
  approved: "已通过",
  rejected: "已驳回",
  cancelled: "已撤回",
};
export const paymentStatuses: Record<string, string> = {
  unpaid: "未付款",
  partial: "部分付款",
  paid: "已付款",
};
export const money = (value: unknown) => Number(value || 0).toFixed(2);
export const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
export const paymentRequestNo = () =>
  "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = Math.floor(Math.random() * 16);
    return (c === "x" ? r : (r & 3) | 8).toString(16);
  });
export function amountError(amount: string, max?: string): string {
  if (
    !/^\d+(\.\d{1,2})?$/.test(amount) ||
    !Number.isFinite(Number(amount)) ||
    Number(amount) <= 0
  )
    return "请输入大于0的金额，最多两位小数";
  return max !== undefined && Number(amount) > Number(max)
    ? "本次付款不能超过待付金额"
    : "";
}
