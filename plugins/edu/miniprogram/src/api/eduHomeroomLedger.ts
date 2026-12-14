import { requestApi } from "@/api/client";
import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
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
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === "x" ? r : (r & 3) | 8).toString(16);
  });
}
const base = "/api/homeroom_ledger/mobile";
export const ledgerOptions = (action: "list" | "create" | "update" = "list") =>
  requestApi<LedgerOptions>({ path: `${base}/options`, data: { action } });
export const listLedger = (params: Record<string, unknown>) =>
  requestApi<LedgerPage>({ path: base, data: compactQuery(params) });
export const saveLedger = (data: SaveLedger, id?: string) =>
  requestApi<LedgerRow>({
    path: id ? `${base}/${id}` : base,
    method: id ? "PUT" : "POST",
    data,
  });
export const deleteLedger = (row: LedgerRow) =>
  requestApi<{ id: string }>({
    path: `${base}/${row.id}`,
    method: "DELETE",
    data: { expected_version: row.version },
  });
