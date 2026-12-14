import { http } from "@/utils/http";
import type { LedgerRow, Option } from "./eduHomeroomLedger";
export type PerformanceRow = {
  id: string;
  org_id: string;
  month: string;
  class_id: string;
  class_name: string;
  class_no: string;
  teacher: string;
  category: string;
  category_label: string;
  remark: string;
  version: number;
  quant_raw: number;
  routine_raw: number;
  quant_score: number;
  routine_score: number;
  total: number;
  rank: number;
  grade: string;
  cohort_count: number;
};
export type PerformanceDetail = PerformanceRow & {
  items: Record<
    "quant" | "routine",
    { key: string; label: string; score: number }[]
  >;
  sources: LedgerRow[];
};
export type PerformanceOptions = {
  organizations: Option[];
  classes: (Option & { org_id: string })[];
  months: string[];
  current_month: string;
  categories: Option[];
};
type Response<T> = { code: number; message: string; data: T };
const base = "/api/homeroom_performance";
export type PerformanceRule = {
  org_id: string;
  category_code: string;
  a_count: number;
  c_count: number;
  version: number;
};
export const performanceOptions = (
  action: "list" | "generate" | "rules" = "list"
) =>
  http.request<Response<PerformanceOptions>>("get", `${base}/options`, {
    params: { action }
  });
export const listPerformance = (params: Record<string, unknown>) =>
  http.request<Response<{ items: PerformanceRow[]; total: number }>>(
    "get",
    base,
    {
      params: Object.fromEntries(
        Object.entries(params).filter(([, v]) => v !== "" && v != null)
      )
    }
  );
export const generatePerformance = (data: { org_id: string; month: string }) =>
  http.request<Response<{ created: number; total: number }>>(
    "post",
    `${base}/generate`,
    { data }
  );
export const detailPerformance = (id: string) =>
  http.request<Response<PerformanceDetail>>("get", `${base}/${id}`);
export const getPerformanceRules = (org_id: string, category_code: string) =>
  http.request<Response<PerformanceRule>>("get", `${base}/rules`, {
    params: { org_id, category_code, action: "rules" }
  });
export const savePerformanceRules = (data: {
  org_id: string;
  category_code: string;
  a_count: number;
  c_count: number;
  expected_version: number;
}) =>
  http.request<Response<PerformanceRule>>("put", `${base}/rules`, { data });
export const updatePerformance = (
  id: string,
  data: { remark: string; expected_version: number }
) =>
  http.request<Response<{ id: string; version: number }>>(
    "put",
    `${base}/${id}`,
    { data }
  );
