import { getFileUrl, uploadFile } from "@plugins/edu/web/src/api/eduFile";
import { http } from "@/utils/http";

export type DataResult<T> = { code: number; message: string; data: T };
export type TeacherNode = {
  id: string;
  label: string;
  userId?: string | null;
  orgId?: string;
  departmentId?: string;
  children?: TeacherNode[];
};
export type LessonPlanOptions = {
  teacherTree: TeacherNode[];
  teacherIds: string[];
  canManage: boolean;
  canSubmit: boolean;
  canReview: boolean;
};
export type LessonPlanTask = {
  id: string;
  title: string;
  month: string;
  deadlineAt: string;
  statusCode: string;
  statusLabel: string;
  teacherCount: number;
  expectedCount: number;
  submittedCount: number;
  rejectedCount: number;
  pendingCount: number;
  teacherIds?: string[];
  snapshotAt?: string | null;
  publishedAt?: string | null;
  isPreviewPending?: boolean;
};
export type TeacherSummary = {
  assignmentId: string;
  teacherId: string;
  teacherName: string;
  departmentName: string;
  expectedCount: number;
  submittedCount: number;
  rejectedCount: number;
  pendingCount: number;
};
export type LessonPlanAttachment = {
  id: string;
  name: string;
  fileSize: number;
  contentType: string;
};
export type LessonPlanRequirement = {
  id: string;
  teacherId: string;
  teacherName: string;
  departmentName: string;
  lessonDate: string;
  weekday: number;
  courseName: string;
  className: string;
  slotName: string;
  consecutivePeriods: number;
  statusCode: string;
  statusLabel: string;
  submission?: {
    id: string;
    versionNo: number;
    statusCode: string;
    submittedAt: string;
    isLate?: boolean;
    note: string;
    reviewedAt?: string | null;
    rejectReason: string;
    attachments: LessonPlanAttachment[];
  } | null;
};

const url = "/api/education/lesson-plan-check";
const taskTimeout = 120000;

function camelize(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(camelize);
  if (!value || typeof value !== "object") return value;
  return Object.fromEntries(
    Object.entries(value).map(([key, item]) => [
      key.replace(/_([a-z])/g, (_, letter: string) => letter.toUpperCase()),
      camelize(item),
    ]),
  );
}

async function adapt<T>(request: Promise<DataResult<unknown>>) {
  const result = await request;
  return { ...result, data: camelize(result.data) as T };
}

export const getLessonPlanOptions = () =>
  adapt<LessonPlanOptions>(http.request("get", `${url}/options`));
export const listLessonPlanTasks = (params: Record<string, unknown>) =>
  adapt<{ list: LessonPlanTask[]; total: number }>(
    http.request("get", `${url}/tasks`, { params, timeout: taskTimeout }),
  );
export const createLessonPlanTask = (data: Record<string, unknown>) =>
  adapt<LessonPlanTask>(
    http.request("post", `${url}/tasks`, { data, timeout: taskTimeout }),
  );
export const updateLessonPlanTask = (
  id: string,
  data: Record<string, unknown>,
) =>
  adapt<LessonPlanTask>(
    http.request("put", `${url}/tasks/${id}`, { data, timeout: taskTimeout }),
  );
export const deleteLessonPlanTask = (id: string) =>
  http.request<DataResult<{ deleted: boolean }>>(
    "delete",
    `${url}/tasks/${id}`,
  );
export const publishLessonPlanTask = (id: string) =>
  adapt<LessonPlanTask>(
    http.request("post", `${url}/tasks/${id}/publish`, {
      timeout: taskTimeout,
    }),
  );
export const getLessonPlanTask = (id: string) =>
  adapt<LessonPlanTask & { teachers: TeacherSummary[] }>(
    http.request("get", `${url}/tasks/${id}`, { timeout: taskTimeout }),
  );
export const listLessonPlanRequirements = (
  id: string,
  params: Record<string, unknown>,
) =>
  adapt<{ list: LessonPlanRequirement[]; total: number }>(
    http.request("get", `${url}/tasks/${id}/requirements`, { params }),
  );
export async function submitLessonPlan(id: string, data: FormData) {
  const files = data
    .getAll("files")
    .filter((item) => item instanceof File) as File[];
  const attachmentIds: string[] = [];
  for (const file of files) {
    attachmentIds.push((await uploadFile(file, "lesson_plan_submission")).id);
  }
  return http.request<DataResult<{ submitted: boolean }>>(
    "post",
    `${url}/requirements/${id}/submissions`,
    {
      data: {
        attachment_ids: attachmentIds,
        note: String(data.get("note") || ""),
      },
    },
  );
}
export const rejectLessonPlan = (id: string, reason: string) =>
  http.request<DataResult<{ rejected: boolean }>>(
    "post",
    `${url}/submissions/${id}/reject`,
    { data: { reason } },
  );
export async function downloadLessonPlanAttachment(id: string) {
  const file = (await getFileUrl(id)).data;
  const response = await fetch(file.url);
  if (!response.ok) throw new Error("附件下载失败");
  return response.blob();
}
