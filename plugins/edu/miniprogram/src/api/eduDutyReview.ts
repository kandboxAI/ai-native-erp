import { requestApi } from "@/api/client";

export interface DutyReviewTask {
  result_message?: string;
  id: string;
  class_id: string;
  class_name: string;
  title: string;
  rule_key: string;
  period_start: string;
  period_end: string;
  status_code: "pending" | "recorded" | "explained" | "exempt" | "expired";
  check_date: string;
  summary: string;
  handling_note: string;
  created_at: string;
  target: string;
  web_target: string;
  web_entry_target: string;
}
const base = "/api/duty_eight/teacher/review-tasks";
export const listReviewTasks = (data: Record<string, unknown> = {}) =>
  requestApi<{
    items: DutyReviewTask[];
    total: number;
    page: number;
    page_size: number;
  }>({ path: base, data });
export const handleReviewTask = (
  id: string,
  action: "recheck" | "explain" | "exempt",
  note = "",
) =>
  requestApi<DutyReviewTask>({
    path: `${base}/${id}/handle`,
    method: "POST",
    data: { action, note },
  });
