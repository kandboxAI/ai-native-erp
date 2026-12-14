import { http } from "@/utils/http/index";
import type { FileItem } from "@plugins/edu/web/src/api/eduFile";

type ApiResponse<T> = { code: number; message: string; data: T };
export type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type RepairProgress = {
  id: string;
  event_type_code: string;
  from_status_code: string | null;
  to_status_code: string | null;
  note: string;
  images: RepairImage[];
  operator_name_snapshot: string;
  created_at: string;
};

/** 报修照片（file_attachment）；url 是临时签名下载链接。 */
export type RepairImage = FileItem;

export type RepairOrder = {
  id: string;
  org_id: string;
  order_no: string;
  reporter_user_id: string;
  reporter_name_snapshot: string;
  reporter_department_name_snapshot: string | null;
  device_name: string;
  category_code: string;
  asset_no: string | null;
  campus_name: string | null;
  building_name: string | null;
  room_name: string | null;
  location_detail: string;
  fault_description: string;
  urgency_code: string;
  contact_name: string;
  contact_phone: string;
  report_images: RepairImage[];
  status_code: string;
  processing_mode_code: string;
  handler_name: string | null;
  accepted_at: string | null;
  expected_completed_at: string | null;
  outsource_unit: string | null;
  outsource_person?: string | null;
  outsource_phone?: string | null;
  outsourced_at: string | null;
  outsource_reason: string | null;
  outsource_cost: number | null;
  completion_note: string | null;
  completion_images: RepairImage[];
  submitted_for_acceptance_at: string | null;
  completed_at: string | null;
  cancel_reason: string | null;
  reject_reason: string | null;
  version_no: number;
  created_at: string;
  updated_at: string;
  overdue: boolean;
  progress: RepairProgress[];
};

export type RepairOptions = {
  sources?: Array<{ value: string; label: string }>;
  categories: Array<{ value: string; label: string }>;
  urgencies: Array<{ value: string; label: string }>;
  statuses: Array<{ value: string; label: string }>;
};

export type RepairSummary = {
  total: number;
  pending: number;
  processing: number;
  pending_acceptance: number;
  overdue: number;
  completed: number;
};

export const listRepairOrders = (params: Record<string, any>) =>
  http.request<ApiResponse<PageResult<RepairOrder>>>(
    "get",
    "/api/repair_order/list",
    { params }
  );

export const getRepairOrder = (id: string) =>
  http.request<ApiResponse<RepairOrder>>(
    "get",
    `/api/repair_order/detail/${id}`
  );

export const getRepairOptions = () =>
  http.request<ApiResponse<RepairOptions>>("get", "/api/repair_order/options");

export const getRepairSummary = () =>
  http.request<ApiResponse<RepairSummary>>("get", "/api/repair_order/summary");

const postAction = (action: string, id: string, data: Record<string, any>) =>
  http.request<ApiResponse<RepairOrder>>(
    "post",
    `/api/repair_order/${action}/${id}`,
    { data }
  );

export const acceptRepairOrder = (id: string, data: Record<string, any>) =>
  postAction("accept", id, data);
export const addRepairProgress = (id: string, data: Record<string, any>) =>
  postAction("progress", id, data);
export const outsourceRepairOrder = (id: string, data: Record<string, any>) =>
  postAction("outsource", id, data);
export const submitRepairAcceptance = (id: string, data: Record<string, any>) =>
  postAction("submit-acceptance", id, data);
export const rejectRepairOrder = (id: string, data: Record<string, any>) =>
  postAction("reject", id, data);
export const acceptRepairResult = (id: string, data: Record<string, any>) =>
  postAction("reporter-accept", id, data);
export const rejectRepairResult = (id: string, data: Record<string, any>) =>
  postAction("reporter-reject", id, data);
