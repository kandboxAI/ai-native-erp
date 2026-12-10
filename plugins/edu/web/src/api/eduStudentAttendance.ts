import { http } from "@/utils/http/index";

type Response<T> = { code: number; message: string; data: T };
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
  slot_name?: string | null;
  attendance_status_code: AttendanceCode;
  remark: string | null;
  leave_request_id: string | null;
  operator: string;
  updated_at: string;
};
export type AttendanceNotice =
  "skipped" | "sent" | "duplicate" | "unbound" | "no_account" | "unavailable";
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
const paramsOf = (params: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== "" && value != null)
  );
export const attendanceOptions = (keyword = "") =>
  http.request<Response<AttendanceOptions>>("get", `${base}/options`, {
    params: { keyword }
  });
export const listAttendanceSessions = (params: Record<string, unknown>) =>
  http.request<Response<Page<AttendanceSession>>>("get", `${base}/sessions`, {
    params: paramsOf(params)
  });
export const listAttendanceAbsences = (params: Record<string, unknown>) =>
  http.request<Response<Page<AttendanceRecord>>>("get", `${base}/records`, {
    params: paramsOf(params)
  });
export const attendanceSummary = (params: Record<string, unknown>) =>
  http.request<Response<AttendanceSummary>>("get", `${base}/summary`, {
    params: paramsOf(params)
  });
export const attendanceDetail = (id: string) =>
  http.request<
    Response<{ session: AttendanceSession; records: AttendanceRecord[] }>
  >("get", `${base}/sessions/${id}`);
export const attendanceRoster = (data: Record<string, unknown>) =>
  http.request<
    Response<{
      session_id: string | null;
      status: "draft" | "confirmed";
      updated_at: string | null;
      list: AttendanceMark[];
    }>
  >("post", `${base}/roster`, { data });
export const saveAttendance = (data: Record<string, unknown>) =>
  http.request<Response<{ session_id: string; saved: number }>>(
    "post",
    `${base}/take`,
    { data }
  );
export const correctAttendance = (id: string, data: Record<string, unknown>) =>
  http.request<
    Response<{
      id: string;
      attendance_status_code: AttendanceCode;
      updated_at: string;
    }>
  >("put", `${base}/records/${id}`, { data });
export const notifyAttendanceParent = (id: string) =>
  http.request<
    Response<{
      id: string;
      notice: AttendanceNotice;
      recipients: number;
      content: string;
    }>
  >("post", `${base}/records/${id}/notify-parent`);
export const clearAttendanceAbsence = (id: string) =>
  http.request<Response<unknown>>("delete", `${base}/records/${id}`);

export type ReviewOption = { value: string; label: string };
export type ReviewOptions = Record<
  "classes" | "statuses" | "issues" | "conclusions" | "sources" | "actions" | "attendance_statuses",
  ReviewOption[]
>;
export type AttendanceReview = AttendanceRecord & {
  review_id: string;
  record_id: string;
  review_status_code: "open" | "processing" | "closed";
  issue_code: string;
  assignee_user_id: string | null;
  assignee_name: string | null;
  due_at: string;
  is_overdue: boolean;
  version_no: number;
  conclusion_code: string | null;
  student_location: string | null;
  is_location_confirmed: boolean;
  needs_parent_contact: boolean;
  contact_result: string | null;
  is_parent_contact_completed: boolean;
  close_note: string | null;
  closed_at: string | null;
};
export type AttendanceReviewDetail = AttendanceReview & {
  can_handle: boolean;
  can_assign: boolean;
  can_reopen: boolean;
  histories: Array<{ id: string; source_code: string; attendance_status_code: string; remark: string | null; actor_name: string | null; created_at: string }>;
  logs: Array<{ action_code: string; status_code: string; note: string; actor_name: string; created_at: string }>;
  leaves: Array<{ id: string; request_no: string; status_code: string; from_at: string; to_at: string; returned_at: string | null }>;
  family: { recipient_count: number; confirmed_count: number; contact_tasks: Array<{ id: string; status_code: string; reason_code: string; result_note: string | null }> };
  assignees: ReviewOption[];
};
export type AttendanceReviewAction = {
  action: "followup" | "contact" | "close" | "assign" | "reopen";
  expected_version_no: number;
  note: string;
  assignee_user_id?: string;
  conclusion_code?: "verified" | "corrected" | "leave" | "other";
  student_location?: string;
  is_location_confirmed?: boolean;
  needs_parent_contact?: boolean;
  contact_result?: string;
  is_parent_contact_completed?: boolean;
};
export const attendanceReviewOptions = () =>
  http.request<Response<ReviewOptions>>("get", `${base}/reviews/options`);
export type ReviewSummary = { pending_count: number; overdue_count: number; closed_count: number; student_count: number };
export const listAttendanceReviews = (params: Record<string, unknown>) =>
  http.request<Response<Page<AttendanceReview> & { summary: ReviewSummary }>>("get", `${base}/reviews`, { params: paramsOf(params) });
export const attendanceReviewDetail = (id: string) =>
  http.request<Response<AttendanceReviewDetail>>("get", `${base}/reviews/${id}`);
export const actAttendanceReview = (id: string, data: AttendanceReviewAction) =>
  http.request<Response<{ review_id: string; version_no: number }>>("post", `${base}/reviews/${id}/actions`, { data });
export const notifyReviewParent = (id: string) =>
  http.request<Response<{ notice: AttendanceNotice; recipients: number }>>("post", `${base}/reviews/${id}/notify-parent`);
