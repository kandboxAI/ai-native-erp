import { requestApi } from "@/api/client";
import { fileUrl } from "@plugins/edu/miniprogram/src/api/eduFile";
import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
export { today } from "@plugins/edu/miniprogram/src/api/eduClassLog";
export type Option = { value: string; label: string };
export const INCIDENT_TYPES = [
  "打架",
  "欺凌",
  "人身伤害",
  "治安事件",
  "其他",
] as const;
export const INCIDENT_STATUSES = [
  "已上报",
  "处置中",
  "待验收",
  "已处置",
] as const;
export type IncidentStatus = (typeof INCIDENT_STATUSES)[number];
export const nextStatus: Partial<Record<IncidentStatus, IncidentStatus>> = {
  已上报: "处置中",
  处置中: "待验收",
  待验收: "已处置",
};
export type SafetyIncident = {
  id: string;
  class_id: string | null;
  class_name: string;
  student_ids: string[];
  student_names: string[];
  happened_at: string;
  category: string;
  title: string;
  location: string;
  description: string;
  reporter: string;
  status: IncidentStatus;
  process_note: string;
  parent_contacted: boolean;
  parent_notice_sent?: number;
  result: string;
  version: number;
  photos: string[];
  actions?: {
    id: string;
    to_status: string;
    note: string;
    result: string;
    actor_name: string;
    created_at: string;
  }[];
};
type WireIncident = Omit<SafetyIncident, "photos"> & {
  photos?: { name: string; url: string }[];
};
const adapt = (row: WireIncident): SafetyIncident => ({
  ...row,
  photos: (row.photos || []).map((p) => fileUrl(p.url)),
});
export const HAZARD_TYPES = ["设施隐患", "消防隐患", "秩序隐患", "其他"] as const;
const base = (hazard: boolean) => hazard ? "/api/student_hazard" : "/api/safety_incident";
export const incidentOptions = (hazard = false) =>
  requestApi<{
    classes: Option[];
  }>({ path: `${base(hazard)}/options` });
export const incidentStudents = (class_id: string, day: string, hazard = false) =>
  requestApi<Option[]>({ path: `${base(hazard)}/students`, data: { class_id, day } });
export async function listIncidents(params: Record<string, unknown>, hazard = false) {
  const data = await requestApi<{ items: WireIncident[]; total: number }>({
    path: base(hazard),
    data: compactQuery(params),
  });
  return { ...data, items: data.items.map(adapt) };
}
export const getIncident = async (id: string, hazard = false) =>
  adapt(
    await requestApi<WireIncident>({ path: `${base(hazard)}/${id}`, timeout: 30000 }),
  );
export const createIncident = async (data: Record<string, unknown>, hazard = false) =>
  adapt(
    await requestApi<WireIncident>({
      method: "POST",
      path: base(hazard),
      data,
      timeout: 30000,
    }),
  );
export const processIncident = async (
  id: string,
  data: Record<string, unknown>,
  hazard = false,
) =>
  adapt(
    await requestApi<WireIncident>({
      method: "POST",
      path: `${base(hazard)}/${id}/process`,
      data,
    }),
  );
