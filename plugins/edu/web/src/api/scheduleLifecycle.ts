import { http } from "@/utils/http";
import type { DataResult } from "./education";
const base = "/api/education/schedule-lifecycle";
export type ScheduleRequest = {
  id: string;
  request_kind_key: string;
  snapshot_id: string;
  calendar_revision_id: string;
  applicability_id: string;
  class_id?: string;
  version_no?: number;
  valid_from: string;
  valid_to: string | null;
  status_code: string;
  wf_instance_id: string | null;
  effective_periods?: {
    valid_from: string;
    valid_to: string | null;
    status_code: string;
  }[];
};
export type ScheduleState = {
  ready: boolean;
  message?: string;
  snapshots: {
    id: string;
    plan_revision_id: string;
    plan_id: string;
    version_no: number;
    school_timezone: string;
  }[];
  calendars: { id: string; snapshot_id: string; revision_no: number }[];
  requests: ScheduleRequest[];
  notices: {
    id: string;
    request_id: string;
    status_code: string;
    attempt_count: number;
    last_error_key?: string;
  }[];
};
export type ActualLesson = {
  occurrence_key: string;
  related_occurrence_key: string | null;
  source_request_id: string;
  entry_id: string;
  class_id: string;
  offering_id: string;
  course_id: string;
  room_id: string | null;
  execution_date: string;
  starts_at: string;
  ends_at: string;
  duties: { teacher_id: string; role: string }[];
  scheduled_teaching_periods: number;
  kind: string;
};
export type FrozenSchedule = {
  header: { school_timezone_snapshot: string };
  revision: {
    plan_id: string;
    version_no_snapshot: number;
    term_start_date_snapshot: string;
    term_end_date_snapshot: string;
  };
  entries: {
    entry_id: string;
    class_id: string;
    class_major_id: string | null;
    course_id: string;
    offering_id: string;
  }[];
  slots: {
    slot_id: string;
    sort_no_snapshot: number;
    start_time_snapshot: string;
    end_time_snapshot: string;
    is_schedulable_snapshot: boolean;
  }[];
};
export type ChangeCommand = {
  entry_id: string;
  source_date: string;
  change_kind_code: string;
  reason: string;
  target_date?: string;
  target_room_id?: string;
  target_slot_ids?: string[];
  replaced_teacher_id?: string;
  target_teacher_id?: string;
  teacher_role_code?: string;
};
export const scheduleContext = () =>
  http.request<DataResult<{ org_id: string }>>("get", `${base}/context`);
export const scheduleState = (org_id: string) =>
  http.request<DataResult<ScheduleState>>("get", `${base}/state`, {
    params: { org_id },
  });
export const scheduleSnapshot = (org_id: string, id: string) =>
  http.request<DataResult<FrozenSchedule>>("get", `${base}/snapshots/${id}`, {
    params: { org_id },
  });
export const scheduleCommand = <T = unknown>(
  path: string,
  data: Record<string, unknown>,
) =>
  http.request<DataResult<T>>("post", `${base}/${path}`, {
    data,
    // A whole-plan freeze registers and verifies a full term in one transaction.
    // Keep this bounded override local to freeze; ordinary requests stay at 10s.
    ...(["freeze", "publish", "calendar-adjustments"].includes(path)
      ? { timeout: 120000 }
      : {}),
  });
export const actualLessons = (params: Record<string, unknown>) =>
  http.request<
    DataResult<{
      managed_only: true;
      legacy_hint?: string;
      list: ActualLesson[];
    }>
  >("get", `${base}/occurrences`, { params });

export const scheduleOptions = (org_id: string) =>
  http.request<
    DataResult<{
      classes: { value: string; label: string }[];
      teachers: { value: string; label: string }[];
      rooms: { value: string; label: string }[];
      courses: { value: string; label: string }[];
    }>
  >("get", `${base}/options`, { params: { org_id } });

export type PublicationIssue = {
  severity: string;
  message: string;
  offering_nos?: string[];
};
export type PublicationContext = {
  requires_review: boolean;
  default_start: string;
  message: string;
  personnel_notice?: string;
  validation: {
    valid: boolean;
    summary: { hard: number; soft: number };
    issues: PublicationIssue[];
    personnel_notices?: string[];
  };
  calendar: TermCalendar;
};
export type TermCalendar = {
  revision_no: number;
  school_timezone: string;
  exceptions: {
    occurrence_date: string;
    action_code: string;
    teaching_date: string | null;
    reason: string;
  }[];
};
export const publicationContext = (org_id: string, plan_id: string) =>
  http.request<DataResult<PublicationContext>>(
    "get",
    `${base}/publication-context`,
    { params: { org_id, plan_id }, timeout: 120000 },
  );
export const termCalendar = (org_id: string, term_id: string) =>
  http.request<DataResult<TermCalendar>>("get", `${base}/term-calendar`, {
    params: { org_id, term_id },
  });

export type CalendarAdjustmentDay = {
  id: string;
  occurrence_date: string;
  action_code: string;
  teaching_date: string | null;
  reason: string;
  base_plan_id: string;
  base_version_no_snapshot: number;
  supersedes_day_id: string | null;
  is_current: boolean;
};
export type CalendarAdjustmentState = {
  has_published: boolean;
  configuration: TermCalendar;
  requests: {
    id: string;
    status_code: string;
    created_at: string;
    decided_at: string | null;
    decided_by: string | null;
    can_cancel: boolean;
    days: CalendarAdjustmentDay[];
  }[];
};
export const calendarAdjustmentState = (org_id: string, term_id: string) =>
  http.request<DataResult<CalendarAdjustmentState>>(
    "get",
    `${base}/calendar-adjustments`,
    { params: { org_id, term_id } },
  );
