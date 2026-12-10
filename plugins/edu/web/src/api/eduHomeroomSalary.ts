import { http } from "@/utils/http";
import type { PerformanceOptions } from "./eduHomeroomPerformance";
export type SalaryRule = {
  org_id: string;
  category_code: string;
  threshold: number;
  minimum_fee: string;
  extra_rate: string;
  student_rate: string;
  version: number;
};
export type SalaryRow = {
  id: string;
  org_id: string;
  month: string;
  class_id: string;
  class_name: string;
  teacher: string;
  category: string;
  category_label: string;
  class_size: number;
  enrolled: number;
  work_study: number;
  class_manage_fee: number;
  student_manage_fee: number;
  base_salary: number;
  count_date: string;
  rule_snapshot: Omit<SalaryRule, "org_id">;
  remark: string;
  version: number;
};
export type SalaryUpdate = {
  class_size: number;
  enrolled: number;
  work_study: number;
  remark: string;
  expected_version: number;
};
type Response<T> = { code: number; message: string; data: T };
const base = "/api/homeroom_salary";
export const salaryOptions = (action: "list" | "generate" | "rules" = "list") =>
  http.request<Response<PerformanceOptions>>("get", `${base}/options`, {
    params: { action }
  });
export const listSalary = (params: Record<string, unknown>) =>
  http.request<Response<{ items: SalaryRow[]; total: number }>>("get", base, {
    params: Object.fromEntries(
      Object.entries(params).filter(([, v]) => v !== "" && v != null)
    )
  });
export const generateSalary = (data: { org_id: string; month: string }) =>
  http.request<Response<{ created: number; total: number }>>(
    "post",
    `${base}/generate`,
    { data }
  );
export const getSalary = (id: string) =>
  http.request<Response<SalaryRow>>("get", `${base}/${id}`);
export const updateSalary = (id: string, data: SalaryUpdate) =>
  http.request<Response<SalaryRow>>("put", `${base}/${id}`, { data });
export const recalculateSalary = (id: string, expected_version: number) =>
  http.request<Response<SalaryRow>>("post", `${base}/${id}/recalculate`, {
    data: { expected_version }
  });
export const getSalaryRules = (org_id: string, category_code: string) =>
  http.request<Response<SalaryRule>>("get", `${base}/rules`, {
    params: { org_id, category_code, action: "rules" }
  });
export const saveSalaryRules = (data: {
  org_id: string;
  category_code: string;
  threshold: number;
  minimum_fee: number;
  extra_rate: number;
  student_rate: number;
  expected_version: number;
}) => http.request<Response<SalaryRule>>("put", `${base}/rules`, { data });
