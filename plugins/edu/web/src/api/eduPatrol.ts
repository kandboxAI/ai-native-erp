import { http } from "@/utils/http/index";
import type { FileItem } from "@plugins/edu/web/src/api/eduFile";

const patrolBase = (student: boolean) =>
  student ? "/api/student_patrol" : "/api/patrol";

export type DataResult<T = any> = { code: number; message: string; data: T };
export type PageResult<T> = DataResult<{
  list: T[];
  total: number;
  page: number;
  page_size: number;
}>;

export type PatrolPoint = {
  location_id: string | null;
  location_name?: string | null;
  id: string;
  org_id: string;
  point_name: string;
  location_description?: string;
  latitude: number;
  longitude: number;
  radius_m: number;
  sort_no: number;
  is_active: boolean;
  created_at?: string;
};

export type PatrolRecord = {
  location_id?: string | null;
  point_latitude_snapshot?: number | null;
  point_longitude_snapshot?: number | null;
  radius_m_snapshot?: number | null;
  id: string;
  point_id: string;
  point_name: string;
  inspector_user_id: string;
  inspector_name: string;
  department_id?: string;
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
  device_info?: string;
  checked_at: string;
  elevator?: {
    elevator_id: string;
    elevator_name: string;
    equipment_no: string;
    inspection_date: string;
    handling_result?: string | null;
    backfill_reason?: string | null;
    voided_at?: string | null;
    void_reason?: string | null;
    items: { item_key: string; item_name: string; result_label: string }[];
  };
  /** 现场照片（file_attachment）；url 为临时签名链接 */
  photos?: FileItem[];
};

export type PatrolPointSettings = {
  org_id?: string | null;
  location_id: string;
  radius_m: number;
  sort_no: number;
  is_active: boolean;
};

export const getPatrolPoints = (data: Record<string, any>, student = false) =>
  http.request<PageResult<PatrolPoint>>(
    "post",
    `${patrolBase(student)}/points/list`,
    {
      data,
    },
  );

export const createPatrolPoint = (data: PatrolPointSettings, student = false) =>
  http.request<DataResult<PatrolPoint>>(
    "post",
    `${patrolBase(student)}/points`,
    { data },
  );

export const updatePatrolPoint = (
  id: string,
  data: PatrolPointSettings,
  student = false,
) =>
  http.request<DataResult<PatrolPoint>>(
    "put",
    `${patrolBase(student)}/points/${id}`,
    {
      data,
    },
  );

export const deletePatrolPoint = (id: string, student = false) =>
  http.request<DataResult<{ id: string; deleted: boolean }>>(
    "delete",
    `${patrolBase(student)}/points/${id}`,
  );

export const getPatrolRecords = (data: Record<string, any>, student = false) =>
  http.request<PageResult<PatrolRecord>>(
    "post",
    student
      ? `${patrolBase(true)}/records/list`
      : "/api/patrol/elevator-records/list",
    {
      data,
    },
  );

export const getPatrolRecord = (id: string, student = false) =>
  http.request<DataResult<PatrolRecord>>(
    "get",
    student
      ? `${patrolBase(true)}/records/${id}`
      : `/api/patrol/elevator-records/${id}`,
  );

export const deletePatrolRecord = (id: string, student = false) =>
  http.request<DataResult<{ id: string; deleted: boolean }>>(
    "delete",
    `${patrolBase(student)}/records/${id}`,
  );

export type ElevatorOption = {
  id: string;
  elevator_name: string;
  equipment_no: string;
};
export type ElevatorSettings = {
  location_id: string;
  elevator_name: string;
  equipment_no?: string;
  ledger_no?: string;
  manager_user_id?: string;
  is_active: boolean;
};
export type ElevatorDevice = ElevatorOption & {
  org_id: string;
  location_id: string;
  location_name?: string | null;
  ledger_no: string;
  manager_name: string;
  manager_user_id: string | null;
  is_active: boolean;
};
export type ElevatorManagerOption = {
  user_id: string;
  display_name: string;
  department_name?: string | null;
};
export type ElevatorLocationOption = {
  location_id: string;
  location_name: string;
  radius_m: number;
};

export const listElevatorLocations = (elevatorId?: string) =>
  http.request<DataResult<{ items: ElevatorLocationOption[] }>>(
    "get",
    "/api/patrol/elevators/location-options",
    { params: { elevator_id: elevatorId } },
  );

export const listElevatorManagers = (params: {
  location_id: string;
  elevator_id?: string;
  keyword: string;
}) =>
  http.request<
    DataResult<{ items: ElevatorManagerOption[]; has_more: boolean }>
  >("get", "/api/patrol/elevators/manager-options", { params });

export const listPatrolElevators = (params: {
  page: number;
  page_size: number;
}) =>
  http.request<DataResult<{ list: ElevatorDevice[]; total: number }>>(
    "get",
    "/api/patrol/elevators",
    { params },
  );

export const savePatrolElevator = (id: string, data: ElevatorSettings) =>
  http.request<DataResult<ElevatorDevice>>(
    id ? "put" : "post",
    id ? `/api/patrol/elevators/${id}` : "/api/patrol/elevators",
    { data },
  );

export const deletePatrolElevator = (id: string) =>
  http.request<DataResult<{ id: string; deleted: boolean }>>(
    "delete",
    `/api/patrol/elevators/${id}`,
  );

export const voidPatrolElevatorRecord = (id: string, reason: string) =>
  http.request<DataResult>("post", `/api/patrol/elevator-records/${id}/void`, {
    data: { reason },
  });

export const getPatrolElevatorReportOptions = () =>
  http.request<DataResult<{ list: ElevatorOption[]; month: string }>>(
    "get",
    "/api/patrol/elevator-reports/options",
  );

export const exportPatrolElevatorMonth = (data: {
  elevator_id: string;
  month: string;
}) =>
  http.request<Blob>("post", "/api/patrol/elevator-reports/safety-monthly", {
    data,
    responseType: "blob",
  });

export type ElevatorCycleItem = {
  id: string;
  item_key: string;
  category: string;
  item_name: string;
  content: string;
  result_code: string | null;
  result_label?: string;
  issue_description?: string;
  action_taken?: string;
  remark?: string;
};
export type ElevatorEvent = {
  id: string;
  status_code: string;
  note: string;
  actor_name: string;
  created_at: string;
  photos: { id: string; url: string }[];
};
export type ElevatorCycle = {
  id: string;
  elevator_id: string;
  elevator_name: string;
  inspection_type_code: string;
  inspection_type_label: string;
  inspection_date: string;
  period_start: string;
  period_end: string;
  inspector_user_id: string;
  status_code: string;
  status_label: string;
  version_no: number;
  inspector_name: string;
  reviewer_name?: string | null;
  items?: ElevatorCycleItem[];
  events?: ElevatorEvent[];
};
export type ElevatorHazard = {
  id: string;
  elevator_id: string;
  elevator_name: string;
  description: string;
  risk_level_code: string;
  risk_level_label: string;
  discovered_on: string;
  discoverer_user_id?: string | null;
  discoverer_name?: string | null;
  created_at: string;
  version_no: number;
  events?: ElevatorEvent[];
  responsible_name?: string | null;
  sources?: {
    inspection_type_code: string;
    inspection_date: string;
    item_name: string;
    record_id: string;
    photos: { id: string; url: string }[];
  }[];
};
export const listElevatorCycles = (data: Record<string, unknown>) =>
  http.request<DataResult<{ list: ElevatorCycle[]; total: number }>>(
    "post",
    "/api/patrol/elevator-cycles/list",
    { data },
  );
export const getElevatorCycle = (id: string) =>
  http.request<DataResult<ElevatorCycle>>(
    "get",
    `/api/patrol/elevator-cycles/${id}`,
  );
export const actElevatorCycle = (
  row: ElevatorCycle,
  action: "void",
  note: string,
) =>
  http.request<DataResult<ElevatorCycle>>(
    "post",
    `/api/patrol/elevator-cycles/${row.id}/action`,
    { data: { version_no: row.version_no, action, note } },
  );
export const listElevatorHazards = (data: Record<string, unknown>) =>
  http.request<DataResult<{ list: ElevatorHazard[]; total: number }>>(
    "post",
    "/api/patrol/elevator-hazards/list",
    { data },
  );
export const getElevatorHazard = (id: string) =>
  http.request<DataResult<ElevatorHazard>>(
    "get",
    `/api/patrol/elevator-hazards/${id}`,
  );

export type InspectionKind = "ordinary" | "daily" | "weekly" | "monthly";
export type InspectionRecord = {
  id: string;
  inspection_kind: InspectionKind;
  inspection_type_label: string;
  inspection_date: string;
  recorded_at: string;
  location_id: string | null;
  location_name: string | null;
  elevator_id: string | null;
  elevator_name: string | null;
  inspector_name: string;
  result_code: string;
  result_label: string;
  status_code: string;
  status_label: string;
  remark: string | null;
  hazard_count: number | null;
};
export type InspectionOption = { id: string; name: string };
export const listInspectionRecords = (data: Record<string, unknown>) =>
  http.request<PageResult<InspectionRecord>>(
    "post",
    "/api/patrol/inspection-records/list",
    { data },
  );
export const getInspectionFilters = () =>
  http.request<
    DataResult<{ locations: InspectionOption[]; elevators: InspectionOption[] }>
  >("get", "/api/patrol/inspection-records/filter-options");
export const getHazardFilters = () =>
  http.request<DataResult<{ elevators: InspectionOption[] }>>(
    "get",
    "/api/patrol/elevator-hazards/filter-options",
  );
