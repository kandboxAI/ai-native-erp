import { http } from "@/utils/http";

export interface WarningMeasure {
  id: string;
  executor_user_id: string;
  executor_name: string;
  content: string;
  due_date: string;
  is_required: boolean;
  completed_at: string | null;
  result_note: string | null;
  can_complete: boolean;
}
export interface WarningTicket {
  id: string;
  name: string;
  org_id: string;
  student_name: string;
  student_group: string;
  class_id: string;
  rule: string;
  rule_title: string;
  category: string;
  level: string;
  status: string;
  status_code: string;
  trigger_date: string;
  owner_name: string;
  assignee_user_id: string | null;
  deadline: string;
  is_overdue: boolean;
  is_ready_to_close: boolean;
  verified_note: string | null;
  close_note: string | null;
  can_handle: boolean;
  can_assign: boolean;
  can_review: boolean;
  can_execute: boolean;
  rule_snapshot: { review_days?: number };
  ai: { summary: string };
}
export interface WarningDetail extends WarningTicket {
  closure_blockers: string[];
  review_close_blockers: string[];
  exception_close_blockers: string[];
  latest_review_is_current: boolean;
  plan: {
    goal: string;
    criteria: string;
    start_date: string;
    review_date: string;
  } | null;
  measures: WarningMeasure[];
  reviews: {
    id: string;
    created_at: string;
    note: string;
    is_goal_met: boolean;
    is_source_resolved: boolean;
  }[];
  bases: {
    id: string;
    description_snapshot: string;
    is_resolved: boolean;
    score_id: string | null;
    resolution_score_id: string | null;
    score_options?: { value: string; label: string }[];
  }[];
  followups: {
    date: string;
    visitor: string;
    content: string;
    kind_code: string;
  }[];
  assignees: { value: string; label: string }[];
  score_options?: { value: string; label: string }[];
}
type Result<T> = { code: number; message: string; data: T };
export interface WarningPage {
  list: WarningTicket[];
  total: number;
  summary: {
    total: number;
    pending: number;
    following: number;
    reviewing: number;
    closed: number;
  };
}
const base = "/api/education";
async function warningRequest<T>(
  method: "get" | "post" | "put",
  url: string,
  options?: { params?: Record<string, unknown>; data?: Record<string, unknown> },
): Promise<Result<T>> {
  const response = await http.request<Result<T>>(method, url, options);
  // 兼容网关以 HTTP 200 返回业务错误的情况，失败时不能显示“已保存”。
  if (response.code !== 0) throw new Error(response.message || "预警操作失败");
  return response;
}
export const listStudentWarnings = (params: Record<string, unknown>) =>
  warningRequest<WarningPage>("get", `${base}/warnings`, { params });
export const studentWarningDetail = (id: string) =>
  warningRequest<WarningDetail>("get", `${base}/warnings/${id}`);
export const studentWarningOptions = () =>
  warningRequest<{
      classes: { value: string; label: string }[];
      assignees: { value: string; label: string }[];
    }>("get", `${base}/warnings/options`);
export const actStudentWarning = (data: Record<string, unknown>) =>
  warningRequest<WarningDetail>("post", `${base}/warnings/action`, {
    data,
  });
export const saveStudentHelpPlan = (
  id: string,
  data: Record<string, unknown>,
) =>
  warningRequest<WarningDetail>("put", `${base}/warnings/${id}/plan`, {
    data,
  });
export const saveStudentWarningRule = (data: Record<string, unknown>) =>
  warningRequest<unknown>("post", `${base}/warning-rules`, { data });
