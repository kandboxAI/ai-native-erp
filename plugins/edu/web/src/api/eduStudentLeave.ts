import { http } from "@/utils/http/index";
import type { FileItem } from "@/api/systemFile";

type ApiResponse<T> = {
  code: number;
  message: string;
  data: T;
};

export type ReturnCheckInRule = {
  location_id: string;
  radius_m: number;
  max_accuracy_m: number;
};

const returnSettingsPath = "/api/student_leave/return-check-in-settings";

export function getReturnCheckInSettings() {
  return http.request<ApiResponse<{
    rule: ReturnCheckInRule | null;
    locations: { value: string; label: string }[];
  }>>("get", returnSettingsPath);
}

export function saveReturnCheckInSettings(data: ReturnCheckInRule) {
  return http.request<ApiResponse<ReturnCheckInRule>>("put", returnSettingsPath, { data });
}

type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

/** 字典 edu_leave_status */
export type StudentLeaveStatus =
  "draft" | "submitted" | "approved" | "rejected" | "cancelled" | "returned";

/** 字典 edu_leave_applicant_type */
export type StudentLeaveApplicantType = "student" | "parent" | "homeroom";

export type StudentLeaveLog = {
  at: string;
  actor: string;
  action: string;
  note: string;
};

/** 学生请假（edu_att_leave_request）；学生、班级为外键，班级名称为请假时快照 */
export type StudentLeaveRow = {
  leave_scope_code?: "on_campus" | "off_campus" | null;
  id: string;
  org_id: string;
  request_no: string;
  student_id: string;
  student_no: string | null;
  student_name: string | null;
  student_avatar_url?: string | null;
  class_id: string;
  class_name_snapshot: string | null;
  /** 字典 edu_leave_type */
  leave_type_code: string;
  from_at: string;
  to_at: string;
  leave_days: number;
  reason: string | null;
  applicant_type_code: StudentLeaveApplicantType;
  applicant_user_id: string;
  applicant_name: string | null;
  status_code: StudentLeaveStatus;
  returned_at: string | null;
  return_reminder_closed_at?: string | null;
  return_reminder_close_reason?: string | null;
  wf_instance_id: string | null;
  current_task_name: string | null;
  attachment_file_id: string | null;
  created_at: string;
  updated_at: string;
  can_extend?: boolean;
  guardian_confirmation_task_id?: string | null;
  guardian_consent_files?: FileItem[];
  extensions?: {
    id: string;
    is_overdue?: boolean;
    previous_to_at: string;
    to_at: string;
    reason: string;
    status_code: string;
    created_at: string;
  }[];
  approval_logs: StudentLeaveLog[];
};

export type StudentLeaveListParams = {
  page?: number;
  page_size?: number;
  keyword?: string;
  status_code?: string;
  leave_type_code?: string;
  applicant_type_code?: string;
  class_id?: string;
  student_id?: string;
  /** 只看待我审批 */
  mine_pending?: boolean;
};

export type StudentLeaveCreatePayload = {
  can_use_in_portrait?: boolean;
  leave_scope_code?: "on_campus" | "off_campus";
  student_id: string;
  leave_type_code: string;
  from_at: string;
  to_at: string;
  reason: string;
  applicant_type_code?: StudentLeaveApplicantType;
  attachment_file_id?: string | null;
  starter_choices?: Record<string, string[]>;
};

export const listStudentLeaves = (params: StudentLeaveListParams) =>
  http.request<ApiResponse<PageResult<StudentLeaveRow>>>(
    "get",
    "/api/student_leave/list",
    { params },
  );

export const getStudentLeaveDetail = (id: string) =>
  http.request<ApiResponse<StudentLeaveRow>>(
    "get",
    `/api/student_leave/detail/${id}`,
  );

export const createStudentLeave = (data: StudentLeaveCreatePayload) =>
  http.request<ApiResponse<StudentLeaveRow>>(
    "post",
    "/api/student_leave/create",
    { data },
  );

/** 被驳回后修改原单，再经 resubmitWorkflow 重新发起 */
export const updateStudentLeave = (
  id: string,
  data: Partial<
    Omit<
      StudentLeaveCreatePayload,
      "student_id" | "applicant_type_code" | "starter_choices"
    >
  >,
) =>
  http.request<ApiResponse<StudentLeaveRow>>(
    "put",
    `/api/student_leave/update/${id}`,
    { data },
  );

export const cancelStudentLeave = (id: string) =>
  http.request<ApiResponse<StudentLeaveRow>>(
    "post",
    `/api/student_leave/cancel/${id}`,
  );

/** 销假 */
export const returnStudentLeave = (id: string) =>
  http.request<ApiResponse<StudentLeaveRow>>(
    "post",
    `/api/student_leave/return/${id}`,
  );

export type LeaveStudentOption = {
  is_homeroom?: boolean;
  id: string;
  student_no: string;
  student_name: string;
  class_id: string;
  class_name: string;
};

/** 可为其发起请假的学生（本人、监护的孩子、当前所带班级的学生；代请假权限不扩大范围） */
export const listLeaveStudents = (keyword?: string, limit = 50) =>
  http.request<ApiResponse<LeaveStudentOption[]>>(
    "get",
    "/api/student_leave/students",
    { params: { keyword: keyword || undefined, limit } },
  );

export const extendStudentLeave = (
  id: string,
  data: { to_at: string; reason: string },
) =>
  http.request<ApiResponse<unknown>>(
    "post",
    `/api/student_leave/${id}/extensions`,
    { data },
  );
