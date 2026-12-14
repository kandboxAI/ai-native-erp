import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
import { requestApi } from "@/api/client";
import { discardFile, fileUrl, uploadPhoto, type FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";

export type RepairOption = { value: string; label: string };
export type RepairProgress = {
  id: string;
  event_type_code: string;
  from_status_code?: string | null;
  to_status_code?: string | null;
  note: string;
  images: RepairImage[];
  operator_name_snapshot: string;
  created_at: string;
};
export type RepairImage = FileItem;
export type RepairUploadItem = {
  key: string;
  localPath: string;
  attachment?: { id: string };
  status: "pending" | "uploading" | "ready" | "failed";
  progress: number;
  error?: string;
};
export type RepairOrder = {
  id: string;
  order_no: string;
  reporter_user_id: string;
  reporter_name_snapshot: string;
  reporter_department_name_snapshot?: string | null;
  device_name: string;
  category_code: string;
  asset_id?: string | null;
  asset_no?: string | null;
  campus_name?: string | null;
  building_name?: string | null;
  room_name?: string | null;
  location_detail: string;
  fault_description: string;
  urgency_code: string;
  contact_name: string;
  contact_phone: string;
  report_images: RepairImage[];
  status_code: string;
  processing_mode_code: string;
  handler_name?: string | null;
  accepted_at?: string | null;
  expected_completed_at?: string | null;
  outsource_unit?: string | null;
  outsource_person?: string | null;
  outsource_phone?: string | null;
  outsource_reason?: string | null;
  outsource_cost?: number | null;
  completion_note?: string | null;
  completion_images: RepairImage[];
  completed_at?: string | null;
  cancel_reason?: string | null;
  reject_reason?: string | null;
  version_no: number;
  created_at: string;
  overdue: boolean;
  progress: RepairProgress[];
};
export type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};
export type RepairOptions = {
  categories: RepairOption[];
  urgencies: RepairOption[];
  statuses: RepairOption[];
};
export type RepairAssetOption = {
  id: string;
  asset_no: string;
  device_name: string;
  category_code: string | null;
  location_detail: string;
};
export type RepairFormContext = {
  contact: { contact_name: string; contact_phone: string };
  campus_name: string;
};
export type RepairOrderSubmit = {
  asset_id?: string;
  device_name?: string;
  category_code?: string;
  location_detail?: string;
  location_note?: string;
  fault_description: string;
  urgency_code: string;
  contact_name: string;
  contact_phone: string;
  report_image_ids: string[];
};

export const repairStatusLabels: Record<string, string> = {
  pending: "待受理",
  processing: "处理中",
  outsourced: "外派处理中",
  pending_acceptance: "待验收",
  completed: "已完成",
  cancelled: "已撤销",
  rejected: "已驳回",
  scrapped: "已转报废",
};
export const repairStatusLabel = (value?: string) =>
  repairStatusLabels[value || ""] || value || "未知";

export const getRepairOptions = () =>
  requestApi<RepairOptions>({ path: "/api/repair_order/options" });

export const getRepairFormContext = () =>
  requestApi<RepairFormContext>({ path: "/api/repair_order/form-context" });

export const listRepairAssets = (params: { keyword?: string; page: number; page_size: number }) =>
  requestApi<PageResult<RepairAssetOption>>({ path: "/api/repair_order/asset-options", data: compactQuery(params) });

export const listMyRepairOrders = (params: Record<string, any> = {}) =>
  requestApi<PageResult<RepairOrder>>({
    path: "/api/repair_order/mine",
    data: compactQuery(params),
  });

export const listManagedRepairOrders = (params: Record<string, any> = {}) =>
  requestApi<PageResult<RepairOrder>>({
    path: "/api/repair_order/list",
    data: compactQuery(params),
  });

export const getRepairOrder = (id: string) =>
  requestApi<RepairOrder>({ path: `/api/repair_order/detail/${id}` });

export const createRepairOrder = (data: RepairOrderSubmit) =>
  requestApi<RepairOrder>({
    method: "POST",
    path: "/api/repair_order/create",
    data,
  });

const action = (name: string, id: string, data: Record<string, any>) =>
  requestApi<RepairOrder>({
    method: "POST",
    path: `/api/repair_order/${name}/${id}`,
    data,
  });

export const cancelRepairOrder = (id: string, reason = "") =>
  action("cancel", id, { reason: reason || null });
export const acceptRepairOrder = (id: string, data: Record<string, any>) =>
  action("accept", id, data);
export const addRepairProgress = (id: string, data: Record<string, any>) =>
  action("progress", id, data);
export const outsourceRepairOrder = (id: string, data: Record<string, any>) =>
  action("outsource", id, data);
export const submitRepairAcceptance = (
  id: string,
  data: Record<string, any>,
) => action("submit-acceptance", id, data);
export const acceptRepairResult = (id: string, data: Record<string, any>) =>
  action("reporter-accept", id, data);
export const rejectRepairResult = (id: string, data: Record<string, any>) =>
  action("reporter-reject", id, data);
export const rejectRepairOrder = (id: string, data: Record<string, any>) =>
  action("reject", id, data);

export type RepairScene = "repair_report" | "repair_progress" | "repair_completion";
export const REPAIR_IMAGE_MAX_MB = 10;
const REPAIR_IMAGE_MAX_BYTES = REPAIR_IMAGE_MAX_MB * 1024 * 1024;

/** 上传一张报修照片（直传文件模块），返回文件 ID。 */
export const uploadRepairImage = async (filePath: string, scene: RepairScene) => ({
  id: await uploadPhoto(filePath, scene, undefined, REPAIR_IMAGE_MAX_BYTES),
});

export const deletePendingRepairImage = discardFile;

/** 照片的临时签名地址（工单详情已带 url）。 */
export const repairImageUrl = (image: RepairImage) => fileUrl(image.url);
