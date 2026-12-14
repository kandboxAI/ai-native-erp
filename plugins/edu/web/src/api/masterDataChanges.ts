import { http } from "@/utils/http";
import type { DataResult } from "./education";

export const masterDataEntities = new Set([
  "academicYear",
  "term",
  "major",
  "teacher",
  "course",
  "room",
  "timeSlot",
  "class",
  "classMajor",
  "courseOffering",
  "student",
  "guardian",
]);
export type FieldChange = {
  field: string;
  label: string;
  before: unknown;
  after: unknown;
  before_display?: string;
  after_display?: string;
};
export type ChangeRecord = {
  id: string;
  target_id: string;
  target_label: string;
  action: string;
  actor_name: string;
  changed_at: string;
  request_id?: string | null;
  changes: FieldChange[];
};
export function getMasterDataChanges(params: {
  entity: string;
  record_id?: string;
  actor?: string;
  start?: string;
  end?: string;
  page: number;
  page_size: number;
}) {
  return http.request<DataResult<{ list: ChangeRecord[]; total: number }>>(
    "get",
    "/api/education/master-data/changes",
    { params },
  );
}
