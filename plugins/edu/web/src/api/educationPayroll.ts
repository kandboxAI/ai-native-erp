/* ───────── 教师薪酬与工资核算（需求 84 后半段 / B-1） ───────── */

import { http } from "@/utils/http";

type ApiResult<T = any> = { code?: number; message?: string; data: T };
type ApiPage<T = any> = ApiResult<{
  items: T[];
  total: number;
  page: number;
  page_size: number;
}>;
type Option = { value: string; label: string };

export type PayrollSheetStatus =
  | "draft"
  | "calculated"
  | "submitted"
  | "approved"
  | "rejected"
  | "voided";

/** 扣款方式；字典 `hr_deduct_mode` */
export type DeductMode = "none" | "fixed" | "per_day" | "per_period";

/** 考勤异常类型；字典 `hr_deduct_exception` */
export type DeductException =
  | "absent"
  | "forget_punch"
  | "late"
  | "early_leave"
  | "personal_leave"
  | "sick_leave";

export const DEDUCT_MODE_LABELS: Record<DeductMode, string> = {
  none: "不扣款",
  fixed: "固定金额",
  per_day: "按天扣",
  per_period: "按课时扣"
};

export const DEDUCT_EXCEPTION_LABELS: Record<DeductException, string> = {
  absent: "缺勤",
  forget_punch: "忘打卡",
  late: "迟到",
  early_leave: "早退",
  personal_leave: "事假",
  sick_leave: "病假"
};

/** 扣款方式决定「扣款额度」填什么：per_period 用课时单价，不填额度 */
export const DEDUCT_MODE_HINTS: Record<DeductMode, string> = {
  none: "不扣款",
  fixed: "每次扣款金额，如忘打卡 50 元/次",
  // ⚠️ 按天扣时**额度框不生效**：日薪 = 月薪 ÷ 核算期应出勤天数，
  // 由每个教师的薪酬标准自动算出，规则里填什么都不影响实际扣款。
  per_day: "按日薪扣（日薪 = 该教师月薪 ÷ 本期应出勤天数，自动计算，无需填额度）",
  per_period: "按课时单价扣（课时单价 = 月薪 ÷ 当期排课课次），不需填额度"
};

export type SalaryStandard = {
  id: string;
  teacher_id: string;
  teacher_no?: string | null;
  teacher_name?: string | null;
  base_salary: number;
  position_allowance: number;
  performance_base: number;
  pay_cycle_code: string;
  valid_from: string;
  valid_to?: string | null;
  is_active: boolean;
  remark?: string | null;
};

export type DeductRule = {
  id: string;
  rule_no: string;
  rule_name: string;
  exception_type_code: DeductException;
  deduct_mode: DeductMode;
  deduct_amount: number;
  free_times: number;
  is_active: boolean;
  remark?: string | null;
};

export type DeductionItem = {
  id: string;
  rule_no: string;
  rule_name: string;
  exception_type_code: DeductException;
  occurrence_count: number;
  free_count: number;
  deduct_mode: DeductMode;
  unit_amount: number;
  amount: number;
  /** 后端生成的可读说明，如「忘打卡 5 次，免扣 3 次，实际扣 2 次 × 每次 50 元 = 100 元」 */
  detail?: string | null;
};

export type PayrollSheet = {
  id: string;
  sheet_no: string;
  teacher_id: string;
  teacher_name: string;
  period_start: string;
  period_end: string;
  period_label: string;
  base_salary: number;
  position_allowance: number;
  performance_base: number;
  manual_adjust_amount: number;
  gross_amount: number;
  period_count: number;
  period_price: number;
  duty_days: number;
  absent_days: number;
  leave_days: number;
  unpaid_leave_days: number;
  forget_punch_times: number;
  deduct_amount: number;
  net_amount: number;
  status_code: PayrollSheetStatus;
  status_label: string;
  calculated_at?: string | null;
  submitted_at?: string | null;
  approved_at?: string | null;
  review_note?: string | null;
  /** 核算过程里的提醒（如「当期没有排课记录，课时单价按 0 计」） */
  warnings?: string[];
  deductions?: DeductionItem[];
};

export type PayrollOptions = {
  teachers: Option[];
  statuses: Option[];
};

export type SalaryStandardWrite = {
  teacher_id: string;
  base_salary: number;
  position_allowance?: number;
  performance_base?: number;
  valid_from: string;
  valid_to?: string | null;
  is_active?: boolean;
  remark?: string | null;
};

export type DeductRuleWrite = {
  rule_no: string;
  rule_name: string;
  exception_type_code: DeductException;
  deduct_mode: DeductMode;
  deduct_amount?: number;
  free_times?: number;
  is_active?: boolean;
  remark?: string | null;
};

const payrollUrl = "/api/education/payroll";

export const getPayrollOptions = () =>
  http.request<ApiResult<PayrollOptions>>("get", `${payrollUrl}/options`);

/* ── 薪酬标准 ── */
export const getSalaryStandards = (params: Record<string, any> = {}) =>
  http.request<ApiPage<SalaryStandard>>("get", `${payrollUrl}/salary-standards`, {
    params
  });
export const createSalaryStandard = (data: SalaryStandardWrite) =>
  http.request<ApiResult<SalaryStandard>>("post", `${payrollUrl}/salary-standards`, {
    data
  });
export const updateSalaryStandard = (id: string, data: SalaryStandardWrite) =>
  http.request<ApiResult<SalaryStandard>>("put", `${payrollUrl}/salary-standards/${id}`, {
    data
  });
export const deleteSalaryStandard = (id: string) =>
  http.request<ApiResult>("delete", `${payrollUrl}/salary-standards/${id}`);

/* ── 考勤扣款规则 ── */
export const getDeductRules = () =>
  http.request<ApiPage<DeductRule>>("get", `${payrollUrl}/deduct-rules`);
export const createDeductRule = (data: DeductRuleWrite) =>
  http.request<ApiResult<{ id: string }>>("post", `${payrollUrl}/deduct-rules`, { data });
export const updateDeductRule = (id: string, data: DeductRuleWrite) =>
  http.request<ApiResult<{ id: string }>>("put", `${payrollUrl}/deduct-rules/${id}`, { data });
export const deleteDeductRule = (id: string) =>
  http.request<ApiResult>("delete", `${payrollUrl}/deduct-rules/${id}`);
/** 落默认扣款规则（幂等）：缺勤按天扣 / 忘打卡每次 50 元免 3 次 / 事假按课时 / 病假按天 */
export const ensureDefaultDeductRules = () =>
  http.request<ApiResult<{ created: number }>>(
    "post",
    `${payrollUrl}/deduct-rules/ensure-defaults`
  );

/* ── 核算 ── */
export const calculatePayroll = (data: {
  period_start: string;
  period_end: string;
  teacher_id?: string | null;
  manual_adjust_amount?: number;
  recalculate?: boolean;
}) => http.request<ApiResult<{ items: PayrollSheet[]; skipped_count: number }>>(
  "post",
  `${payrollUrl}/calculate`,
  { data }
);

export const getPayrollSheets = (data: Record<string, any>) =>
  http.request<ApiPage<PayrollSheet>>("post", `${payrollUrl}/sheets/list`, { data });
export const getPayrollSheet = (id: string) =>
  http.request<ApiResult<PayrollSheet>>("get", `${payrollUrl}/sheets/${id}`);
export const getPayrollSummary = (params: Record<string, any>) =>
  http.request<ApiResult<{
    teacher_count: number;
    gross_amount: number;
    deduct_amount: number;
    net_amount: number;
    avg_net_amount: number;
  }>>("get", `${payrollUrl}/sheets/summary`, { params });
export const submitPayrollSheet = (id: string) =>
  http.request<ApiResult<PayrollSheet>>("post", `${payrollUrl}/sheets/${id}/submit`);
export const reviewPayrollSheet = (
  id: string,
  payload: { approved: boolean; review_note?: string | null }
) =>
  http.request<ApiResult<PayrollSheet>>("post", `${payrollUrl}/sheets/${id}/review`, {
    data: payload
  });
export const voidPayrollSheet = (id: string) =>
  http.request<ApiResult<PayrollSheet>>("post", `${payrollUrl}/sheets/${id}/void`);

/** 导出工资表 XLSX（金额为真数字，Excel 里可直接求和） */
export const exportPayrollSheets = (params: Record<string, any>) =>
  http.request<Blob>("get", `${payrollUrl}/export`, { params, responseType: "blob" });