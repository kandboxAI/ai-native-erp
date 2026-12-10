import { getFileUrl } from "@plugins/edu/web/src/api/eduFile";
import { http } from "@/utils/http";

export type DataResult<T> = { code: number; message: string; data: T };
export type HomeworkOffering = {
  id: string;
  courseName: string;
  className: string;
  termName: string;
  label: string;
};
export type HomeworkOptions = {
  canSelectTeacher?: boolean;
  teachers?: { value: string; label: string }[];
  offerings: HomeworkOffering[];
  canManage: boolean;
  canSubmit: boolean;
  canReview: boolean;
};
export type HomeworkTask = {
  lessonDate?: string | null;
  lessonStartsAt?: string | null;
  lessonEndsAt?: string | null;
  id: string;
  isClosed: boolean;
  correctionEnabled: boolean;
  correctionHours?: number;
  lateFirstAllowed: boolean;
  lateFirstCount?: number;
  correctionPendingCount?: number;
  correctionCompletedCount?: number;
  overdueCorrectionRoundCount?: number;
  title: string;
  description?: string;
  courseName: string;
  className: string;
  teacherName: string;
  deadlineAt: string;
  statusCode: string;
  statusLabel: string;
  studentCount: number;
  submittedCount: number;
  reviewedCount: number;
  pendingCount: number;
  myRecipientId?: string | null;
  myStatus?: string | null;
  myStatusLabel?: string | null;
};
export type HomeworkAttachment = {
  id: string;
  name: string;
  fileSize: number;
  contentType: string;
};
export type HomeworkCorrection = {
  id: string;
  roundNo: number;
  submissionId: string;
  reason: string;
  returnedAt: string;
  deadlineAt: string;
  resubmissionId?: string | null;
  state: "pending" | "resubmitted" | "completed";
  isOverdue: boolean;
  noticePending: boolean;
};
export type HomeworkRecipient = {
  id: string;
  studentId: string;
  studentNo: string;
  studentName: string;
  statusCode: string;
  statusLabel: string;
  isSampled: boolean;
  correction?: HomeworkCorrection | null;
  canSubmit: boolean;
  submitBlockReason: string;
  isLateFirst: boolean;
  submission?: {
    id: string;
    versionNo: number;
    note: string;
    submittedAt: string;
    reviewedAt?: string | null;
    comment: string;
    scoreLevelCode: string;
    attachments: HomeworkAttachment[];
  } | null;
};

const url = "/api/education/homework-collection";
export type HomeworkLesson = {
  lessonKey: string;
  entryId: string;
  offeringId: string;
  lessonDate: string;
  startsAt: string;
  endsAt: string;
  label: string;
};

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

export const getHomeworkOptions = () =>
  adapt<HomeworkOptions>(http.request("get", `${url}/options`));
export const getHomeworkLessons = (day: string, teacherId?: string) =>
  adapt<{ list: HomeworkLesson[] }>(
    http.request("get", `${url}/lesson-options`, {
      params: { day, ...(teacherId ? { teacher_id: teacherId } : {}) },
      timeout: 120000,
    }),
  );
export const listHomeworkTasks = (params: Record<string, unknown>) =>
  adapt<{ list: HomeworkTask[]; total: number }>(
    http.request("get", `${url}/tasks`, { params }),
  );
export const getHomeworkTask = (id: string) =>
  adapt<HomeworkTask>(http.request("get", `${url}/tasks/${id}`));
export const createHomeworkTask = (data: Record<string, unknown>) =>
  adapt<HomeworkTask>(http.request("post", `${url}/tasks`, { data }));
export const listHomeworkRecipients = (
  id: string,
  params: Record<string, unknown>,
) =>
  adapt<{ list: HomeworkRecipient[]; total: number }>(
    http.request("get", `${url}/tasks/${id}/recipients`, { params }),
  );
export const reviewHomework = (
  id: string,
  data: { comment: string; score_level_code?: string },
) =>
  http.request<DataResult<{ reviewed: boolean }>>(
    "post",
    `${url}/submissions/${id}/review`,
    { data },
  );
export const setHomeworkSampled = (id: string, isSampled: boolean) =>
  http.request<DataResult<{ is_sampled: boolean }>>(
    "put",
    `${url}/recipients/${id}/sampled`,
    { data: { is_sampled: isSampled } },
  );
export async function downloadHomeworkAttachment(id: string) {
  const file = (await getFileUrl(id)).data;
  const response = await fetch(file.url);
  if (!response.ok) throw new Error("附件下载失败");
  return response.blob();
}

export type HomeworkHistory = {
  list: NonNullable<HomeworkRecipient["submission"]>[];
  corrections: HomeworkCorrection[];
  total: number;
};
export const enableHomeworkCorrections = (id: string) =>
  http.request<DataResult<{ correction_enabled: boolean }>>(
    "post",
    `${url}/tasks/${id}/correction-policy`,
    { data: { correction_hours: 48 } },
  );
export const returnHomework = (
  id: string,
  data: { reason: string; deadline_at?: string },
) =>
  adapt<HomeworkCorrection>(
    http.request("post", `${url}/submissions/${id}/return`, { data }),
  );
export const getHomeworkHistory = (id: string, page = 1) =>
  adapt<HomeworkHistory>(
    http.request("get", `${url}/recipients/${id}/history`, {
      params: { page, page_size: 10 },
    }),
  );
export const retryHomeworkNotice = (id: string) =>
  http.request<DataResult<{ notice_pending: boolean }>>(
    "post",
    `${url}/corrections/${id}/retry-notice`,
  );
export type HomeworkStatistic = {
  groupId: string;
  label: string;
  expectedCount: number;
  submittedCount: number;
  pendingCount: number;
  reviewedCount: number;
  lateFirstCount: number;
  correctionPendingCount: number;
  correctionCompletedCount: number;
  lateCorrectionCount: number;
  sampledCount: number;
  sampledReviewedCount: number;
};
export const getHomeworkStatistics = (
  groupBy: "task" | "class" | "course",
  page = 1,
) =>
  adapt<{ list: HomeworkStatistic[]; total: number }>(
    http.request("get", `${url}/statistics`, {
      params: { group_by: groupBy, page, page_size: 20 },
    }),
  );

export const closeHomeworkTask = (id: string) =>
  http.request<DataResult<{ closed: boolean }>>(
    "post",
    `${url}/tasks/${id}/close`,
  );
