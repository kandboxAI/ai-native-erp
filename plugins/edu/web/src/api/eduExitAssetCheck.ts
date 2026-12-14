import { http } from "@/utils/http";
import type { FileItem } from "@/api/systemFile";

type ApiResponse<T> = { code: number; message: string; data: T };
type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type ExitAssetCheckLine = {
  id: string;
  source_code: "template" | "inventory_lend" | "manual" | "dorm_shared";
  source_id: string | null;
  category_code: string;
  item_no_snapshot: string | null;
  item_name_snapshot: string;
  specification_snapshot: string | null;
  quantity: string;
  unit_name_snapshot: string;
  result_code:
    "pending" | "returned" | "normal" | "damaged" | "missing" | "waived";
  is_blocking: boolean;
  note: string | null;
};

export type ExitAssetCheck = {
  id: string;
  exit_id: string;
  student_id: string;
  student_name: string;
  student_no: string;
  class_name_snapshot: string | null;
  dorm_room_snapshot: string | null;
  has_dormitory_assignment: boolean;
  status_code: string;
  result_code: string | null;
  inspection_note: string | null;
  version_no: number;
  lines: ExitAssetCheckLine[];
  photos: FileItem[];
  actions: Array<Record<string, unknown>>;
};

export const listExitAssetChecks = (params: Record<string, unknown>) =>
  http.request<ApiResponse<PageResult<ExitAssetCheck>>>(
    "get",
    "/api/education/student-exit-asset-checks",
    { params }
  );

export const getExitAssetCheck = (id: string) =>
  http.request<ApiResponse<ExitAssetCheck>>(
    "get",
    `/api/education/student-exit-asset-checks/${id}`
  );

export const addExitAssetCheckLine = (
  id: string,
  data: Record<string, unknown>
) =>
  http.request<ApiResponse<ExitAssetCheck>>(
    "post",
    `/api/education/student-exit-asset-checks/${id}/manual-lines`,
    { data }
  );

export const inspectExitAssetCheck = (
  id: string,
  data: Record<string, unknown>
) =>
  http.request<ApiResponse<ExitAssetCheck>>(
    "post",
    `/api/education/student-exit-asset-checks/${id}/inspect`,
    { data }
  );
