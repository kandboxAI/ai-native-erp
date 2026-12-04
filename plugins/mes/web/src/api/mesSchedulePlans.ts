import { http } from "@/utils/http/index";
import type { ApiResponse, MesPage } from "./mes";
import type { TrialSolve, TrialResult } from "./mesScheduleTrial";
export type ReadinessInput = {
  work_order_id: string;
  readiness_kind_code: "material" | "drawing" | "program" | "tool";
  expected_at: string;
  is_confirmed: boolean;
};
export type SchedulePlan = {
  id: string;
  org_id: string;
  plan_no: string;
  plan_name: string;
  version_no: number;
  status_code: string;
  solver_result_code?: string;
  window_start_at: string;
  window_end_at: string;
  created_at: string;
  updated_at?: string;
  confirmed_at?: string | null;
};
export type PlanSegment = {
  id: string;
  plan_operation_id: string;
  work_order_no: string;
  operation_name: string;
  production_phase_code: string;
  segment_type_code: string;
  planned_start_at: string;
  planned_end_at: string;
  production_person_id: string | null;
  person_no_snapshot: string | null;
  production_person_name?: string | null;
  equipment_id: string | null;
  equipment_name_snapshot: string | null;
  equipment_name?: string | null;
  person_capacity_units_snapshot: number;
  is_equipment_occupied: boolean;
  is_independent_inspection: boolean;
};
type RiskOperation = {
  plan_operation_id: string;
  work_order_id: string;
  work_order_no: string;
  operation_name: string;
};
type RiskEquipment = { equipment_id: string; equipment_name: string };
export type PlanRisks = {
  is_current: boolean;
  bottleneck_percent: number;
  conflict_total: number;
  loads: Array<
    RiskEquipment & {
      day: string;
      planned_minutes: number;
      other_minutes: number;
      available_minutes: number | null;
      load_percent: number | null;
      is_bottleneck: boolean;
    }
  >;
  conflicts: Array<
    RiskEquipment & {
      kind: "overlap" | "reserved" | "unknown" | "calendar";
      start_at: string;
      end_at: string;
      operation: RiskOperation;
      other_operation: RiskOperation | null;
      visible_sources: Array<Pick<RiskOperation, "work_order_no" | "operation_name">>;
    }
  >;
  delays: Array<{
    work_order_id: string;
    work_order_no: string;
    due_at: string;
    estimated_at: string;
    delay_minutes: number;
    basis: "shipping" | "inspection";
    operations: Array<Pick<RiskOperation, "plan_operation_id" | "operation_name">>;
  }>;
};
export type PlanAssignment = {
  start_at: string;
  end_at: string;
  equipment_name: string | null;
  production_person_name: string | null;
};
export type PlanAdjustment = {
  previous_plan_id: string;
  previous_plan_no: string;
  actor_user_id: string | null;
  actor_name: string | null;
  created_at: string;
  note: string;
  changes: Array<{
    work_order_no: string;
    operation_name: string;
    is_requested: boolean;
    before: PlanAssignment;
    after: PlanAssignment;
  }>;
};
export type PlanAdjustmentBody = {
  version_no: number;
  operation_id: string;
  note: string;
  planned_start_at?: string;
  equipment_id?: string;
  production_person_id?: string;
};
type AdjustmentOption = { id: string; label: string };
export type PlanDetail = SchedulePlan & {
  risk_issues?: string[];
  risk_detail?: PlanRisks;
  adjustment?: PlanAdjustment | null;
  adjustment_options?: Record<string, {
    planned_start_at: string;
    equipment: AdjustmentOption[];
    people: AdjustmentOption[];
  }>;
  readiness: Array<
    ReadinessInput & {
      id: string;
      version_no: number;
      confirmed_at?: string | null;
    }
  >;
  result: TrialResult;
  operations: Array<{
    id: string;
    operation_id: string;
    work_order_id: string;
    work_order_no: string;
    operation_name: string;
    is_scheduled: boolean;
    planned_start_at: string | null;
    planned_end_at: string | null;
  }>;
  segments: PlanSegment[];
};
const base = "/api/mes/schedule-plans";
export async function createSchedulePlan(
  body: TrialSolve & { plan_name: string; readiness: ReadinessInput[] },
) {
  return (
    await http.request<ApiResponse<TrialResult>>("post", base, {
      data: body,
      timeout: 120000,
    })
  ).data;
}
export async function schedulePlans(params: Record<string, unknown>) {
  return (
    await http.request<ApiResponse<MesPage<SchedulePlan>>>("get", base, {
      params,
    })
  ).data;
}
export async function schedulePlan(id: string) {
  return (await http.request<ApiResponse<PlanDetail>>("get", `${base}/${id}/review`))
    .data;
}
export async function savePlanReadiness(
  id: string,
  readiness: Array<ReadinessInput & { version_no: number }>,
) {
  return (
    await http.request<ApiResponse<{ updated: number }>>(
      "put",
      `${base}/${id}/readiness`,
      { data: { readiness } },
    )
  ).data;
}
export async function schedulePlanCommand(
  id: string,
  action: "apply" | "cancel",
  version: number,
  note: string,
) {
  return (
    await http.request<ApiResponse<SchedulePlan>>(
      "post",
      `${base}/${id}/${action}`,
      { data: { version_no: version, note } },
    )
  ).data;
}
export async function adjustSchedulePlan(id: string, body: PlanAdjustmentBody) {
  return (
    await http.request<ApiResponse<SchedulePlan>>("post", `${base}/${id}/adjust`, {
      data: body,
      timeout: 120000,
    })
  ).data;
}
