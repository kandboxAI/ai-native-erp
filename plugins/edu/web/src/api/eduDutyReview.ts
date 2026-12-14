import { http } from "@/utils/http";

export interface DutyReviewTask {
  result_message?: string;
  id: string;
  class_id?: string;
  rule_key?: string;
  class_name: string;
  title: string;
  period_start: string;
  period_end: string;
  summary: string;
  status_code: "pending" | "recorded" | "explained" | "exempt" | "expired";
  handling_note: string;
  web_target?: string;
  web_entry_target?: string;
}
const base = "/api/duty_eight/teacher/review-tasks";
type Response<T> = { code: number; message: string; data: T };
export const listReviewTasks = (params: Record<string, unknown>) =>
  http.request<Response<{ items: DutyReviewTask[]; total: number }>>(
    "get",
    base,
    { params },
  );
export const handleReviewTask = (
  id: string,
  action: "recheck" | "explain" | "exempt",
  note = "",
) =>
  http.request<Response<DutyReviewTask>>("post", `${base}/${id}/handle`, {
    data: { action, note },
  });
