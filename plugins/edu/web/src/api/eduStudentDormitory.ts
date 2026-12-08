import { http } from "@/utils/http";
import type { EducationImportResult } from "./education";

export type DormView =
  "overview" | "records" | "adjustments" | "stays" | "checks" | "absences";
export type DormRow = Record<string, any>;
type Response<T> = { code: number; message: string; data: T };
export type DormOptions = {
  rooms: DormRow[];
  classes: Array<{
    value: string;
    label: string;
    teacher: string;
    teacher_id: string;
  }>;
  teachers: Array<{ value: string; label: string }>;
};
const base = "/api/education/dormitory";
export const dormImportTemplate = () =>
  http.request<Blob>("get", `${base}/import/template`, {
    responseType: "blob"
  });
export const dormImport = (file: File) => {
  const data = new FormData();
  data.append("file", file);
  return http.request<Response<EducationImportResult>>(
    "post",
    `${base}/import`,
    { data }
  );
};
export const dormCheckInImportTemplate = () =>
  http.request<Blob>("get", `${base}/assignments/import/template`, {
    responseType: "blob"
  });
export const dormCheckInImport = (file: File) => {
  const data = new FormData();
  data.append("file", file);
  return http.request<Response<EducationImportResult>>(
    "post",
    `${base}/assignments/import`,
    { data }
  );
};
const compact = (params: DormRow) =>
  Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== "" && v != null)
  );
export const dormOptions = (purpose?: "stay") =>
  http.request<Response<DormOptions>>("get", `${base}/options`, { params: { purpose } });
export const dormStudents = (keyword = "", forCheckin = false, purpose?: "stay") =>
  http.request<Response<DormRow[]>>("get", `${base}/students`, {
    params: { keyword, for_checkin: forCheckin || undefined, purpose }
  });
export const dormList = (kind: string, params: DormRow) =>
  http.request<Response<{ items: DormRow[]; total: number }>>(
    "get",
    `${base}/${kind}`,
    { params: compact(params) }
  );
export const dormRoster = (id: string, date: string) =>
  http.request<Response<DormRow[]>>("get", `${base}/rooms/${id}/roster`, {
    params: { date }
  });
export const dormCheck = (id: string) =>
  http.request<Response<DormRow>>("get", `${base}/checks/${id}`);
export const dormSave = (
  path: string,
  data: DormRow,
  method: "post" | "put" = "post"
) => http.request<Response<DormRow>>(method, `${base}/${path}`, { data });
export const dormWrite = (path: string, data: DormRow) =>
  dormSave(path, data);
export const dormRemove = (path: string) =>
  http.request<Response<DormRow>>("delete", `${base}/${path}`);
export const dormCancelStay = (id: string) =>
  http.request<Response<DormRow>>("delete", `${base}/stays/${id}`);
