import { http } from "@/utils/http";
import type { FileItem } from "@/api/systemFile";
export type LedgerDocument = FileItem;

export type ApiResponse<T> = { code: number; message: string; data: T };
export type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type LedgerIngredient = {
  item_id: string;
  item_no: string;
  item_name: string;
  unit_code: string;
  unit_price?: string | number | null;
  food_category: string;
  is_meat: boolean;
  stock_unit_to_kg: string | number;
};

export type LedgerWarehouse = {
  id: string;
  org_id: string;
  warehouse_no: string;
  warehouse_name: string;
};

export type LedgerSupplier = {
  id: string;
  supplier_no: string;
  supplier_name: string;
  category_name?: string | null;
};

export type LedgerOptions = {
  warehouses: LedgerWarehouse[];
  ingredients: LedgerIngredient[];
  suppliers: LedgerSupplier[];
  purchase_in_type_id?: string | null;
  consume_out_type_id?: string | null;
  document_scenes: Record<string, { scene: string; label: string }>;
};

export type LedgerDocumentMap = {
  invoice: LedgerDocument[];
  quality_certificate: LedgerDocument[];
  quarantine_certificate: LedgerDocument[];
};

export type LedgerRecordLine = {
  id: string;
  item_id: string;
  item_no: string;
  item_name: string;
  food_category: string;
  quantity: string | number;
  quantity_kg: string | number;
  unit_code: string;
  unit_price?: string | number | null;
  amount?: string | number | null;
  lot_no?: string | null;
  production_date?: string | null;
  expiry_date?: string | null;
};

export type LedgerRecord = {
  id: string;
  order_no: string;
  business_date: string;
  status_code: string;
  supplier_name?: string | null;
  total_amount?: string | number | null;
  total_quantity_kg: string | number;
  item_names: string;
  has_meat: boolean;
  lines: LedgerRecordLine[];
  documents: LedgerDocumentMap;
  document_status: "complete" | "pending";
  missing_document_labels: string[];
};

export type LedgerDailyTrend = {
  date: string;
  inbound_quantity_kg: string | number;
  usage_quantity_kg: string | number;
  purchase_amount: string | number;
  usage_average_kg: string | number;
  fluctuation_ratio: string | number;
  is_usage_anomaly: boolean;
};

export type LedgerOverview = {
  warehouse_id: string;
  month: string;
  summary: {
    current_stock_kg: string | number;
    available_stock_kg: string | number;
    month_inbound_kg: string | number;
    month_usage_kg: string | number;
    month_purchase_amount: string | number;
    pending_document_count: number;
    expiring_lot_count: number;
    usage_anomaly_count: number;
  };
  daily: LedgerDailyTrend[];
};

export const getLedgerOptions = () =>
  http.request<ApiResponse<LedgerOptions>>(
    "get",
    "/api/canteen/ledger/options"
  );

export const listLedgerRecords = (params: Record<string, unknown>) =>
  http.request<ApiResponse<PageResult<LedgerRecord>>>(
    "get",
    "/api/canteen/ledger/records",
    { params }
  );

export const getLedgerOverview = (params: Record<string, unknown>) =>
  http.request<ApiResponse<LedgerOverview>>(
    "get",
    "/api/canteen/ledger/overview",
    { params }
  );

export const saveLedgerDocuments = (
  orderId: string,
  data: {
    invoice_file_ids: string[];
    quality_certificate_file_ids: string[];
    quarantine_certificate_file_ids: string[];
  }
) =>
  http.request<ApiResponse<Record<string, unknown>>>(
    "put",
    `/api/canteen/ledger/records/${orderId}/documents`,
    { data }
  );

export const exportLedger = (params: Record<string, unknown>) =>
  http.request<Blob>("get", "/api/canteen/ledger/export", {
    params,
    responseType: "blob"
  });
