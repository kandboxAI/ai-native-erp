import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
import { requestApi } from "@/api/client";
import { fileUrl, type FileItem } from "@/api/systemFile";
export type StudentLeaveStatus =
  "draft" | "submitted" | "approved" | "rejected" | "cancelled" | "returned";
export type StudentLeaveApplicantType = "student" | "parent" | "homeroom";
export type StudentLeaveLog = {
  at: string | null;
  role: string;
  action: string;
  note: string;
};
export type StudentLeaveRow = {
  id: string;
  request_no: string;
  student_id: string;
  student_no: string;
  student_name: string;
  class_name: string;
  leave_type: string;
  leave_type_code: string;
  from_at: string;
  to_at: string;
  leave_days: number;
  reason: string;
  student_avatar_url: string | null;
  leave_scope_code?: "on_campus" | "off_campus" | null;
  can_check_in?: boolean;
  applicant_type: StudentLeaveApplicantType;
  applicant_user_id: string;
  applicant_name: string;
  status: StudentLeaveStatus;
  created_at: string;
  returned_at: string | null;
  return_reminder_closed_at?: string | null;
  return_reminder_close_reason?: string | null;
  current_task_name: string | null;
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
export type LeaveStudent = {
  id: string;
  student_no: string;
  student_name: string;
  class_id: string;
  class_name: string;
  is_homeroom: boolean;
};
export type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};
export const leaveTypeOptions = [
  { label: "病假", value: "sick_leave" },
  { label: "事假", value: "personal_leave" },
  { label: "公假", value: "public_leave" },
  { label: "其他", value: "other" },
];
export const leaveStatusLabels: Record<string, string> = {
  draft: "草稿",
  submitted: "待审批",
  approved: "已批准",
  rejected: "已驳回",
  cancelled: "已撤销",
  returned: "已销假",
};
export const leaveStatusLabel = (status?: string) =>
  leaveStatusLabels[status || ""] || status || "未知";
export type StudentLeaveListParams = {
  page?: number;
  page_size?: number;
  status?: string;
  leave_type?: string;
  applicant_type?: string;
  mine_pending?: boolean;
};
// 仅在接口边界转换后端字段，页面使用统一展示模型。
export function adaptLeave(raw: Record<string, any>): StudentLeaveRow {
  return {
    ...raw,
    student_name: raw.student_name || "",
    student_no: raw.student_no || "",
    class_name: raw.class_name_snapshot || "",
    leave_type:
      leaveTypeOptions.find((item) => item.value === raw.leave_type_code)
        ?.label || raw.leave_type_code,
    status: raw.status_code,
    applicant_type: raw.applicant_type_code,
    student_avatar_url: raw.student_avatar_url ? fileUrl(raw.student_avatar_url) : null,
    approval_logs: (raw.approval_logs || []).map(
      (log: Record<string, any>) => ({ ...log, role: log.actor || "" }),
    ),
  } as StudentLeaveRow;
}
export const listStudentLeaves = async (
  params: StudentLeaveListParams = {},
) => {
  const data = await requestApi<PageResult<Record<string, any>>>({
    path: "/api/student_leave/list",
    data: compactQuery({
      page: params.page,
      page_size: params.page_size,
      status_code: params.status,
      leave_type_code: params.leave_type,
      applicant_type_code: params.applicant_type,
      mine_pending: params.mine_pending,
    }),
  });
  return { ...data, items: data.items.map(adaptLeave) };
};
export const listLeaveStudents = (keyword = "") =>
  requestApi<LeaveStudent[]>({
    path: "/api/student_leave/students",
    data: { keyword, limit: 100 },
  });
export const getStudentLeaveDetail = async (id: string) =>
  adaptLeave(
    await requestApi<Record<string, any>>({
      path: `/api/student_leave/detail/${id}`,
    }),
  );
export const createStudentLeave = async (data: {
  can_use_in_portrait?: boolean;
  student_id: string;
  leave_type_code: string;
  leave_scope_code: "on_campus" | "off_campus";
  from_at: string;
  to_at: string;
  reason: string;
}) =>
  adaptLeave(
    await requestApi<Record<string, any>>({
      method: "POST",
      path: "/api/student_leave/create",
      data,
    }),
  );
export const checkInStudentLeave = (id: string, data: { latitude: number; longitude: number; accuracy: number }) =>
  requestApi({ method: "POST", path: `/api/student_leave/${id}/check-in`, data });

export const getStudentGatePass = (id: string) =>
  requestApi<{ token: string; expires_in: number }>({ method: "POST", path: `/api/student_leave/${id}/gate-pass` });

export const verifyStudentGatePass = (token: string) =>
  requestApi<{ can_pass: boolean; reason: string; student_name: string; student_no: string; class_name: string;
    avatar_url?: string; from_at: string; to_at: string }>({
    method: "POST", path: "/api/student_leave/gate/verify", data: { token },
  });
export const cancelStudentLeave = async (id: string) =>
  adaptLeave(
    await requestApi<Record<string, any>>({
      method: "POST",
      path: `/api/student_leave/cancel/${id}`,
    }),
  );
export const returnStudentLeave = async (id: string) =>
  adaptLeave(
    await requestApi<Record<string, any>>({
      method: "POST",
      path: `/api/student_leave/return/${id}`,
    }),
  );

export const extendStudentLeave = (
  id: string,
  data: { to_at: string; reason: string },
) =>
  requestApi({
    method: "POST",
    path: `/api/student_leave/${id}/extensions`,
    data,
  });
