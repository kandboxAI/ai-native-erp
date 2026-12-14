import { http } from "@/utils/http";
export type Bucket = "quant" | "routine";
export type Option = { value: string; label: string };
export type LedgerOptions = {
  classes: Option[];
  buckets: Option[];
  items: Record<Bucket, { key: string; label: string }[]>;
  today: string;
  can_create: boolean;
  can_update: boolean;
  can_delete: boolean;
};
export type LedgerRow = {
  id: string;
  class_id: string;
  class_name: string;
  teacher: string;
  teacher_ids: string[];
  date: string;
  month: string;
  bucket: Bucket;
  item_key: string;
  item_label: string;
  score: number;
  note: string;
  recorder: string;
  source: "pc" | "mobile";
  request_id: string;
  version: number;
  created_at: string;
  updated_at: string;
};
export type SaveLedger = {
  class_id: string;
  date: string;
  bucket: Bucket;
  item_key: string;
  score: number;
  note: string;
  request_id: string;
  expected_version?: number;
};
export type LedgerPage = {
  items: LedgerRow[];
  total: number;
  page: number;
  page_size: number;
};
export function requestId() {
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, c => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 3) | 8).toString(16);
  });
}
type Response<T> = { code: number; message: string; data: T };
const base = "/api/homeroom_ledger";
const clean = (p: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(p).filter(([, v]) => v !== "" && v != null)
  );
export const ledgerOptions = (action: "list" | "create" | "update" = "list") =>
  http.request<Response<LedgerOptions>>("get", `${base}/options`, {
    params: { action }
  });
export const listLedger = (params: Record<string, unknown>) =>
  http.request<Response<LedgerPage>>("get", base, { params: clean(params) });
export const saveLedger = (data: SaveLedger, id?: string) =>
  http.request<Response<LedgerRow>>(
    id ? "put" : "post",
    id ? `${base}/${id}` : base,
    { data }
  );
export const deleteLedger = (row: LedgerRow) =>
  http.request<Response<unknown>>("delete", `${base}/${row.id}`, {
    params: { expected_version: row.version }
  });
