import { http } from "@/utils/http";
export const financeDemoEntities = new Set([
  "costCenter",
  "budget",
  "journalEntry",
  "paymentEntry",
  "glEntry",
  "expenseClaimType",
  "expenseClaim",
  "employeeAdvance",
  "supplier",
  "materialRequest",
  "purchaseOrder",
  "purchaseReceipt",
  "purchaseInvoice",
  "assetCategory",
  "location",
  "asset",
  "assetMovement",
  "assetDepreciationSchedule",
  "assetRepair",
]);
export const isFinanceDemoEntity = (entity: string) =>
  financeDemoEntities.has(entity);
function query(data: Record<string, any>) {
  const {
    entity,
    page = 1,
    pageSize,
    page_size,
    keyword = "",
    dashboard_metric_key,
    dashboard_year,
    ...filters
  } = data;
  return {
    entity,
    page,
    page_size: page_size || pageSize || 10,
    keyword,
    ...(dashboard_metric_key ? { dashboard_metric_key, dashboard_year } : {}),
    filters,
  };
}
export const financeDemoList = (data: Record<string, any>, exporting = false) =>
  http.request<any>(
    "post",
    `/api/finance_demo/${exporting ? "export" : "list"}`,
    { data: query(data) },
  );
export const financeDemoSave = (data: Record<string, any>) => {
  const { entity, ...values } = data;
  return http.request<any>("post", "/api/finance_demo/save", {
    data: { entity, values },
  });
};
export const financeDemoDelete = (data: Record<string, any>) =>
  http.request<any>("post", "/api/finance_demo/delete", {
    data: {
      entity: data.entity,
      id: data.id,
      expected_updated_at: data.updated_at,
    },
  });
export const financeDemoOptions = (entity: string) =>
  http.request<any>("get", "/api/finance_demo/options", { params: { entity } });

export const financeDemoDefaults: Record<string, Record<string, any>> = {
  costCenter: { is_group: false, is_active: true },
  budget: {
    budget_target_code: "cost_center",
    fiscal_year: 0,
    budget_amount: "0",
    status_code: "draft",
  },
  journalEntry: {
    voucher_type_code: "journal",
    total_debit: "0",
    total_credit: "0",
    status_code: "draft",
  },
  paymentEntry: {
    payment_type_code: "receive",
    paid_amount: "0",
    status_code: "draft",
  },
  glEntry: { debit: "0", credit: "0", status_code: "draft" },
  expenseClaimType: { is_active: true },
  expenseClaim: {
    total_claimed_amount: "0",
    total_sanctioned_amount: "0",
    status_code: "draft",
  },
  employeeAdvance: {
    advance_amount: "0",
    paid_amount: "0",
    claimed_amount: "0",
    status_code: "draft",
  },
  supplier: {
    supplier_type_code: "company",
    currency_code: "CNY",
    is_active: true,
  },
  materialRequest: { request_type_code: "purchase", status_code: "draft" },
  purchaseOrder: {
    currency_code: "CNY",
    conversion_rate: "0",
    total_qty: "0",
    grand_total: "0",
    per_received: "0",
    per_billed: "0",
    status_code: "draft",
  },
  purchaseReceipt: {
    currency_code: "CNY",
    total_qty: "0",
    grand_total: "0",
    per_billed: "0",
    is_return: false,
    status_code: "draft",
  },
  purchaseInvoice: {
    currency_code: "CNY",
    total_qty: "0",
    grand_total: "0",
    outstanding_amount: "0",
    is_return: false,
    status_code: "draft",
  },
  assetCategory: {
    is_cwip_accounting: false,
    is_non_depreciable: false,
    is_active: true,
  },
  location: { is_group: false, is_container: false, is_active: true },
  asset: {
    net_purchase_amount: "0",
    value_after_depreciation: "0",
    can_depreciate: false,
    opening_accumulated_depreciation: "0",
    status_code: "draft",
  },
  assetMovement: { purpose_code: "issue", status_code: "draft" },
  assetDepreciationSchedule: {
    depreciation_method_code: "straight_line",
    total_number_of_depreciations: 0,
    frequency_of_depreciation: 0,
    opening_accumulated_depreciation: "0",
    value_after_depreciation: "0",
    status_code: "draft",
  },
  assetRepair: { status_code: "pending" },
};
