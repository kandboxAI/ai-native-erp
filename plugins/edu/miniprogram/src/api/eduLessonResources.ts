import { requestApi } from "@/api/client";
import { appStore } from "@/store/app";
import type { RepairImage, RepairProgress } from "./eduRepairOrder";

export type LessonRef = { org_id: string; day: string; occurrence_key: string };
export type ResourceDevice = {
  id: string;
  label?: string;
  machine_no?: string;
  asset_no?: string;
  room_id?: string;
  device_type_code: string;
  status_code: string;
};
export type ResourceQuantity = {
  requirement_id: string;
  device_type_code: string;
  device_id?: string;
  required_quantity: number;
  available_quantity: number;
};
export type CourseFault = {
  id: string;
  fault_no: string;
  status_code: string;
  can_view_progress?: boolean;
  lesson_ref?: LessonRef;
};
export type ResourceLesson = {
  occurrence_key: string;
  entry_id: string;
  class_id: string;
  room_id: string;
  lab_id: string;
  room_name: string;
  class_name: string;
  course_name: string;
  starts_at: string;
  ends_at: string;
  lesson_token: string;
  booking_id?: string;
  version_no: number;
  is_requirements_confirmed: boolean;
  check_status: string;
  can_confirm: boolean;
  can_report_fault: boolean;
  assessment: {
    ready: boolean;
    issues: string[];
    quantities: ResourceQuantity[];
  };
  faults: CourseFault[];
};
export type ResourceWorkspace = {
  org_id: string;
  lessons: ResourceLesson[];
  devices: ResourceDevice[];
};
export type ResourceOptions = {
  device_types: { value: string; label: string }[];
  fault_types: { value: string; label: string }[];
  devices: ResourceDevice[];
  contact: { contact_name: string; contact_phone: string };
};
export type OwnCourseFault = CourseFault & {
  lesson_ref: LessonRef;
  device_name: string;
  reported_at: string;
};
export type OwnFaultPage = {
  items: OwnCourseFault[];
  total: number;
  pending_count: number;
  page: number;
  page_size: number;
};
export type CourseProgress = {
  id: string;
  order_no: string;
  status_code: string;
  version_no: number;
  can_accept: boolean;
  handler_name: string | null;
  expected_completed_at: string | null;
  completion_note: string | null;
  fault_description: string;
  report_images: RepairImage[];
  completion_images: RepairImage[];
  progress: RepairProgress[];
};
const root = "/api/education/lab/resources";
export const resourceSessionKey = () =>
  `${appStore.state.account?.tenantId || ""}:${appStore.state.account?.userId || ""}`;
export const resourceContext = () =>
  requestApi<{ org_id: string }>({ path: `${root}/context` });
export const resourceWorkspace = (org_id: string, day: string) =>
  requestApi<ResourceWorkspace>({
    path: `${root}/workspace`,
    data: { org_id, day },
  });
export const resourceLessonOptions = (data: LessonRef) =>
  requestApi<ResourceOptions>({
    method: "POST",
    path: `${root}/lesson-options`,
    data,
  });
export const confirmLessonResources = (
  data: LessonRef & {
    expected_lesson_token: string;
    booking_id: string;
    expected_version_no: number;
    quantities: { requirement_id: string; available_quantity: number }[];
    note: string;
  },
) =>
  requestApi<{ status_code: string }>({
    method: "POST",
    path: `${root}/check`,
    data,
  });
export const reportLessonFault = (data: {
  lab_id: string;
  device_id: string;
  fault_type_code: string;
  description: string;
  contact_name: string;
  contact_phone: string;
  image_file_ids: string[];
  lesson_ref: LessonRef;
}) =>
  requestApi<{ repair_order_no: string }>({
    method: "POST",
    path: "/api/education/lab/fault/report",
    data: { ...data, target_type_code: "device", urgency_code: "normal" },
  });
export const myCourseFaults = (
  org_id: string,
  params: {
    page?: number;
    page_size?: number;
    pending_only?: boolean;
    order_id?: string;
  } = {},
) =>
  requestApi<OwnFaultPage>({
    path: `${root}/my-faults`,
    data: { org_id, page_size: 20, ...params },
  });
export const courseFaultProgress = (id: string, data: LessonRef) =>
  requestApi<CourseProgress>({
    method: "POST",
    path: `${root}/fault/${encodeURIComponent(id)}/progress`,
    data,
  });
export const decideCourseFault = (
  id: string,
  approved: boolean,
  data: LessonRef & { version_no: number; note: string },
) =>
  requestApi({
    method: "POST",
    path: `${root}/fault/${encodeURIComponent(id)}/${approved ? "accept" : "reject"}`,
    data,
  });
export function progressUrl(fault: { id: string; lesson_ref: LessonRef }) {
  return `/pages/lesson-resource-progress/index?fault_id=${encodeURIComponent(fault.id)}&day=${encodeURIComponent(fault.lesson_ref.day)}&occurrence_key=${encodeURIComponent(fault.lesson_ref.occurrence_key)}&org_id=${encodeURIComponent(fault.lesson_ref.org_id)}`;
}
export const checkLabels: Record<string, string> = {
  ready: "已确认满足教学",
  shortage: "资源异常",
  unconfirmed: "待确认",
};
export const faultLabels: Record<string, string> = {
  reported: "待受理",
  accepted: "已受理",
  repairing: "维修中",
  waiting_parts: "待配件",
  pending_acceptance: "待验收",
  completed: "已完成",
  cancelled: "已取消",
  rejected: "已驳回",
  scrapped: "已转报废",
};
export function confirmationItems(
  lesson: ResourceLesson,
  values: Record<string, string>,
  note: string,
) {
  const quantities = lesson.assessment.quantities.map((item) => {
    const raw = String(values[item.requirement_id] ?? "").trim();
    const available_quantity = Number(raw);
    if (
      !/^\d+$/.test(raw) ||
      !Number.isSafeInteger(available_quantity) ||
      available_quantity > (item.device_id ? 1 : 10000)
    )
      throw new Error(
        item.device_id ? "指定机器请填写 0 或 1" : "请逐项填写现场可用整数台数",
      );
    return { requirement_id: item.requirement_id, available_quantity };
  });
  if (
    (!lesson.assessment.ready ||
      quantities.some(
        (item, index) =>
          item.available_quantity <
          lesson.assessment.quantities[index]!.required_quantity,
      )) &&
    !note.trim()
  )
    throw new Error("资源异常时请填写现场情况");
  return quantities;
}
