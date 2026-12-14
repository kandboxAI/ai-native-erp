import { http } from "@/utils/http";
import type { PerformanceOptions } from "./eduHomeroomPerformance";
export type PayrollRule = {
  org_id: string;
  category_code: string;
  a_amount: string;
  b_amount: string;
  c_amount: string;
  version: number;
};
export type PayrollRow = {
  id: string;
  org_id: string;
  month: string;
  class_id: string;
  class_name: string;
  teacher: string;
  category: string;
  category_label: string;
  base_salary: number;
  total: number;
  rank: number;
  cohort_count: number;
  grade: "A" | "B" | "C";
  allowance: number;
  other_fee: number;
  bonus: number;
  should_pay: number;
  actual_pay: number;
  remark: string;
  version: number;
  salary_id: string;
  salary_version: number;
  performance_id: string;
  performance_version: number;
  rule_snapshot: Omit<PayrollRule, "org_id">;
  source_status: string;
  calculated_at: string;
};
type Response<T> = { code: number; message: string; data: T };
const base = "/api/homeroom_payroll";
export const payrollOptions = (
  action: "list" | "generate" | "rules" = "list"
) =>
  http.request<Response<PerformanceOptions>>("get", `${base}/options`, {
    params: { action }
  });
export const listPayroll = (params: Record<string, unknown>) =>
  http.request<Response<{ items: PayrollRow[]; total: number }>>("get", base, {
    params: Object.fromEntries(
      Object.entries(params).filter(([, v]) => v !== "" && v != null)
    )
  });
export const generatePayroll = (data: { org_id: string; month: string }) =>
  http.request<Response<{ created: number; total: number }>>(
    "post",
    `${base}/generate`,
    { data }
  );
export const getPayroll = (id: string) =>
  http.request<Response<PayrollRow>>("get", `${base}/${id}`);
export const updatePayroll = (
  id: string,
  data: {
    other_fee: number;
    bonus: number;
    remark: string;
    expected_version: number;
  }
) => http.request<Response<PayrollRow>>("put", `${base}/${id}`, { data });
export const recalculatePayroll = (id: string, expected_version: number) =>
  http.request<Response<PayrollRow>>("post", `${base}/${id}/recalculate`, {
    data: { expected_version }
  });
export const getPayrollRules = (org_id: string, category_code: string) =>
  http.request<Response<PayrollRule>>("get", `${base}/rules`, {
    params: { org_id, category_code, action: "rules" }
  });
export const savePayrollRules = (data: {
  org_id: string;
  category_code: string;
  a_amount: number;
  b_amount: number;
  c_amount: number;
  expected_version: number;
}) => http.request<Response<PayrollRule>>("put", `${base}/rules`, { data });
