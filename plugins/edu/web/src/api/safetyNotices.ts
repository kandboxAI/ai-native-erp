import { http } from "@/utils/http";

type Result<T> = { data: T };
export type SafetyTemplate = {
  template_key: string;
  template_name: string;
  title_template: string;
  standard_content: string;
};
export type Holiday = {
  id?: string;
  org_id: string;
  holiday_name: string;
  title_template?: string;
  school_duty_phone?: string;
  publisher_name?: string;
  notice_kind_key?: "holiday" | "general";
  send_mode_key?: "immediate" | "once" | "daily" | "weekly" | "monthly";
  holiday_start_date?: string | null;
  holiday_end_date?: string | null;
  return_date?: string | null;
  schedule_start_date?: string | null;
  schedule_end_date?: string | null;
  send_weekday?: number | null;
  send_month_day?: number | null;
  send_time?: string | null;
  holiday_start_offset?: number;
  holiday_end_offset?: number;
  return_offset?: number;
  can_receive_student?: boolean;
  can_receive_guardian?: boolean;
  student_target_ids?: string[] | null;
  guardian_student_target_ids?: string[] | null;
  is_home_checkin_required?: boolean;
  school_timezone: string;
  class_ids: string[];
  is_active: boolean;
  safety_content: string | null;
  notify_at?: string;
  version_no?: number;
  can_edit?: boolean;
  created_by_name?: string | null;
  created_at?: string | null;
  holiday_date_range?: [string | null, string | null];
  batches?: {
    id: string;
    version_no: number;
    class_name: string;
    notification_id: string | null;
    error_note: string | null;
    has_home_checkin?: boolean;
  }[];
  previews?: {
    class_name: string;
    title: string;
    content: string;
    error: string | null;
    student_targets?: string[];
    guardian_targets?: string[];
  }[];
};
export type SafetyOptions = {
  default_org_id?: string;
  orgs: { value: string; label: string }[];
  classes: { value: string; label: string; org_id: string }[];
};
const base = "/api/education/safety-notices";
export const safetyOptions = () =>
  http.request<Result<SafetyOptions>>("get", `${base}/options`);
export type SafetyTargetStudent = {
  value: string;
  label: string;
  class_id: string;
  student_no: string | null;
};
export const safetyTargetStudents = (org_id: string, class_ids: string[]) =>
  http.request<Result<SafetyTargetStudent[]>>("post", `${base}/target-students`, {
    data: { org_id, class_ids },
  });
export const listSafetyHolidays = (
  org_id: string,
  page = 1,
  status = "all",
  filters: { class_id?: string; created_from?: string; created_to?: string } = {},
) =>
  http.request<
    Result<{
      items: Holiday[];
      total: number;
      templates: SafetyTemplate[];
    }>
  >("get", base, { params: { org_id, page, page_size: 20, status, ...filters } });
export const saveSafetyTemplate = (data: SafetyTemplate & { org_id: string }) =>
  http.request("put", `${base}/template`, { data });
export const saveSafetyHoliday = (data: Holiday) =>
  http.request<Result<Holiday>>("post", base, { data });
export const previewSafetyHoliday = (id: string) =>
  http.request<Result<Holiday>>("post", `${base}/${id}/preview`, {
    timeout: 90000,
  });
export const sendSafetyHoliday = (id: string) =>
  http.request<Result<Holiday>>("post", `${base}/${id}/send`);

export const generateSafetyContent = (
  data: Pick<
    Holiday,
    "org_id" | "notice_kind_key" | "holiday_start_date" | "holiday_end_date"
  > & { requirements: string },
) =>
  http.request<Result<{ safety_content: string }>>("post", `${base}/generate`, {
    data,
    timeout: 90000,
  });

export type NoticePreview = {
  previews: NonNullable<Holiday["previews"]>;
  notify_at: string;
  account_count?: number;
  no_account_count?: number;
  checkin_count?: number;
  checkin_account_count?: number;
};
export const previewSafetyDraft = (data: Holiday) =>
  http.request<Result<NoticePreview>>("post", `${base}/preview`, { data });
export const setSafetyActive = (id: string, is_active: boolean) =>
  http.request<Result<Holiday>>("put", `${base}/${id}/active`, {
    data: { is_active },
  });

export const deleteSafetyTemplate = (org_id: string, template_key: string) =>
  http.request(
    "delete",
    `${base}/template/${encodeURIComponent(template_key)}`,
    { params: { org_id } },
  );

export const deleteSafetyNotice = (id: string) =>
  http.request("delete", `${base}/${id}`);

export type HomeCheckinStats = {
  class_name: string;
  total: number;
  confirmed_count: number;
  pending_count: number;
  no_account_count: number;
  items: {
    student_id: string;
    student_name: string;
    status: "未打卡" | "已打卡";
    has_account: boolean;
    checked_in_at: string | null;
  }[];
};
export const safetyHomeCheckins = (notificationId: string) =>
  http.request<Result<HomeCheckinStats>>("get", `${base}/checkins/${notificationId}`);
