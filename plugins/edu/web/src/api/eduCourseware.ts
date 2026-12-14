import { http } from "@/utils/http/index";
import type { WorkflowStarterChoices, WorkflowStartRequirements } from "@/api/workflowRuntime";
import type { FileItem } from "@plugins/edu/web/src/api/eduFile";

export type DataResult<T> = { code: number; message: string; data: T };
export type CoursewareFileType = "ppt" | "pdf" | "word" | "image" | "video";
export type CoursewareKnowledgeStatus = "unsynced" | "draft" | "review" | "syncing" | "synced" | "failed" | "uncertain" | "rejected";
export type CoursewareKnowledgeSync = { archived: number; drafts: number; failed: number; draft_reasons?: string[] };
export type CoursewareSlide = {
  eyebrow: string;
  title: string;
  body: string;
  points: string[];
};
export type CoursewareItem = {
  id: string;
  name: string;
  fileName: string;
  fileType: CoursewareFileType;
  extension: string;
  size: number;
  courseId: string;
  org_id: string;
  folder_id?: string | null;
  courseName: string;
  description: string;
  uploaderId: string;
  uploaderName: string;
  uploader_avatar_url?: string | null;
  uploadedAt: string;
  updated_at: string;
  sharedClassIds: string[];
  shared_user_count: number;
  inherited_share: boolean;
  pageCount: number;
  slides: CoursewareSlide[];
  canUpdate: boolean;
  canShare: boolean;
  canDelete: boolean;
  can_add_knowledge: boolean;
  knowledge_status: CoursewareKnowledgeStatus | null;
  knowledge_version_id: string | null;
};
export type CoursewareOption = { value: string; label: string };
export type CoursewareRecipient = { id: string; name: string; department_name?: string | null };
export type CoursewareExternalLink = {
  link_token: string;
  has_password: boolean;
  expires_at: string | null;
  is_recursive: boolean;
};
export type CoursewareMyShare = {
  id: string;
  name: string;
  folder: boolean;
  internal: boolean;
  link_token: string | null;
};
export type CoursewareFolder = {
  id: string;
  folder_name: string;
  parent_folder_id: string | null;
  course_id: string;
  org_id: string;
  course_name: string;
  can_manage: boolean;
  shared_class_count: number;
  shared_user_count: number;
  updated_at: string;
};
export type CoursewareClassOption = CoursewareOption & { grade: string; org_id: string };
export type CoursewareOptions = {
  courses: CoursewareOption[];
  classes: CoursewareClassOption[];
  canUpload: boolean;
  manageAll: boolean;
};
export type CoursewarePage = {
  list: CoursewareItem[];
  folders: CoursewareFolder[];
  total: number;
  page: number;
  pageSize: number;
  summary: {
    totalCount: number;
    totalSize: number;
    sharedCount: number;
    sharedClassCount: number;
  };
};

const baseUrl = "/api/education/courseware";

export const getCoursewareOptions = () =>
  http.request<DataResult<CoursewareOptions>>("get", `${baseUrl}/options`);

export const listCourseware = (params: Record<string, unknown>) =>
  http.request<DataResult<CoursewarePage>>("get", baseUrl, { params });

export const getCoursewareDetail = (id: string) =>
  http.request<DataResult<CoursewareItem>>("get", `${baseUrl}/${id}`);

/** 课件文件先经 /api/files（场景 courseware）直传，再提交课件信息与文件 ID。 */
export const uploadCourseware = (data: {
  name: string;
  course_id: string;
  description: string;
  file_id: string;
  folder_id?: string | null;
}) => http.request<DataResult<CoursewareItem & {
  knowledge_sync?: CoursewareKnowledgeSync;
}>>("post", baseUrl, { data, timeout: 120000 });

export const replaceCoursewareFile = (id: string, file_id: string) =>
  http.request<DataResult<{ id: string; knowledge_sync: CoursewareKnowledgeSync | null }>>("put", `${baseUrl}/${id}/file`, {
    data: { file_id }, timeout: 120000
  });

export const createCoursewareFolder = (data: { course_id: string; folder_name: string; parent_folder_id?: string | null }) =>
  http.request<DataResult<{ id: string }>>("post", `${baseUrl}/folders`, { data });

export const renameCoursewareFolder = (id: string, folder_name: string) =>
  http.request<DataResult<{ id: string; knowledge_sync: CoursewareKnowledgeSync | null }>>("put", `${baseUrl}/folders/${id}`, {
    data: { folder_name }, timeout: 120000
  });

export const deleteCoursewareFolder = (id: string) =>
  http.request<DataResult<{ deleted: boolean }>>("delete", `${baseUrl}/folders/${id}`);

export const moveCourseware = (id: string, folder_id: string | null) =>
  http.request<DataResult<{ id: string; folder_id: string | null; knowledge_sync: CoursewareKnowledgeSync | null }>>("put", `${baseUrl}/${id}/folder`, {
    data: { folder_id }, timeout: 120000
  });

export const updateCoursewareShares = (id: string, classIds: string[], userIds: string[]) =>
  http.request<DataResult<CoursewareItem>>("put", `${baseUrl}/${id}/shares`, {
    data: { class_ids: classIds, user_ids: userIds, preserve_unavailable: true }
  });

export const getCoursewareSharedUsers = (id: string) =>
  http.request<DataResult<CoursewareRecipient[]>>("get", `${baseUrl}/${id}/shared-users`);

const externalLinkPath = (id: string, folder: boolean) =>
  `${baseUrl}/${folder ? "folders/" : ""}${id}/external-link`;

export const getCoursewareExternalLink = (id: string, folder: boolean) =>
  http.request<DataResult<CoursewareExternalLink | null>>("get", externalLinkPath(id, folder));

export const publishCoursewareExternalLink = (id: string, password: string, folder: boolean) =>
  http.request<DataResult<CoursewareExternalLink>>("put", externalLinkPath(id, folder), {
    data: { password: password || null }
  });

export const revokeCoursewareExternalLink = (id: string, folder: boolean) =>
  http.request<DataResult<{ deleted: boolean }>>("delete", externalLinkPath(id, folder));

export const listMyCoursewareShares = (page: number, page_size: number) =>
  http.request<DataResult<{ list: CoursewareMyShare[]; total: number }>>("get", `${baseUrl}/my-shares`, {
    params: { page, page_size }
  });

export const revokeMyCoursewareShare = (row: CoursewareMyShare, channel: "internal" | "external") =>
  http.request<DataResult<{ deleted: boolean }>>("delete",
    `${baseUrl}/my-shares/${row.folder ? "folder" : "file"}/${row.id}/${channel}`
  );

export const coursewareExternalUrl = (token: string) =>
  new URL(`${baseUrl}/public/link#${token}`, window.location.origin).href;

export const searchCoursewareRecipients = (id: string, keyword: string) =>
  http.request<DataResult<CoursewareRecipient[]>>("get", `${baseUrl}/${id}/share-recipients`, { params: { keyword } });

export const getCoursewareFolderShares = (id: string) =>
  http.request<DataResult<{ classes: CoursewareClassOption[]; users: CoursewareRecipient[] }>>(
    "get", `${baseUrl}/folders/${id}/shares`
  );

export const updateCoursewareFolderShares = (id: string, class_ids: string[], user_ids: string[]) =>
  http.request<DataResult<{ id: string }>>("put", `${baseUrl}/folders/${id}/shares`, {
    data: { class_ids, user_ids }
  });

export const searchCoursewareFolderRecipients = (id: string, keyword: string) =>
  http.request<DataResult<CoursewareRecipient[]>>("get", `${baseUrl}/folders/${id}/share-recipients`, { params: { keyword } });

export const renameCourseware = (id: string, name: string) =>
  http.request<DataResult<{ id: string; name: string }>>("put", `${baseUrl}/${id}/name`, { data: { name } });

export const getCoursewareKnowledgeOptions = (id: string) =>
  http.request<DataResult<CoursewareOption[]>>("get", `${baseUrl}/${id}/knowledge-options`);

export const getCoursewareKnowledgeReviewRequirements = (id: string, baseId: string) =>
  http.request<DataResult<WorkflowStartRequirements | null>>(
    "get", `${baseUrl}/${id}/knowledge/${baseId}/review-requirements`
  );

export const addCoursewareToKnowledge = (id: string, knowledge_base_id: string, starter_choices: WorkflowStarterChoices) =>
  http.request<DataResult<{
    already_exists: boolean;
    status_code: string;
    publish_status_code?: string | null;
    submission_error?: string | null;
  }>>("post", `${baseUrl}/${id}/knowledge`, {
    data: { knowledge_base_id, starter_choices }, timeout: 120000
  });

export const deleteCourseware = (id: string) =>
  http.request<DataResult<{ deleted: boolean }>>("delete", `${baseUrl}/${id}`);

export const retryCoursewareKnowledgeSync = (id: string) =>
  http.request<DataResult<{ knowledge_sync: CoursewareKnowledgeSync }>>("post", `${baseUrl}/${id}/knowledge-sync`, { timeout: 120000 });

export const downloadCoursewareFolder = (id: string) =>
  http.request<Blob>("get", `${baseUrl}/folders/${id}/download`, { responseType: "blob", timeout: 0 });

/** 课件文件的临时签名下载链接（file_attachment）。 */
export const downloadCourseware = (id: string) =>
  http.request<DataResult<FileItem>>("get", `${baseUrl}/${id}/download`);

export function formatCoursewareSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024)
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 / 1024 / 1024).toFixed(1)} GB`;
}
