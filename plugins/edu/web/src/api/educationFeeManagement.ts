import { http } from "@/utils/http";
import type { ArRefundRow } from "./educationFee";

export type FeeMoney = number | string;
export interface FeePlanWaiverRule {
  fee_item_id: string;
  audience_key?: "treatment" | "work_study" | "day" | "boarding";
  treatment_group_id?: string | null;
  method_key: "amount" | "percent" | "full";
  value: FeeMoney;
  reason: string;
}
export interface FeeTreatmentGroup {
  id: string;
  org_id: string;
  group_name: string;
  member_count: number;
  remark?: string | null;
}
export interface TreatmentStudent {
  id: string;
  student_no: string;
  student_name: string | null;
  class_name: string | null;
  major_name: string | null;
  grade_level: number | null;
  cohort: number | null;
}
export const getFeeTreatmentGroups = (
  org_id: string,
  params: Record<string, any> = {},
) =>
  http.request<{ data: { items: FeeTreatmentGroup[]; total: number } }>(
    "get",
    "/api/education/fee/management/treatment-groups",
    { params: { org_id, ...params } },
  );
export const getTreatmentStudents = (id: string, params: Record<string, any>) =>
  http.request<{ data: { items: TreatmentStudent[]; total: number } }>(
    "get",
    `/api/education/fee/management/treatment-groups/${id}/students`,
    { params },
  );
export const changeTreatmentMembers = (
  id: string,
  action_key: "add" | "remove",
  student_ids: string[],
) =>
  http.request<{ data: { added_count: number; removed_count: number } }>(
    "post",
    `/api/education/fee/management/treatment-groups/${id}/members`,
    { data: { action_key, student_ids } },
  );
export const renameTreatmentGroup = (
  id: string,
  group_name: string,
  remark?: string,
) =>
  http.request(
    "patch",
    `/api/education/fee/management/treatment-groups/${id}/name`,
    { data: { group_name, ...(remark === undefined ? {} : { remark }) } },
  );
export const importTreatmentMembers = (
  id: string,
  file: File,
  mode_key: string,
) => {
  const data = new FormData();
  data.append("file", file);
  data.append("mode_key", mode_key);
  return http.request<{
    data: {
      is_applied: boolean;
      added_count: number;
      removed_count: number;
      errors: { row: number; message: string }[];
    };
  }>("post", `/api/education/fee/management/treatment-groups/${id}/import`, {
    data,
    timeout: 0,
    transformRequest: [
      (body: unknown, headers: Record<string, unknown>) => {
        if (typeof FormData !== "undefined" && body instanceof FormData)
          delete headers["Content-Type"];
        return body;
      },
    ],
  });
};
export const downloadTreatmentTemplate = () =>
  http.request<Blob>(
    "get",
    "/api/education/fee/management/treatment-groups/import-template",
    { responseType: "blob" },
  );
export const saveFeeTreatmentGroup = (
  body: {
    org_id: string;
    group_name: string;
    student_ids: string[];
    remark?: string;
  },
  id?: string,
) =>
  http.request<{ data: { id: string } }>(
    id ? "put" : "post",
    `/api/education/fee/management/treatment-groups${id ? `/${id}` : ""}`,
    { data: body },
  );
export interface FeeStudentSummary {
  student_id: string;
  student_no: string;
  student_name: string;
  class_name: string;
  grand_total: FeeMoney;
  paid_amount: FeeMoney;
  outstanding_amount: FeeMoney;
  deferred_amount: FeeMoney;
  work_study_amount: FeeMoney;
  prepaid_amount: FeeMoney;
}
export interface FeeLine {
  id: string;
  bill_id: string;
  bill_no: string;
  item_name: string;
  period_start: string | null;
  period_end: string | null;
  gross_amount: FeeMoney;
  adjusted_amount: FeeMoney;
  paid_amount: FeeMoney;
  outstanding_amount: FeeMoney;
  deferred_amount: FeeMoney;
  currency_code: string;
}
export interface FeePlan {
  id: string;
  org_id: string;
  plan_name: string;
  valid_from: string;
  valid_to: string;
  is_active: boolean;
  pricing_grade_level: number | null;
}
export interface FeeArrangement {
  id: string;
  student_id: string;
  plan_id: string;
  fee_item_id: string;
  fee_standard_id: string;
  item_name: string;
  plan_name: string;
  standard_name_snapshot: string;
  billing_cycle_code: string;
  amount_snapshot: FeeMoney;
  waiver_amount: FeeMoney;
  deferred_amount: FeeMoney;
  deferred_until: string | null;
  is_work_study: boolean;
  is_applicable: boolean;
  valid_from: string;
  valid_to: string;
  reason: string | null;
  closure_reason: string | null;
}
export interface FeeRefundSource {
  payment_id: string;
  payment_no: string;
  bill_line_id: string | null;
  bill_no?: string;
  item_name: string;
  refundable_amount: FeeMoney;
}
export interface FeeStudentDetail {
  is_work_study: boolean;
  student_id: string;
  student_name: string;
  student_no: string;
  summary: Record<string, FeeMoney | null>;
  lines: FeeLine[];
  arrangements: FeeArrangement[];
  forecast: {
    arrangement_id: string;
    item_name: string;
    period_label: string;
    period_start: string;
    period_end: string;
    gross_amount: FeeMoney;
    waiver_amount: FeeMoney;
    amount: FeeMoney;
    basis: string;
  }[];
  warnings: string[];
  refundable_sources: FeeRefundSource[];
  refunds: ArRefundRow[];
}
export interface FeeCheckoutRequest {
  student_id: string;
  request_id: string;
  amount: FeeMoney;
  prepaid_amount: FeeMoney;
  is_surplus_retained: boolean;
  items: { bill_line_id: string; amount: FeeMoney }[];
  pay_method_code: string;
  channel_trade_no?: string | null;
  payer_name?: string | null;
  paid_at?: string | null;
}

type Result<T = any> = { data: T };
const base = "/api/education/fee/management";
export const renameFeePlan = (id: string, plan_name: string) =>
  http.request<Result>("patch", `${base}/plans/${id}/name`, {
    data: { plan_name },
  });
export const stopFeePlan = (id: string) =>
  http.request<Result>("post", `${base}/plans/${id}/stop`);
export const feeStudents = (params: Record<string, any>) =>
  http.request<
    Result<{
      items: FeeStudentSummary[];
      total: number;
      page: number;
      page_size: number;
      amount_scope: string;
    }>
  >("get", `${base}/students`, { params });
export const feeStudent = (id: string) =>
  http.request<Result<FeeStudentDetail>>("get", `${base}/students/${id}`);
export const feePlans = () => http.request<Result>("get", `${base}/plans`);
export const feeOptions = (params: Record<string, any>) =>
  http.request<Result>("get", `${base}/options`, { params });
export const createFeePlan = (data: Record<string, any>) =>
  http.request<Result>("post", `${base}/plans`, { data });
export const issueFeePeriod = (data: Record<string, any>) =>
  http.request<Result>("post", `${base}/issue`, { data });
export const updateFeeArrangement = (id: string, data: Record<string, any>) =>
  http.request<Result>("put", `${base}/arrangements/${id}`, { data });
export const endFeeArrangement = (id: string, data: Record<string, any>) =>
  http.request<Result>("post", `${base}/arrangements/${id}/end`, { data });
export const checkoutFees = (data: FeeCheckoutRequest) =>
  http.request<Result>("post", `${base}/checkout`, { data });
export const refundFees = (data: Record<string, any>) =>
  http.request<Result>("post", `${base}/refunds`, { data });
export const deferFees = (data: Record<string, any>) =>
  http.request<Result>("post", `${base}/deferrals`, { data });
export const adjustFees = (data: Record<string, any>) =>
  http.request<Result>("post", `${base}/adjustments`, { data });

export const feePlanDetail = (id: string, params: Record<string, unknown>) =>
  http.request<Result>("get", `${base}/plans/${id}`, { params });
export const deleteFeePlan = (id: string) =>
  http.request<Result>("delete", `${base}/plans/${id}`);
export const withdrawFeeBatch = (
  id: string,
  data: { batch_id: string | null; reason: string; is_preview: boolean },
) => http.request<Result>("post", `${base}/plans/${id}/withdraw`, { data });

export const studentFeeFilterOptions = () =>
  http.request<{
    data: {
      classes: { value: string; label: string; grade_level: number | null }[];
    };
  }>("get", "/api/education/fee/management/student-filter-options");

export const refundFeeBatch = (data: Record<string, unknown>) =>
  http.request<Result>("post", `${base}/refund-batches`, { data });
export const finishRefundFeeBatch = (id: string, cancel = false) =>
  http.request<Result>(
    "post",
    `${base}/refund-batches/${id}/${cancel ? "void" : "complete"}`,
  );
