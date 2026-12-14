import { http } from "@/utils/http";

/**
 * 教育学费（L3 财务向）真实后端接口。
 *
 * - 后端：`backend/app/modules/education/fee_api.py`（`/api/education/fee/*`）
 *   与 `report_api.py`（`/api/education/report`）；
 * - 权限口径（需求 87/88）：
 *   - 查看学费单/欠费 → `education:fee:view`（按数据范围收窄）
 *   - 收费进度等汇总 → `education:fee:view` + `ar_report:view`
 *   - 登记缴费 → `ar_payment:manage`（仅财务）
 *   - 学期出账 → `education:fee:plan`
 *   - 报表导出 → `ar_report:export`（学费类报表另需上述双闸门）
 */

export type FeeDataResult<T = any> = {
  success?: boolean;
  code?: number;
  data: T;
};

export type FeePageResult<T = any> = FeeDataResult<{
  items: T[];
  total: number;
  page: number;
  page_size: number;
}>;

export type FeeOption = { label: string; value: string; [key: string]: any };

export type FeeOptions = {
  terms: (FeeOption & { is_current?: boolean })[];
  majors: FeeOption[];
  classes: FeeOption[];
  organizations?: FeeOption[];
  fee_items: FeeOption[];
};

export type FeeBillRow = {
  id: string;
  name: string;
  bill_no: string;
  student_id?: string | null;
  student_no?: string | null;
  student_name?: string | null;
  class_name?: string | null;
  major_name?: string | null;
  item_name?: string | null;
  term_name?: string | null;
  period_label?: string | null;
  grand_total: number | string;
  adjusted_amount?: number | string;
  paid_amount?: number | string;
  outstanding_amount: number | string;
  deferred_amount?: number | string;
  deferrals?: Array<{
    bill_line_id: string;
    item_name?: string | null;
    amount: number | string;
    deferred_until?: string | null;
    reason?: string | null;
  }>;
  status: string;
  status_code: string;
  due_date?: string | null;
  bill_date?: string | null;
  sales_invoice?: string | null;
};

export type FeePaymentRow = {
  id: string;
  name: string;
  payment_no: string;
  /** 退费（需求 86）构造退费单必需：`POST /api/ar/refunds` 要 account_id + payment_id */
  account_id?: string | null;
  student_id?: string | null;
  student_no?: string | null;
  student_name?: string | null;
  account_no?: string | null;
  amount: number | string;
  unallocated_amount?: number | string;
  mode: string;
  pay_method_code: string;
  payment_date?: string | null;
  reference?: string | null;
  status_code: string;
};

export type FeeBillLine = {
  id: string;
  line_no: number;
  fee_item_name?: string | null;
  description?: string | null;
  amount_snapshot: number | string;
  adjusted_amount: number | string;
  paid_amount: number | string;
  outstanding_amount: number | string;
};

export type FeeProgressSummary = {
  student_count?: number;
  class_count?: number;
  total_amount?: number | string;
  paid_amount?: number | string;
  outstanding_amount?: number | string;
  collect_rate?: number | string;
};

export type FeeProgress = {
  summary: FeeProgressSummary;
  classes?: Array<Record<string, any>>;
  [key: string]: any;
};

/** 学费页筛选选项（学期 / 专业 / 班级 / 收费项目） */
export const getFeeOptions = () =>
  http.request<FeeDataResult<FeeOptions>>("get", "/api/education/fee/options");

/** 按学期机构及出账日期检索可选标准；服务端分页。 */
export const getFeeStandardChoices = (params: {
  term_id?: string;
  org_id?: string;
  month?: string;
  bill_date: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) =>
  http.request<FeePageResult<FeeOption>>(
    "get",
    "/api/education/fee/standard-choices",
    { params },
  );

/** 学费单分页列表 */
export const getFeeBills = (params: Record<string, any>) =>
  http.request<FeePageResult<FeeBillRow>>("get", "/api/education/fee/bills", {
    params,
  });

/** 学费单详情（含明细行） */
export const getFeeBillDetail = (id: string) =>
  http.request<FeeDataResult<FeeBillRow & { lines: FeeBillLine[] }>>(
    "get",
    `/api/education/fee/bills/${id}`,
  );

/** 收款记录分页列表 */
export const getFeePayments = (params: Record<string, any>) =>
  http.request<FeePageResult<FeePaymentRow>>(
    "get",
    "/api/education/fee/payments",
    { params },
  );

export type FeePaymentCreate = {
  student_id?: string;
  bill_id?: string;
  amount: number | string;
  pay_method_code: string;
  paid_at?: string | null;
  payer_name?: string | null;
  channel_trade_no?: string | null;
  auto_allocate?: boolean;
};

/** 登记缴费（需求 87：仅 `ar_payment:manage` 可调用） */
export const registerFeePayment = (data: FeePaymentCreate) =>
  http.request<FeeDataResult<FeePaymentRow>>(
    "post",
    "/api/education/fee/payments",
    { data },
  );

// ─────────────────────────── 登记后手工核销 ───────────────────────────
// 登记缴费时关掉「自动核销」后，收款整笔挂在预收余额上（账单已收金额为 0），
// 由财务在这里把余额核销到具体账单明细；核错了冲回即可。

export type FeeAllocatableLine = {
  bill_line_id: string;
  bill_id: string;
  bill_no: string;
  bill_status_code: string;
  due_date?: string | null;
  period_label?: string | null;
  fee_item_id: string;
  fee_item_name?: string | null;
  description?: string | null;
  amount_snapshot: number | string;
  adjusted_amount: number | string;
  paid_amount: number | string;
  outstanding_amount: number | string;
};

export type FeeAllocationRow = {
  id: string;
  payment_id: string;
  bill_line_id: string;
  bill_no?: string | null;
  fee_item_name?: string | null;
  period_label?: string | null;
  amount: number | string;
  reversed_at?: string | null;
  created_at?: string | null;
};

export type FeeAllocationPlan = {
  payment: FeePaymentRow;
  unallocated_amount: number | string;
  allocatable_lines: FeeAllocatableLine[];
  allocations: FeeAllocationRow[];
};

/** 核销视图：收款余额 + 可核销明细 + 已核销记录 */
export const getPaymentAllocationPlan = (paymentId: string) =>
  http.request<FeeDataResult<FeeAllocationPlan>>(
    "get",
    `/api/education/fee/payments/${paymentId}/allocation-plan`,
  );

/** 手工核销：`items` = `[{ bill_line_id, amount }]` */
export const allocateFeePayment = (
  paymentId: string,
  items: Array<{ bill_line_id: string; amount: number | string }>,
) =>
  http.request<FeeDataResult<FeeAllocationPlan>>(
    "post",
    `/api/education/fee/payments/${paymentId}/allocations`,
    { data: { items } },
  );

/** 冲回一条核销（不删记录，余额退回预收） */
export const reverseFeeAllocation = (allocationId: string) =>
  http.request<FeeDataResult<FeeAllocationPlan>>(
    "post",
    `/api/education/fee/allocations/${allocationId}/reverse`,
  );

/** 班级/学校维度收费进度（需求 85，需 `ar_report:view`） */
export const getFeeProgress = (params?: { term_id?: string }) =>
  http.request<FeeDataResult<FeeProgress>>(
    "get",
    "/api/education/fee/progress",
    { params },
  );

/** 欠费名单（需求 88：班主任按 `related` 数据范围只看本班） */
export const getFeeArrears = (params: Record<string, any>) =>
  http.request<FeePageResult<FeeBillRow>>("get", "/api/education/fee/arrears", {
    params,
  });

export type TermBillIssue = {
  term_id: string;
  bill_date: string;
  due_date?: string | null;
  items: Array<{
    fee_item_id: string;
    fee_standard_id?: string | null;
    unit_price: number | string;
    quantity?: number | string;
    description?: string | null;
  }>;
  class_ids?: string[];
  major_ids?: string[];
  keyword?: string | null;
  apply_prepaid?: boolean;
  dry_run?: boolean;
};

export type TermBillResult = {
  student_count: number;
  charge_count: number;
  bill_count: number;
  total_amount: number | string;
  bill_ids: string[];
  issued_charge_count?: number;
  skipped_student_count?: number;
  dry_run?: boolean;
};

/** 学期批量出账（`education:fee:plan`，幂等） */
export const issueTermBills = (data: TermBillIssue) =>
  http.request<FeeDataResult<TermBillResult>>(
    "post",
    "/api/education/fee/term-bills",
    { data },
  );

export const issueMonthBills = (
  data: Omit<TermBillIssue, "term_id"> & { org_id: string; month: string },
) =>
  http.request<FeeDataResult<TermBillResult>>(
    "post",
    "/api/education/fee/month-bills",
    { data },
  );

/** 教务报表（9 类，返回 `{columns, rows}`） */
export const getEduReportData = (
  type: string,
  params: Record<string, any> = {},
) =>
  http.request<FeeDataResult<{ columns: string[]; rows: any[][] }>>(
    "get",
    "/api/education/report",
    { params: { type, ...params } },
  );

/** 报表导出 XLSX（学费类报表需 `ar_report:export`） */
export const exportEduReport = (
  type: string,
  params: Record<string, any> = {},
) =>
  http.request<Blob>("get", "/api/education/report/export", {
    params: { type, ...params },
    responseType: "blob",
  });

// ══════════════════════════════════════════════════════════════════════════
// 收费导出（需求 85 / 87 · 缺口 F-3）
// `GET /api/education/fee/export/{kind}`：一条路由按 kind 分发，筛选条件与对应列表页
// 完全一致（后端复用同一个查询模型），因此「页面看到的」=「导出的」。
// 权限：列表读权限 `education:fee:view` + `ar_report:export`。
// ══════════════════════════════════════════════════════════════════════════

/** 可导出的数据类型（与后端 `fee_export.EXPORT_TYPES` 一一对应） */
export type FeeExportKind =
  "bills" | "arrears" | "payments" | "progress" | "term-plans";

export const FEE_EXPORT_LABELS: Record<FeeExportKind, string> = {
  bills: "学费单",
  arrears: "欠费名单",
  payments: "收款记录",
  progress: "收费进度",
  "term-plans": "收费计划",
};

/**
 * 导出收费数据为 XLSX。
 *
 * 返回原始 `Blob`（`responseType: "blob"`），由调用方用 `URL.createObjectURL` 触发下载。
 * 被行数上限截断时后端会带 `X-Export-Truncated: 1` 响应头；
 * `axios` 默认拿不到自定义响应头，需要完整信息时改用 `downloadFeeExport`。
 */
export const exportFeeList = (
  kind: FeeExportKind,
  params: Record<string, any> = {},
) =>
  http.request<Blob>("get", `/api/education/fee/export/${kind}`, {
    params,
    responseType: "blob",
  });

/**
 * 导出并直接触发浏览器下载；同时回报导出行数与是否被截断。
 *
 * ⚠️ 本项目的 `http` 响应拦截器统一 `return response.data`，**响应头拿不到**。
 * 这里用 per-request 的 `beforeResponseCallback`（`PureHttpRequestConfig` 上有这个钩子，
 * 拦截器会把完整 `AxiosResponse` 交给它）把 `X-Export-*` 头截出来，再走正常 blob 下载。
 */
export async function downloadFeeExport(
  kind: FeeExportKind,
  params: Record<string, any> = {},
): Promise<{ rows: number; total: number; truncated: boolean }> {
  let headers: Record<string, string> = {};
  const data = await http.request<Blob>(
    "get",
    `/api/education/fee/export/${kind}`,
    { params, responseType: "blob" },
    {
      // 走第4 个 `axiosConfig`（PureHttpRequestConfig）才有这个钩子的类型
      beforeResponseCallback: (response) => {
        headers = (response?.headers ?? {}) as Record<string, string>;
      },
    },
  );

  const blob: Blob = data instanceof Blob ? data : new Blob([data as BlobPart]);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${FEE_EXPORT_LABELS[kind]}.xlsx`;
  link.click();
  URL.revokeObjectURL(url);

  return {
    rows: Number(headers["x-export-rows"] ?? 0),
    total: Number(headers["x-export-total"] ?? 0),
    truncated: headers["x-export-truncated"] === "1",
  };
}

// ══════════════════════════════════════════════════════════════════════════
// L2 收费引擎主数据（`/api/ar/*`）：收费项目、收费标准
// 前端「收费类别 / 收费结构」两页映射到这里（行业取值由教育模块登记）。
// ══════════════════════════════════════════════════════════════════════════

export type ArFeeItem = {
  id: string;
  item_no: string;
  item_name: string;
  item_type_code: string;
  unit_code?: string | null;
  is_refundable: boolean;
  is_deposit: boolean;
  is_active: boolean;
};

export type ArFeeStandard = {
  id: string;
  fee_item_id: string;
  standard_name: string;
  price_model_code: string;
  unit_price: number | string;
  currency_code: string;
  billing_cycle_code: string;
  valid_from: string;
  valid_to?: string | null;
  /** 适用专业；空数组表示全部专业 */
  major_ids?: string[];
  major_names?: string[];
  major_label?: string;
  org_id?: string;
  grade_level?: number | null;
  cohort?: number | null;
  priority?: number;
  scope_type_key?: string;
  scope_label?: string;
  scope_description?: string;
  student_options?: { value: string; label: string }[];
  treatment_group_id?: string | null;
  class_ids?: string[];
  student_ids?: string[];
};

export const getFeeItems = (params: Record<string, any>) =>
  http.request<FeePageResult<ArFeeItem>>("get", "/api/ar/fee-items", {
    params,
  });

export const createFeeItem = (data: Record<string, any>) =>
  http.request<FeeDataResult<ArFeeItem>>("post", "/api/ar/fee-items", {
    data,
  });

export const updateFeeItem = (id: string, data: Record<string, any>) =>
  http.request<FeeDataResult<ArFeeItem>>("put", `/api/ar/fee-items/${id}`, {
    data,
  });

/** 教育侧收费标准（含适用范围），供「收费结构」页维护 */
export const getFeeStandards = (params: Record<string, any>) =>
  http.request<FeePageResult<ArFeeStandard>>(
    "get",
    "/api/education/fee/standards",
    { params },
  );

// ══════════════════════════════════════════════════════════════════════════
// 退费（需求 86）：后端 `app/modules/ar/api.py`（`/api/ar/refunds`）
//   - 列表/查看 → `ar_refund:list`
//   - 发起/完成/作废 → `ar_refund:manage`（仅财务）
// 业务口径：发起后是 `pending_approval`（须审批），`complete` 才真正冲减账单已收。
// ══════════════════════════════════════════════════════════════════════════

export type ArRefundRow = {
  id: string;
  refund_no: string;
  account_id: string;
  payment_id: string;
  bill_line_id?: string | null;
  amount: number | string;
  refund_method_code?: string | null;
  reason?: string | null;
  status_code: string;
  refunded_at?: string | null;
  created_at?: string | null;
  is_receivable_reduced?: boolean;
  /** 列表页额外拼的学生/收款信息（后端返回为空时前端兜底显示编号） */
  student_name?: string | null;
  payment_no?: string | null;
};

export type ArRefundCreate = {
  account_id: string;
  payment_id: string;
  amount: number | string;
  bill_line_id?: string | null;
  refund_method_code?: string | null;
  reason?: string | null;
  is_receivable_reduced?: boolean;
};

export const getPaymentRefundSources = (id: string) =>
  http.request<FeeDataResult<{ items: any[] }>>(
    "get",
    `/api/ar/payments/${id}/refund-sources`,
  );

/** 退费单列表（分页，可按账户/收款/状态/时间过滤） */
export const getRefunds = (params: Record<string, any>) =>
  http.request<FeePageResult<ArRefundRow>>("get", "/api/ar/refunds", {
    params,
  });

/** 发起退费（创建后为待审批状态） */
export const createRefund = (data: ArRefundCreate) =>
  http.request<FeeDataResult<ArRefundRow>>("post", "/api/ar/refunds", {
    data,
  });

/** 完成退费（真正冲减账单已收金额） */
export const completeRefund = (id: string) =>
  http.request<FeeDataResult<ArRefundRow>>(
    "post",
    `/api/ar/refunds/${id}/complete`,
  );

/** 作废退费单 */
export const voidRefund = (id: string) =>
  http.request<FeeDataResult<ArRefundRow>>(
    "post",
    `/api/ar/refunds/${id}/void`,
  );

export type FeeTermPlan = {
  id: string;
  name: string;
  term_name: string;
  start_date?: string | null;
  end_date?: string | null;
  is_current?: boolean;
  student_count: number;
  bill_count: number;
  grand_total: number | string;
  adjusted_amount?: number | string;
  paid_amount: number | string;
  outstanding_amount: number | string;
  status: string;
};

/** 学期出账看板（收费计划页，需 `education:fee:view` + `ar_report:view`） */
export const getFeeTermPlans = () =>
  http.request<FeePageResult<FeeTermPlan>>(
    "get",
    "/api/education/fee/term-plans",
  );

export const createFeeStandard = (data: Record<string, any>) =>
  http.request<FeeDataResult<ArFeeStandard>>(
    "post",
    "/api/education/fee/standards",
    { data },
  );

export const updateFeeStandard = (id: string, data: Record<string, any>) =>
  http.request<FeeDataResult<ArFeeStandard>>(
    "put",
    `/api/education/fee/standards/${id}`,
    { data },
  );
