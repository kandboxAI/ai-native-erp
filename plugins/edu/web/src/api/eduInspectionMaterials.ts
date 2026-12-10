import { http } from "@/utils/http";
import type {
  InspectionCategory,
  InspectionMaterial,
  InspectionTask,
  InspectionTaskInput,
  InspectionTemplate
} from "@plugins/edu/web/src/views/education/inspection-materials/types";

export type DataResult<T> = { code: number; message: string; data: T };

export type InspectionTaskPage = {
  list: InspectionTask[];
  total: number;
  page: number;
  pageSize: number;
  summary: {
    total: number;
    active: number;
    pendingConfirm: number;
    archived: number;
    missingMaterials: number;
  };
};

/** 模板保存载荷（前端结构 → 后端 CategoryInput/IndicatorInput/MaterialDef）。 */
export type TemplateSavePayload = {
  name: string;
  inspection_type_code: string;
  version: string;
  is_enabled: boolean;
  description: string;
  categories: Array<{
    id?: string;
    indicator_code: string;
    indicator_name: string;
    description: string;
    color: string;
    is_enabled: boolean;
    indicators: Array<{
      id?: string;
      indicator_code: string;
      indicator_name: string;
      requirement: string;
      responsible_dept: string;
      responsible_person: string;
      is_enabled: boolean;
      materials: Array<{
        title: string;
        file_type_code: string;
        is_required: boolean;
      }>;
    }>;
  }>;
};

const templatesUrl = "/api/education/inspection-templates";
const tasksUrl = "/api/education/inspection-tasks";

/** multipart 请求：不设置 Content-Type，交给浏览器带上 boundary。 */
const multipartConfig = {
  timeout: 0,
  transformRequest: [
    (body: FormData, headers: Record<string, unknown>) => {
      delete headers["Content-Type"];
      return body;
    }
  ]
};

export function isOk(res: { code?: number } | undefined | null) {
  return !!res && res.code === 0;
}

// ───────── 模板 ─────────
export const listInspectionTemplates = () =>
  http.request<DataResult<InspectionTemplate[]>>("get", templatesUrl);

export const createInspectionTemplate = (data: TemplateSavePayload) =>
  http.request<DataResult<InspectionTemplate>>("post", templatesUrl, { data });

export const updateInspectionTemplate = (
  id: string,
  data: TemplateSavePayload
) =>
  http.request<DataResult<InspectionTemplate>>("put", `${templatesUrl}/${id}`, {
    data
  });

export const copyInspectionTemplate = (id: string) =>
  http.request<DataResult<InspectionTemplate>>(
    "post",
    `${templatesUrl}/${id}/copy`
  );

export const deleteInspectionTemplate = (id: string) =>
  http.request<DataResult<{ deleted: boolean }>>(
    "delete",
    `${templatesUrl}/${id}`
  );

// ───────── 任务 ─────────
export const listInspectionTasks = (params: Record<string, unknown> = {}) =>
  http.request<DataResult<InspectionTaskPage>>("get", tasksUrl, { params });

export const getInspectionTask = (id: string) =>
  http.request<DataResult<InspectionTask>>("get", `${tasksUrl}/${id}`);

export const createInspectionTask = (data: {
  name: string;
  inspection_type_code: string;
  template_id?: string;
  academic_term?: string;
  inspection_date?: string;
  issuer?: string;
  owner?: string;
  departments?: string[];
  remark?: string;
}) => http.request<DataResult<InspectionTask>>("post", tasksUrl, { data });

export const confirmInspectionTask = (id: string) =>
  http.request<DataResult<InspectionTask>>("post", `${tasksUrl}/${id}/confirm`);

export const archiveInspectionTask = (id: string) =>
  http.request<DataResult<InspectionTask>>("post", `${tasksUrl}/${id}/archive`);

export const exportInspectionTask = (id: string) =>
  http.request<Blob>("post", `${tasksUrl}/${id}/export`, {
    responseType: "blob",
    timeout: 0
  });

// ───────── 材料 ─────────
export const uploadInspectionMaterial = (
  taskId: string,
  payload: {
    title: string;
    indicatorId?: string;
    materialId?: string;
    isRequired?: boolean;
    file: File;
  }
) => {
  const form = new FormData();
  form.append("title", payload.title);
  if (payload.indicatorId) form.append("indicator_id", payload.indicatorId);
  if (payload.materialId) form.append("material_id", payload.materialId);
  form.append("is_required", String(!!payload.isRequired));
  form.append("file", payload.file);
  return http.request<DataResult<InspectionTask>>(
    "post",
    `${tasksUrl}/${taskId}/materials`,
    { data: form, ...multipartConfig }
  );
};

export const updateInspectionMaterial = (
  taskId: string,
  materialId: string,
  data: { title?: string; summary?: string; content?: string }
) =>
  http.request<DataResult<InspectionTask>>(
    "patch",
    `${tasksUrl}/${taskId}/materials/${materialId}`,
    { data }
  );

export const confirmInspectionMaterial = (taskId: string, materialId: string) =>
  http.request<DataResult<InspectionTask>>(
    "post",
    `${tasksUrl}/${taskId}/materials/${materialId}/confirm`
  );

export const deleteInspectionMaterial = (taskId: string, materialId: string) =>
  http.request<DataResult<InspectionTask>>(
    "delete",
    `${tasksUrl}/${taskId}/materials/${materialId}`
  );

export const downloadInspectionMaterial = (
  taskId: string,
  materialId: string
) =>
  http.request<Blob>(
    "get",
    `${tasksUrl}/${taskId}/materials/${materialId}/download`,
    { responseType: "blob", timeout: 0 }
  );

export const previewInspectionMaterial = (taskId: string, materialId: string) =>
  http.request<DataResult<{ text: string; notice: string }>>(
    "get",
    `${tasksUrl}/${taskId}/materials/${materialId}/preview`
  );

export type {
  InspectionCategory,
  InspectionMaterial,
  InspectionTask,
  InspectionTaskInput,
  InspectionTemplate
};
