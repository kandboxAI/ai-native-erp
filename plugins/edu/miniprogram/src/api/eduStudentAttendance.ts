import { requestApi } from "@/api/client";
import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
export type AttendanceCode =
  "present" | "absent" | "late" | "early_leave" | "on_leave";
export type AttendanceMark = {
  can_use_in_portrait?: boolean;
  student_id: string;
  student_no: string;
  full_name: string;
  attendance_status_code: AttendanceCode;
  remark: string | null;
  leave_request_id?: string | null;
  leave_reason?: string | null;
};
export type AttendanceSession = {
  id: string;
  class_id: string;
  class_name: string;
  checked_at: string;
  session_type_code: string;
  time_slot_id: string | null;
  schedule_entry_id: string | null;
  status: "draft" | "confirmed";
  operator: string;
  updated_at: string;
  class_size: number;
  present_count: number;
  absent_count: number;
  late_count: number;
  early_leave_count: number;
  on_leave_count: number;
};
export type AttendanceRecord = {
  id: string;
  session_id: string;
  student_id: string;
  student_no: string;
  student_name: string;
  class_id: string;
  class_name: string;
  checked_at: string;
  session_type_code: string;
  attendance_status_code: AttendanceCode;
  remark: string | null;
  leave_request_id: string | null;
  operator: string;
  updated_at: string;
};
export type AttendanceOptions = {
  classes: Array<{ id: string; class_name: string; class_no: string }>;
  session_types: Array<{ label: string; value: string }>;
  attendance_statuses: Array<{ label: string; value: AttendanceCode }>;
};
export type AttendanceSummary = {
  records: number;
  sessions: number;
  present_count: number;
  absent_count: number;
  late_count: number;
  early_leave_count: number;
  on_leave_count: number;
};
type Page<T> = { items: T[]; total: number; page: number; page_size: number };

const base = "/api/education/attendance";
export const attendanceOptions = () =>
  requestApi<AttendanceOptions>({ path: `${base}/options` });
export const listAttendanceSessions = (params: Record<string, unknown>) =>
  requestApi<Page<AttendanceSession>>({
    path: `${base}/sessions`,
    data: compactQuery(params),
  });
export const attendanceDetail = (id: string) =>
  requestApi<{ session: AttendanceSession; records: AttendanceRecord[] }>({
    path: `${base}/sessions/${id}`,
  });
export const attendanceRoster = (data: Record<string, unknown>) =>
  requestApi<{
    session_id: string | null;
    status: "draft" | "confirmed";
    updated_at: string | null;
    list: AttendanceMark[];
  }>({ method: "POST", path: `${base}/roster`, data });
export const saveAttendance = (data: Record<string, unknown>) =>
  requestApi({ method: "POST", path: `${base}/take`, data });
export const attendanceSummary = (params: Record<string, unknown>) =>
  requestApi<AttendanceSummary>({
    path: `${base}/summary`,
    data: compactQuery(params),
  });
export const listAttendanceRecords = (params: Record<string, unknown>) =>
  requestApi<Page<AttendanceRecord>>({
    path: `${base}/records`,
    data: compactQuery({ abnormal: false, status: "confirmed", ...params }),
  });
export const attendanceLabel = (code: string) =>
  ({
    present: "正常",
    absent: "缺勤",
    on_leave: "请假",
    late: "迟到",
    early_leave: "早退",
  })[code] || code;

export type ReviewOption = { value: string; label: string };
export type ReviewOptions = Record<"classes" | "statuses" | "issues" | "conclusions" | "sources" | "actions" | "attendance_statuses", ReviewOption[]>;
export type AttendanceReview = AttendanceRecord & {
  review_id: string; record_id: string; review_status_code: "open" | "processing" | "closed";
  issue_code: string; assignee_user_id: string | null; assignee_name: string | null;
  due_at: string; is_overdue: boolean; version_no: number; conclusion_code: string | null;
  student_location: string | null; is_location_confirmed: boolean; needs_parent_contact: boolean;
  contact_result: string | null; close_note: string | null; closed_at: string | null;
  is_parent_contact_completed: boolean;
};
export type AttendanceReviewDetail = AttendanceReview & {
  can_handle: boolean; can_assign: boolean; can_reopen: boolean;
  histories: Array<{ id: string; source_code: string; attendance_status_code: string; remark: string | null; actor_name: string | null; created_at: string }>;
  logs: Array<{ action_code: string; status_code: string; note: string; actor_name: string; created_at: string }>;
  leaves: Array<{ id: string; request_no: string; status_code: string; from_at: string; to_at: string; returned_at: string | null }>;
  family: { recipient_count: number; confirmed_count: number; contact_tasks: Array<{ id: string; status_code: string; reason_code: string; result_note: string | null }> };
  assignees: ReviewOption[];
};
export type AttendanceReviewAction = {
  action: "followup" | "contact" | "close" | "assign" | "reopen";
  expected_version_no: number; note: string; assignee_user_id?: string;
  conclusion_code?: "verified" | "corrected" | "leave" | "other";
  student_location?: string; is_location_confirmed?: boolean; needs_parent_contact?: boolean; contact_result?: string;
  is_parent_contact_completed?: boolean;
};
export const attendanceReviewOptions = () => requestApi<ReviewOptions>({ path: `${base}/reviews/options` });
export const listAttendanceReviews = (params: Record<string, unknown>) => requestApi<Page<AttendanceReview>>({ path: `${base}/reviews`, data: compactQuery(params) });
export const attendanceReviewDetail = (id: string) => requestApi<AttendanceReviewDetail>({ path: `${base}/reviews/${id}` });
export const actAttendanceReview = (id: string, data: AttendanceReviewAction) => requestApi<{ review_id: string; version_no: number }>({ method: "POST", path: `${base}/reviews/${id}/actions`, data });
export const notifyReviewParent = (id: string) => requestApi<{ notice: string; recipients: number }>({ method: "POST", path: `${base}/reviews/${id}/notify-parent` });
