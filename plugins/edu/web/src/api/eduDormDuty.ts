import { http } from "@/utils/http/index";
type Result<T> = { code: number; message: string; data: T };
export type DormDuty = {
  id: string; org_id: string; duty_date: string; starts_at: string; ends_at: string;
  teachers: { id: string; name: string }[]; is_active: boolean; version_no: number;
  remark: string; state: string; can_manage: boolean;
};
export type DutyPayload = {
  org_id: string; duty_date: string; starts_at: string; ends_at: string;
  teacher_ids: string[]; is_active: boolean; remark: string; version_no?: number;
};
const base = "/api/education/dormitory/weekend-duties";
export const listDormDuties = (params: Record<string, unknown>) =>
  http.request<Result<{items: DormDuty[]; total: number}>>("get", base, { params });
export const dormDutyOptions = (org_id?: string) =>
  http.request<Result<{org_id: string; org_name: string; teachers: {id: string; name: string}[]}>>("get", `${base}/options`, {params: {org_id}});
export const saveDormDuty = (data: DutyPayload, id?: string) =>
  http.request<Result<DormDuty>>(id ? "put" : "post", id ? `${base}/${id}` : base, {data});
