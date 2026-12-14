import { http } from "@/utils/http";
import type {
  DestinationType,
  EmploymentState,
  EmploymentStudent,
  EvidenceFile,
  ExportRecord,
  FollowUpRecord,
  FollowUpStatus,
  MaterialStatus
} from "@plugins/edu/web/src/views/education/employment-statistics/types";

export type DataResult<T> = { code: number; message: string; data: T };

/** 后端就业/升学统计 DTO（与前端 EmploymentStudent 同形，直接用英文枚举码）。 */
export type EmploymentStudentDTO = Omit<
  EmploymentStudent,
  "cohort" | "destinationType" | "materialStatus"
> & {
  studentId: string;
  registered: boolean;
  destinationType: DestinationType | "";
  destinationLabel: string;
  materialStatus: MaterialStatus;
  cohort: string;
};

export type EmploymentFollowUpDTO = FollowUpRecord & {
  typeLabel: string;
  statusLabel: string;
};

export type EmploymentExportDTO = ExportRecord;

export type EmploymentPageData = {
  list: EmploymentStudentDTO[];
  total: number;
  page: number;
  pageSize: number;
  summary: {
    total: number;
    employed: number;
    employmentRate: number;
    pendingReview: number;
  };
};

export type EmploymentStats = {
  total: number;
  registered: number;
  unregistered: number;
  employed: number;
  furtherStudy: number;
  unemployed: number;
  notSeeking: number;
  employmentRate: number;
  furtherStudyRate: number;
  breakdown: { code: string; name: string; count: number }[];
  flexibleIncludedInRate: boolean;
};

export type EmploymentClassOption = {
  id: string;
  name: string;
  cohort: number;
  major: string;
  /** 该班在读学生的学籍专业；混班会有多项 */
  majors?: string[];
  department: string;
};

export type EmploymentOptions = {
  cohorts: number[];
  majors: { id: string; name: string }[];
  classes: EmploymentClassOption[];
  /** 当前用户是否可见全校数据（教务科/管理员/校领导按角色数据范围判定） */
  scopeAll: boolean;
  /** 非全校范围时，当前用户任班主任的班级（按 edu_class_head_teacher 真实任职推导） */
  scopeClasses: EmploymentClassOption[];
  destinations: { code: string; name: string }[];
  followupTypes: { code: string; name: string }[];
  followupStatuses: { code: string; name: string }[];
  canManage: boolean;
  canRegister: boolean;
  canReview: boolean;
};

const url = "/api/education/employment-statistics";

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

/** "2026届" / 2026 → 2026；解析失败返回 undefined。 */
export function cohortToNumber(cohort: string | number | null | undefined) {
  if (cohort === null || cohort === undefined || cohort === "")
    return undefined;
  const matched = String(cohort).match(/\d{4}/);
  return matched ? Number(matched[0]) : undefined;
}

export const getEmploymentOptions = (cohort?: number) =>
  http.request<DataResult<EmploymentOptions>>("get", `${url}/options`, {
    params: cohort ? { cohort } : {}
  });

export const getEmploymentStats = (cohort?: number) =>
  http.request<DataResult<EmploymentStats>>("get", `${url}/stats`, {
    params: cohort ? { cohort } : {}
  });

export const listEmploymentStudents = (params: Record<string, unknown> = {}) =>
  http.request<DataResult<EmploymentPageData>>("get", `${url}/students`, {
    params
  });

export const saveEmploymentStudent = (data: {
  student_id: string;
  cohort?: number;
  phone?: string;
  destination_type_code: string;
  employer_or_school?: string;
  position_major?: string;
  industry?: string;
  region?: string;
  organization_type?: string;
  monthly_salary?: number | null;
}) =>
  http.request<DataResult<EmploymentStudentDTO>>("post", `${url}/students`, {
    data
  });

export const reviewEmploymentStudent = (
  employmentId: string,
  data: { material_status_code: "approved" | "rejected"; review_note?: string }
) =>
  http.request<DataResult<EmploymentStudentDTO>>(
    "post",
    `${url}/students/${employmentId}/review`,
    { data }
  );

export const uploadEmploymentEvidence = (
  employmentId: string,
  files: File[]
) => {
  const form = new FormData();
  files.forEach(file => form.append("files", file));
  return http.request<DataResult<EmploymentStudentDTO>>(
    "post",
    `${url}/students/${employmentId}/evidence`,
    { data: form, ...multipartConfig }
  );
};

export const deleteEmploymentEvidence = (
  employmentId: string,
  evidenceId: string
) =>
  http.request<DataResult<{ deleted: boolean }>>(
    "delete",
    `${url}/students/${employmentId}/evidence/${evidenceId}`
  );

export const downloadEmploymentEvidence = (
  employmentId: string,
  evidenceId: string
) =>
  http.request<Blob>(
    "get",
    `${url}/students/${employmentId}/evidence/${evidenceId}/download`,
    { responseType: "blob", timeout: 0 }
  );

export const listEmploymentFollowups = () =>
  http.request<DataResult<EmploymentFollowUpDTO[]>>("get", `${url}/followups`);

export const getFollowupDestination = (followupId: string) =>
  http.request<DataResult<EmploymentStudentDTO>>("get", `${url}/followups/${followupId}/destination`);

export const createEmploymentFollowup = (data: {
  student_id: string;
  cohort?: number;
  followup_type_code: string;
  method?: string;
  contact?: string;
  planned_at?: string;
  completed_at?: string;
  result?: string;
  issue?: string;
  rectification?: string;
  deadline?: string;
  status_code?: string;
  owner?: string;
}) =>
  http.request<DataResult<EmploymentFollowUpDTO>>("post", `${url}/followups`, {
    data
  });

export const patchEmploymentFollowup = (
  followupId: string,
  data: {
    status_code?: FollowUpStatus;
    return_reason?: string;
    result?: string;
    issue?: string;
    rectification?: string;
    deadline?: string;
    completed_at?: string;
    owner?: string;
  }
) =>
  http.request<DataResult<EmploymentFollowUpDTO>>(
    "patch",
    `${url}/followups/${followupId}`,
    { data }
  );

export const listEmploymentExports = () =>
  http.request<DataResult<EmploymentExportDTO[]>>("get", `${url}/exports`);

export const createEmploymentExport = (data: {
  scope?: string;
  cohort?: number;
  major?: string;
  class_id?: string;
  material_status?: MaterialStatus;
}) =>
  http.request<Blob>("post", `${url}/exports`, {
    data,
    responseType: "blob",
    timeout: 0
  });

export function isOk(res: { code?: number } | undefined | null) {
  return !!res && res.code === 0;
}

/** 一次性拉取列表状态（学生去向 + 回访 + 导出记录），保持与旧 mock 同名同形。
 *
 * 名单是「在班学生左连就业登记」，未登记去向的学生**也会返回**；
 * 页面在客户端做届别/专业/班级/关键词筛选与分组统计，故这里一次取够（默认 500）。 */
export async function loadEmploymentState(
  pageSize = 500
): Promise<EmploymentState> {
  const [studentsRes, followUpsRes, exportsRes] = await Promise.all([
    listEmploymentStudents({ page: 1, page_size: pageSize }),
    listEmploymentFollowups(),
    listEmploymentExports()
  ]);
  const students = (studentsRes?.data?.list || []) as EmploymentStudent[];
  const followUps = (followUpsRes?.data || []) as FollowUpRecord[];
  const exports = (exportsRes?.data || []) as ExportRecord[];
  return { students, followUps, exports };
}

export type { EvidenceFile, ExportRecord, FollowUpRecord };
