import { http } from "@/utils/http";
import type { FileItem } from "./eduFile";

export const exportMonthlySettlements = (month: string) =>
  http.request<Blob>("get", "/api/admission_settlement/export", {
    params: { month }, responseType: "blob"
  });

type Result<T = any> = { code: number; message: string; data: T };
export type WorkLog = {
  id: string;
  teacher_id: string;
  punched_at: string;
  location?: string;
  description: string;
  photos: FileItem[];
  updated_at: string;
};
export const listWorkLogs = (
  teacher_id: string,
  page: number,
  page_size = 10
) =>
  http.request<Result<{ items: WorkLog[]; total: number }>>(
    "get",
    "/api/admission_work_log/list",
    { params: { teacher_id, page, page_size } }
  );
export const saveWorkLog = (body: Record<string, any>, id?: string) =>
  http.request<Result<WorkLog>>(
    id ? "put" : "post",
    id
      ? `/api/admission_work_log/update/${id}`
      : "/api/admission_work_log/create",
    { data: body }
  );
export const deleteWorkLog = (row: WorkLog) =>
  http.request<Result>("delete", `/api/admission_work_log/delete/${row.id}`, {
    params: { expected_updated_at: row.updated_at }
  });
export const previewSettlement = (id: string, body: Record<string, any>) =>
  http.request<Result>(
    "post",
    `/api/admission_teacher/${id}/settlements/preview`,
    { data: body }
  );
export const saveSettlement = (id: string, body: Record<string, any>) =>
  http.request<Result>(
    "post",
    `/api/admission_teacher/${id}/settlements/save`,
    { data: body }
  );
export const listSettlements = (id: string, page = 1) =>
  http.request<Result<{ items: any[]; total: number }>>(
    "get",
    `/api/admission_teacher/${id}/settlements`,
    { params: { page, page_size: 10 } }
  );
export const getSettlement = (id: string, ident: string) =>
  http.request<Result>(
    "get",
    `/api/admission_teacher/${id}/settlements/${ident}`
  );

export const submitSettlement = (teacherId: string, id: string, updatedAt: string) =>
  http.request<Result<{ id: string; submitted_at: string }>>(
    "post",
    `/api/admission_teacher/${teacherId}/settlements/${id}/submit`,
    { data: { expected_updated_at: updatedAt } }
  );

export interface FinanceCommission {
  id: string;
  teacher_name: string | null;
  period_start: string;
  paid_count: number;
  commission_amount: string;
  adjustment_amount: string;
  total_amount: string;
  remark: string | null;
  submitted_at: string;
}

export const listFinanceCommissions = (page: number, page_size: number) =>
  http.request<Result<{ items: FinanceCommission[]; total: number }>>(
    "get",
    "/api/admission_commission/list",
    { params: { page, page_size } }
  );
