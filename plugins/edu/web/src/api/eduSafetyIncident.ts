import { http } from "@/utils/http/index";
import type { Option } from "@plugins/edu/web/src/api/eduClassLog";
import type { FileItem } from "@plugins/edu/web/src/api/eduFile";
export const INCIDENT_TYPES = [
  "打架",
  "欺凌",
  "人身伤害",
  "治安事件",
  "其他"
] as const;
export const INCIDENT_STATUSES = [
  "已上报",
  "处置中",
  "待验收",
  "已处置"
] as const;
export type IncidentType = (typeof INCIDENT_TYPES)[number];
export type IncidentStatus = (typeof INCIDENT_STATUSES)[number];
export const nextStatus: Partial<Record<IncidentStatus, IncidentStatus>> = {
  已上报: "处置中",
  处置中: "待验收",
  待验收: "已处置"
};
export type SafetyAction = {
  id: string;
  from_status: IncidentStatus | null;
  to_status: IncidentStatus;
  note: string;
  parent_contacted: boolean;
  result: string;
  actor_name: string;
  created_at: string;
};
export type SafetyIncident = {
  can_use_in_portrait?: boolean;
  id: string;
  class_id: string | null;
  class_name: string;
  student_ids: string[];
  student_names: string[];
  happened_at: string;
  category: IncidentType | (typeof HAZARD_TYPES)[number];
  title: string;
  location: string;
  description: string;
  reporter: string;
  status: IncidentStatus;
  process_note: string;
  parent_contacted: boolean;
  result: string;
  version: number;
  created_at: string;
  photos?: FileItem[];
  actions?: SafetyAction[];
  /** 本次处置勾选联系家长时返回的通知人数 */
  parent_notice_sent?: number;
};
export type CreateIncident = {
  can_use_in_portrait?: boolean;
  class_id: string | null;
  student_ids: string[];
  happened_at: string;
  category: IncidentType;
  title: string;
  location: string;
  description: string;
  photo_ids: string[];
};
export type ProcessIncident = {
  can_use_in_portrait?: boolean;
  to_status: IncidentStatus;
  expected_version: number;
  note: string;
  parent_contacted: boolean;
  result?: string;
};
type Response<T> = { code: number; message: string; data: T };
export const HAZARD_TYPES = ["设施隐患", "消防隐患", "秩序隐患", "其他"] as const;
const base = (hazard: boolean) => hazard ? "/api/student_hazard" : "/api/safety_incident";
export const incidentOptions = (hazard = false) =>
  http.request<
    Response<{
      classes: Option[];
      reporter: string;
    }>
  >("get", `${base(hazard)}/options`);
export const incidentStudents = (class_id: string, day: string, hazard = false) =>
  http.request<Response<Option[]>>("get", `${base(hazard)}/students`, {
    params: { class_id, day }
  });
export const listIncidents = (params: Record<string, unknown>, hazard = false) =>
  http.request<Response<{ items: SafetyIncident[]; total: number }>>(
    "get",
    base(hazard),
    {
      params: Object.fromEntries(
        Object.entries(params).filter(([, v]) => v !== "" && v != null)
      )
    }
  );
export const getIncident = (id: string, hazard = false) =>
  http.request<Response<SafetyIncident>>("get", `${base(hazard)}/${id}`, {
    timeout: 30000
  });
export const createIncident = (data: CreateIncident, hazard = false) =>
  http.request<Response<SafetyIncident>>("post", base(hazard), {
    data,
    timeout: 30000
  });
export const notifyIncidentParent = (id: string, note: string) =>
  http.request<Response<{ id: string; sent: number }>>(
    "post",
    `${base(false)}/${id}/notify-parent`,
    { data: { note } }
  );
export const processIncident = (id: string, data: ProcessIncident, hazard = false) =>
  http.request<Response<SafetyIncident>>("post", `${base(hazard)}/${id}/process`, {
    data
  });
