import { http } from "@/utils/http";
type Result<T> = { code: number; message: string; data: T };
export type CheckRow = Record<string, any> & { id: string };
export type CheckItem = {
  id: string;
  display_title: string;
  is_completed: boolean;
  is_pending?: boolean;
  reason: string;
  source_path: string;
  task_id: string | null;
  owner_user_id: string | null;
  owner_name: string | null;
  owner_error: string | null;
};
export type CheckOptions = {
  org_id: string;
  organizations: { id: string; name: string }[];
  users: { id: string; name: string }[];
  reviewer_ids: string[];
  owner_ids: string[];
  sources: { key: string; name: string; rule: string }[];
};
const base = "/api/education/teaching-checks";
export const checkOptions = (org_id?: string) =>
  http.request<Result<CheckOptions>>("get", `${base}/options`, {
    params: { org_id },
    timeout: 120000,
  });
export const checkBatches = (params: Record<string, unknown>) =>
  http.request<Result<{ list: CheckRow[]; total: number }>>(
    "get",
    `${base}/batches`,
    { params },
  );
export const generateCheck = (data: Record<string, unknown>) =>
  http.request<Result<CheckRow>>("post", `${base}/batches`, {
    data,
    timeout: 120000,
  });
export const checkBatch = (id: string) =>
  http.request<Result<CheckRow>>("get", `${base}/batches/${id}`);
export const checkItems = (id: string, params: Record<string, unknown>) =>
  http.request<Result<{ list: CheckItem[]; total: number }>>(
    "get",
    `${base}/sources/${id}/items`,
    { params },
  );
export const rectificationTasks = (params: Record<string, unknown>) =>
  http.request<Result<{ list: CheckRow[]; total: number }>>(
    "get",
    `${base}/tasks`,
    { params },
  );
export const createRectification = (data: Record<string, unknown>) =>
  http.request<Result<CheckRow>>("post", `${base}/tasks`, {
    data,
    timeout: 120000,
  });
export const rectification = (id: string) =>
  http.request<Result<CheckRow>>("get", `${base}/tasks/${id}`);
export const actRectification = (id: string, data: Record<string, unknown>) =>
  http.request<Result<CheckRow>>("post", `${base}/tasks/${id}/actions`, {
    data,
    timeout: 120000,
  });

export const deleteCheckBatch = (id: string) =>
  http.request<Result<{ deleted: boolean }>>("delete", `${base}/batches/${id}`);
