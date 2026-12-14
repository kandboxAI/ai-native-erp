import {
  discardFile,
  getFileUrl,
  uploadFile,
  type FileItem,
} from "@/api/systemFile";
import { http } from "@/utils/http";

type ApiResponse<T> = { code: number; message: string; data: T };
type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};
export type RepairImage = FileItem;
export type AssetDisposalOptions = {
  categories: Array<{ value: string; label: string }>;
  disposal_statuses: Array<{ value: string; label: string }>;
  disposal_methods: Array<{ value: string; label: string }>;
};
export type EquipmentDisposal = {
  id: string;
  org_id: string;
  asset_id: string | null;
  receiver_user_id: string | null;
  receiver_name: string | null;
  receiver_department_id: string | null;
  receiver_department_name: string | null;
  custody_event_id: string | null;
  handler_user_id: string | null;
  disposal_no: string;
  repair_order_id: string | null;
  source_repair_progress_id: string | null;
  source_repair_order_no: string | null;
  applicant_name_snapshot: string;
  device_name: string;
  category_code: string;
  asset_no: string | null;
  brand_model: string | null;
  department_name: string | null;
  location_detail: string;
  disposal_reason: string;
  assessment_note: string | null;
  remark: string | null;
  status_code: string;
  disposal_method_code: string | null;
  disposal_date: string | null;
  handler_name: string | null;
  disposal_note: string | null;
  disposed_at: string | null;
  voided_at: string | null;
  void_reason: string | null;
  version_no: number;
  created_at: string;
  updated_at: string;
  device_images: RepairImage[];
  disposal_images: RepairImage[];
};
export type DisposalSummary = {
  total: number;
  pending_disposal: number;
  disposed: number;
  voided: number;
};

type EquipmentDisposalFields = {
  device_name: string;
  category_code: string;
  asset_no: string | null;
  brand_model: string | null;
  department_name: string | null;
  location_detail: string;
  disposal_reason: string;
  assessment_note: string | null;
  remark: string | null;
};

export type CreateEquipmentDisposalPayload = EquipmentDisposalFields & {
  asset_id: string | null;
  receiver_user_id: string;
  image_ids: string[];
};

export type UpdateEquipmentDisposalPayload = EquipmentDisposalFields & {
  expected_version: number;
};

export type CompleteEquipmentDisposalPayload = {
  expected_version: number;
  disposal_method_code: string;
  disposal_date: string;
  handler_user_id: string;
  receiver_user_id?: string;
  disposal_note: string;
  image_ids: string[];
};

export type VoidEquipmentDisposalPayload = {
  expected_version: number;
  reason: string;
};

const base = "/api/asset-disposals";
export type DisposalAssignee = {
  id: string;
  name: string;
  department_id: string | null;
  department_name: string | null;
};
export const getDisposalAssigneeOptions = (params: {
  org_id?: string;
  keyword?: string;
  purpose: "receiver" | "handler";
  permission_key: "asset_disposal:create" | "asset_disposal:complete";
}) =>
  http.request<ApiResponse<DisposalAssignee[]>>(
    "get",
    `${base}/assignee-options`,
    { params },
  );
export const getEquipmentDisposalOptions = async () => {
  const result = await http.request<
    ApiResponse<{
      categories: AssetDisposalOptions["categories"];
      statuses: AssetDisposalOptions["disposal_statuses"];
      methods: AssetDisposalOptions["disposal_methods"];
    }>
  >("get", `${base}/options`);
  return {
    ...result,
    data: {
      categories: result.data.categories,
      disposal_statuses: result.data.statuses,
      disposal_methods: result.data.methods,
    },
  };
};
export const listEquipmentDisposals = (params: Record<string, unknown>) =>
  http.request<ApiResponse<PageResult<EquipmentDisposal>>>("get", base, {
    params,
  });
export const getEquipmentDisposalSummary = () =>
  http.request<ApiResponse<DisposalSummary>>("get", `${base}/summary`);
export const getEquipmentDisposal = (id: string) =>
  http.request<ApiResponse<EquipmentDisposal>>("get", `${base}/${id}`);
export const createEquipmentDisposal = (data: CreateEquipmentDisposalPayload) =>
  http.request<ApiResponse<EquipmentDisposal>>("post", base, { data });
export const updateEquipmentDisposal = (
  id: string,
  data: UpdateEquipmentDisposalPayload,
) =>
  http.request<ApiResponse<EquipmentDisposal>>("put", `${base}/${id}`, {
    data,
  });
export const completeEquipmentDisposal = (
  id: string,
  data: CompleteEquipmentDisposalPayload,
) =>
  http.request<ApiResponse<EquipmentDisposal>>(
    "post",
    `${base}/${id}/complete`,
    { data },
  );
export const voidEquipmentDisposal = (
  id: string,
  data: VoidEquipmentDisposalPayload,
) =>
  http.request<ApiResponse<EquipmentDisposal>>("post", `${base}/${id}/void`, {
    data,
  });
export const convertRepairToDisposal = (
  id: string,
  data: Record<string, unknown>,
) =>
  http.request<ApiResponse<EquipmentDisposal>>(
    "post",
    `${base}/from-repair/${id}`,
    { data },
  );
export const uploadDisposalImage = (
  file: File,
  scene: "asset_disposal_device" | "asset_disposal_result",
) => uploadFile(file, scene);
export const deletePendingRepairImage = discardFile;
export async function getRepairImageBlob(id: string) {
  const item = (await getFileUrl(id)).data;
  const response = await fetch(item.url);
  if (!response.ok) throw new Error("图片下载失败");
  return response.blob();
}
