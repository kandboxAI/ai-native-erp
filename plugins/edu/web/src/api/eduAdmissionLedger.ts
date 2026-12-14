import { http } from "@/utils/http";

type Result<T> = { code: number; message: string; data: T };
export type LedgerOption = { value: string; label: string; org_id?: string };
export type LedgerField = { key: string; label: string; kind: "number" | "text" | "gender" | "student_status" | "cycle" | "amount" | "remark"; editable: boolean };
export type LedgerOptions = {
  fields: LedgerField[];
  years: LedgerOption[];
  teachers: LedgerOption[];
  classes: LedgerOption[];
  dictionaries: Record<string, LedgerOption[]>;
  current_year_id: string | null;
  can_manage: boolean;
};
export type LedgerRow = {
  row_no: number; id: string | null; student_id: string | null; party_id: string; org_id: string;
  student_name: string; student_no: string; gender_code: string | null; student_status_code: string;
  class_id: string | null; class_name: string | null; major_name: string | null;
  teacher_id: string | null; teacher_name: string | null;
  billing_cycle_code: "term" | "year"; remark: string | null;
  version_no: number;
  [key: string]: unknown;
};
export type LedgerQuery = {
  academic_year_id: string; teacher_id?: string; class_id?: string; keyword?: string;
  student_status_code?: string; owing_only?: boolean; page?: number; page_size?: number;
};
export type LedgerResult = {
  items: LedgerRow[]; total: number; summary: Record<string, string | number>;
  academic_year_name: string; academic_year_id: string;
};
const base = "/api/admission_settlement/ledger";
const compact = (data: Record<string, unknown>) => Object.fromEntries(Object.entries(data).filter(([,value]) => value !== "" && value != null));
export const ledgerOptions = () => http.request<Result<LedgerOptions>>("get", `${base}/options`);
export const listLedger = (query: LedgerQuery) => http.request<Result<LedgerResult>>("get", base, { params: compact(query) });
export const saveLedger = (data: Record<string, unknown>) => http.request<Result<{ id: string; version_no: number }>>("put", base, { data });
export const exportLedger = (query: LedgerQuery) => http.request<Blob>("get", `${base}/export`, { params: compact(query), responseType: "blob" });
