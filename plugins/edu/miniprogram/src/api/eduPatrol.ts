import { requestApi } from "@/api/client";
import { fileUrl, type FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";

const patrolBase = (student: boolean) => student ? "/api/student_patrol" : "/api/patrol";

export type ElevatorOption = { id: string; elevator_name: string; equipment_no: string };
export type ElevatorChecklist = {
  items: { item_key: string; item_name: string }[];
  results: { result_code: string; label: string; symbol: string }[];
};

export type PatrolPoint = {
  location_id?: string | null;
  location_name?: string | null;
  id: string;
  point_name: string;
  location_description?: string;
  latitude: number;
  longitude: number;
  radius_m: number;
  elevators?: ElevatorOption[];
};

export type PatrolRecord = {
  location_id?: string | null;
  point_latitude_snapshot?: number | null;
  point_longitude_snapshot?: number | null;
  radius_m_snapshot?: number | null;
  id: string;
  point_id: string;
  point_name: string;
  inspector_name: string;
  department_name?: string;
  latitude: number;
  longitude: number;
  location_accuracy_m?: number;
  distance_m: number;
  range_status_code: "inside" | "outside";
  range_status_label: string;
  result_code: "normal" | "abnormal";
  result_label: string;
  remark?: string;
  outside_reason?: string;
  checked_at: string;
  elevator?: {
    elevator_name: string;
    equipment_no: string;
    inspection_date: string;
    handling_result?: string | null;
    backfill_reason?: string | null;
    voided_at?: string | null;
    void_reason?: string | null;
    items: { item_key: string; item_name: string; result_label: string }[];
  };
  photos?: FileItem[];
};

export const getPatrolPointOptions = (student = false) =>
  requestApi<{
    list: PatrolPoint[];
    elevator_checklist?: ElevatorChecklist;
    elevator_cycle_checklists?: Record<string, CycleChecklist>;
    can_backfill?: boolean;
    business_date?: string;
  }>({ path: student ? `${patrolBase(true)}/points/options` : "/api/patrol/elevator-records/point-options" });

export const getMyPatrolRecords = (data: Record<string, any> = {}, student = false) =>
  requestApi<{
    list: PatrolRecord[];
    total: number;
    page: number;
    page_size: number;
  }>({
    path: `${patrolBase(student)}/${student ? "records" : "elevator-records"}/mine`,
    method: "POST",
    data,
  });

export const getMyPatrolRecord = (id: string, student = false) =>
  requestApi<PatrolRecord>({
    path: `${patrolBase(student)}/${student ? "records" : "elevator-records"}/mine/${encodeURIComponent(id)}`,
  });

export async function submitPatrolCheckin(
  photoIds: string[],
  data: {
    point_id: string;
    location_id?: string;
    latitude: number;
    longitude: number;
    location_accuracy_m?: number;
    result_code: "normal" | "abnormal";
    remark?: string;
    outside_reason?: string;
    device_info?: string;
    elevator?: {
      elevator_id: string;
      results: Record<string, string>;
      handling_result?: string;
      inspection_date?: string;
      backfill_reason?: string;
      hazards?: (HazardRegistration & { item_key: string })[];
    };
  },
  student = false,
): Promise<PatrolRecord> {
  return requestApi<PatrolRecord>({
    path: `${patrolBase(student)}/${data.elevator && !student ? "elevator-records" : "records"}/check-in`,
    method: "POST",
    data: { ...data, photo_ids: photoIds },
    timeout: 20000,
  });
}

/** 现场照片的临时签名地址；记录详情已经携带全部 photos。 */
export const patrolPhotoUrls = (record: PatrolRecord) =>
  (record.photos || []).map((photo) => fileUrl(photo.url));

export type CycleAnswer = {
  id?: string; item_key: string; item_name?: string; category?: string; content?: string;
  result_code: string | null; result_label?: string; issue_description?: string; action_taken?: string; remark?: string;
  hazard?: HazardDraft | null; hazard_id?: string | null; hazard_assignee_name?: string | null;
};
export type HazardDraft = {
  risk_level_code?: "unassessed" | "general" | "larger" | "major" | null;
  description?: string;
};
export type HazardRegistration = {
  risk_level_code: "unassessed" | "general" | "larger" | "major";
  description?: string;
};
export type CycleChecklist = {
  label: string; items: { item_key: string; item_name: string; category: string; content: string }[];
  results: { result_code: string; label: string }[];
};
export type CycleEvent = {
  id: string; note: string; actor_name: string; created_at: string; photos: { id: string; url: string }[];
};
export type ElevatorCycle = {
  id: string; elevator_id: string; elevator_name: string; inspection_type_code: string; inspection_type_label: string;
  inspection_date: string; period_start: string; period_end: string; status_code: string; status_label: string;
  version_no: number; inspector_name: string; reviewer_name?: string | null; created_by: string;
  backfill_reason?: string; items?: CycleAnswer[]; events?: CycleEvent[];
};
export type HazardSource = {
  inspection_type_code: string; inspection_date: string; item_name: string; record_id: string;
  photos: { id: string; url: string }[];
};
export type ElevatorHazard = {
  id: string; elevator_id: string; elevator_name: string; description: string; risk_level_label: string;
  risk_level_code: string; discovered_on: string; discoverer_user_id?: string | null; discoverer_name?: string | null;
  created_at: string; version_no: number; events?: CycleEvent[]; sources?: HazardSource[];
};
export const getElevatorCycles = (data: Record<string, unknown>) =>
  requestApi<{ list: ElevatorCycle[]; total: number }>({ path: "/api/patrol/elevator-cycles/list", method: "POST", data });
export const getElevatorCycle = (id: string) =>
  requestApi<ElevatorCycle>({ path: `/api/patrol/elevator-cycles/${encodeURIComponent(id)}?mine=true` });
export const createElevatorCycle = (data: Record<string, unknown>) =>
  requestApi<ElevatorCycle>({ path: "/api/patrol/elevator-cycles", method: "POST", data, timeout: 20000 });
export const getElevatorHazards = (data: Record<string, unknown>) =>
  requestApi<{ list: ElevatorHazard[]; total: number }>({ path: "/api/patrol/elevator-hazards/list", method: "POST", data });
export const getElevatorHazard = (id: string) =>
  requestApi<ElevatorHazard>({ path: `/api/patrol/elevator-hazards/${encodeURIComponent(id)}` });
