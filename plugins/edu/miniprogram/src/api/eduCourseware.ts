import { requestApi } from "@/api/client";
import type { CoursewareFileType, CoursewareItem } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

/**
 * 课件云盘：读取本人上传或班级共享的课件；上传复用管理端接口与附件契约。
 *
 * 走移动端专用接口 `/api/education/courseware/mobile/*`（权限 `courseware:mobile`）。
 * 可见范围由后端按本人上传、个人分享和相关班级分享计算。
 *
 * ⚠️ 不要改用 PC 端的 `/api/education/courseware/*`：那条路依赖 `courseware:list`
 * 的数据范围，self → `created_by == user_id`、related → `uploader_user_id == user_id`，
 * 学生与家长都会得到空列表。
 */

/** 后端返回的原始行（camelCase，与 `courseware_service._mobile_item` 一致）。 */
export type CoursewareRow = {
  id: string;
  name: string;
  fileName: string;
  fileType: string;
  extension: string;
  size: number;
  courseId: string;
  courseName: string;
  description: string;
  uploaderName: string;
  uploadedAt: string;
  myClassNames: string[];
  canShare?: boolean;
};

export type Paged<T> = { list: T[]; total: number; page: number; pageSize: number };
export type CoursewareFolder = {
  id: string;
  folder_name: string;
  parent_folder_id: string | null;
  course_id: string;
  course_name: string;
  can_manage: boolean;
};

/** 后端 `page_size` 上限 100，别写 200 / 500。 */
export const COURSEWARE_PAGE_MAX = 100;

const base = "/api/education/courseware/mobile";
const managementPath = "/api/education/courseware";

export const getCoursewareUploadOptions = () =>
  requestApi<{ courses: { value: string; label: string }[]; canUpload: boolean }>({
    path: `${managementPath}/options`,
  });

export const createCourseware = (data: { name: string; course_id: string; description: string; file_id: string; folder_id?: string | null }) =>
  requestApi<{ id: string; knowledge_sync?: { archived: number; drafts: number; failed: number } }>({
    path: managementPath, method: "POST", data, timeout: 120000,
  });

export type ShareClass = { value: string; label: string; grade: string; org_id: string };
export const getCoursewareShareOptions = async (id: string) => {
  const [options, detail] = await Promise.all([
    requestApi<{ classes: ShareClass[] }>({ path: `${managementPath}/options` }),
    requestApi<{ org_id: string; sharedClassIds: string[]; canShare: boolean }>({ path: `${managementPath}/${encodeURIComponent(id)}` }),
  ]);
  if (!detail.canShare) throw new Error("当前账号无权分享此课件");
  return { classes: options.classes.filter((item) => item.org_id === detail.org_id), sharedIds: detail.sharedClassIds };
};

export const shareCourseware = (id: string, classIds: string[]) => requestApi({
  path: `${managementPath}/${encodeURIComponent(id)}/shares`, method: "PUT",
  data: { class_ids: classIds, preserve_unavailable: true },
});

const FILE_TYPES: CoursewareFileType[] = ["ppt", "pdf", "word", "image", "video"];

function fileTypeOf(value: string): CoursewareFileType {
  return (FILE_TYPES as string[]).includes(value)
    ? (value as CoursewareFileType)
    : "word";
}

/** 字节数转 label，与 PC 端显示口径一致（1024 进制，保留一位小数）。 */
export function sizeLabel(bytes: number): string {
  const num = Number(bytes) || 0;
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  if (num < 1024 * 1024 * 1024) return `${(num / 1024 / 1024).toFixed(1)} MB`;
  return `${(num / 1024 / 1024 / 1024).toFixed(1)} GB`;
}

/**
 * ISO 时间戳 → `YYYY-MM-DD HH:mm`。
 * 列表页用 `publishedAt.slice(5, 16)` 取「月-日 时:分」，所以这里必须是本地可读的固定宽度格式，
 * 直接把 ISO 字符串丢过去会得到 `09-26T15:32` 这种带 T 的脏串。
 */
export function formatStamp(value: string): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  const pad = (input: number) => String(input).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** 后端行 → 页面使用的 `CoursewareItem`（保持页面字段命名不变）。 */
export function toCoursewareItem(row: CoursewareRow): CoursewareItem {
  return {
    id: row.id,
    title: row.name,
    fileName: row.fileName,
    fileType: fileTypeOf(row.fileType),
    extension: row.extension,
    sizeLabel: sizeLabel(row.size),
    courseName: row.courseName,
    teacherName: row.uploaderName,
    classNames: row.myClassNames || [],
    canShare: row.canShare,
    publishedAt: formatStamp(row.uploadedAt),
    description: row.description || "",
  };
}

/** 我的课件列表；后端已按本人/子女班级收窄。 */
export const listMyCourseware = (params?: {
  page?: number;
  page_size?: number;
  keyword?: string;
  course_id?: string;
  folder_id?: string;
  file_type?: string;
}) =>
  requestApi<Paged<CoursewareRow> & { folders: CoursewareFolder[] }>({
    path: `${base}/mine`,
    data: { page: 1, page_size: COURSEWARE_PAGE_MAX, ...params },
  }).then((data) => ({
    list: (data.list || []).map(toCoursewareItem),
    folders: data.folders || [],
    total: data.total || 0,
    page: data.page || 1,
    pageSize: data.pageSize || COURSEWARE_PAGE_MAX,
  }));

/** 课件详情（真实文件信息；预览地址由 `coursewareDownload` 按需签发）。 */
export const coursewareDetail = (id: string) =>
  requestApi<CoursewareRow>({
    path: `${base}/${encodeURIComponent(id)}`,
  }).then(toCoursewareItem);

/** 课件文件的临时签名下载链接（有效期约 10 分钟，随取随用）。 */
export const coursewareDownload = (id: string) =>
  requestApi<{ id: string; name: string; url: string; file_size: number }>({
    path: `${base}/${encodeURIComponent(id)}/download`,
  });
