import { http } from "@/utils/http";
import type { LabRepairProgress } from "./eduTrainingRoom";

/** 幂等请求键也需兼容内网 HTTP；getRandomValues 在非安全上下文仍可使用。 */
export function newResourceRequestKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte =>
    byte.toString(16).padStart(2, "0")
  ).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export interface ResourceRequirement {
  device_type_code: string;
  quantity: number;
  device_id?: string | null;
}
export interface ResourceDevice {
  id: string;
  room_id?: string;
  label?: string;
  asset_no?: string;
  machine_no?: string;
  device_type_code: string;
  status_code: string;
}
export interface LessonRef {
  org_id: string;
  day: string;
  occurrence_key: string;
}
export interface LessonResources {
  lesson_token: string;
  pending_adjustments?: { request_id: string; status_code: string }[];
  occurrence_key: string;
  entry_id: string;
  source_request_id: string;
  room_id: string;
  lab_id: string;
  room_name: string;
  class_name: string;
  course_name: string;
  starts_at: string;
  ends_at: string;
  booking_id?: string;
  version_no: number;
  is_requirements_confirmed: boolean;
  check_status: string;
  can_confirm: boolean;
  can_report_fault: boolean;
  assessment: {
    ready: boolean;
    issues: string[];
    quantities: {
      requirement_id: string;
      device_type_code: string;
      device_id?: string;
      required_quantity: number;
      available_quantity: number;
    }[];
  };
  faults: {
    id: string;
    fault_no: string;
    status_code: string;
    can_view_progress?: boolean;
    lesson_ref?: LessonRef;
  }[];
}
type Result<T> = { code: number; message: string; data: T };
const root = "/api/education/lab/resources";
export const resourceContext = () =>
  http.request<Result<{ org_id: string }>>("get", `${root}/context`);
export const resourceWorkspace = (org_id: string, day: string) =>
  http.request<
    Result<{
      org_id: string;
      can_reserve: boolean;
      lessons: LessonResources[];
      rooms: { value: string; label: string }[];
      devices: ResourceDevice[];
    }>
  >("get", `${root}/workspace`, { params: { org_id, day } });
export const resourceLessonOptions = (data: LessonRef) =>
  http.request<
    Result<{
      slots: { value: string; label: string }[];
      device_types: { value: string; label: string }[];
      fault_types: { value: string; label: string }[];
      devices: ResourceDevice[];
      contact: { contact_name: string; contact_phone: string };
    }>
  >("post", `${root}/lesson-options`, { data });
export const getEntryResources = (id: string) =>
  http.request<
    Result<{
      version_no: number;
      requirements: ResourceRequirement[];
      devices: ResourceDevice[];
      device_types: { value: string; label: string }[];
    }>
  >("get", `${root}/entry/${id}`);
export const saveEntryResources = (
  id: string,
  requirements: ResourceRequirement[],
  expected_version_no: number
) =>
  http.request<Result<{ id: string; version_no: number }>>(
    "post",
    `${root}/entry/${id}`,
    { data: { requirements, expected_version_no } }
  );
export const saveLessonResources = (
  data: LessonRef & {
    requirements: ResourceRequirement[];
    expected_version_no: number;
    expected_booking_id?: string;
    expected_lesson_token: string;
  }
) => http.request<Result<unknown>>("post", `${root}/booking`, { data });
export const confirmLessonResources = (
  data: LessonRef & {
    booking_id: string;
    expected_lesson_token: string;
    expected_version_no: number;
    quantities: { requirement_id: string; available_quantity: number }[];
    note: string;
  }
) =>
  http.request<Result<{ status_code: string }>>("post", `${root}/check`, {
    data
  });
export const adjustLessonResources = (
  data: LessonRef & {
    requirements: ResourceRequirement[];
    expected_version_no: number;
    expected_booking_id?: string;
    request_key: string;
    expected_lesson_token: string;
    change_kind_code: "move" | "cancelled";
    reason: string;
    target_date?: string;
    target_room_id?: string;
    target_slot_ids?: string[];
  }
) =>
  http.request<Result<{ request_id: string; status_code: string }>>(
    "post",
    `${root}/adjust`,
    { data }
  );
export const reportLessonFault = (data: {
  lab_id: string;
  device_id: string;
  target_type_code: string;
  fault_type_code: string;
  description: string;
  urgency_code: string;
  contact_name: string;
  contact_phone: string;
  image_file_ids: string[];
  lesson_ref: LessonRef;
}) =>
  http.request<Result<{ repair_order_no: string }>>(
    "post",
    "/api/education/lab/fault/report",
    { data }
  );

export const lessonFaultProgress = (fault_id: string, data: LessonRef) =>
  http.request<Result<LabRepairProgress & { fault_description: string }>>(
    "post",
    `${root}/fault/${fault_id}/progress`,
    { data }
  );
export const decideLessonFault = (
  fault_id: string,
  approved: boolean,
  data: LessonRef & { version_no: number; note: string }
) =>
  http.request<Result<unknown>>(
    "post",
    `${root}/fault/${fault_id}/${approved ? "accept" : "reject"}`,
    { data }
  );
