import { http } from "@/utils/http";

type Envelope<T> = { code: number; message: string; data: T };
export type DailyReportInput = {
  report_date: string;
  work_content: string;
  next_plan: string | null;
  blockers: string | null;
};
export type FeedbackUpdate = {
  task_id: string;
  updated_at: string;
  status_code: string | null;
  progress_rate: number | null;
  added_hours: number;
  blocker: string;
};
export type DailyReportTaskLink = {
  progress_rate?: number;
  actual_hours?: string;
  updated_at?: string;
  is_synced?: boolean;
  suggestion?: Partial<Omit<FeedbackUpdate, "added_hours">> & { added_hours?: string };
  sections: ("work_content" | "next_plan" | "blockers")[];
  priority_code: string;
  planned_end_at: string | null;
  estimated_hours: string;
  pending_predecessors: number;
  id: string;
  task_name: string;
  project_name: string;
  status_code: string;
};
export type PreviousPlan = {
  report_date: string;
  next_plan: string | null;
  tasks: DailyReportTaskLink[];
};
export type DailyReportRow = DailyReportInput & {
  id: string;
  status_code: "draft" | "submitted";
  review_text: string;
  can_confirm: boolean;
  review_id?: string;
  analysis_error: string;
  employee_name: string;
  org_name: string;
  project_id?: string | null;
  task_id?: string | null;
  project_name: string;
  task_name: string;
  linked_tasks: DailyReportTaskLink[];
  unreported_tasks: DailyReportTaskLink[];
  updated_at: string;
  can_edit: boolean;
};
export type DailyReportOptions = {
  can_view_all: boolean;
  can_write: boolean;
  write_unavailable_reason: string;
  employee_name: string;
  today: string;
  projects: Array<{ id: string; project_name: string }>;
  filter_projects: Array<{ id: string; project_name: string }>;
  tasks: Array<{ id: string; project_id: string; task_name: string }>;
};
export const dailyReportApi = {
  previousPlan: (report_date: string, exclude_id?: string) =>
    http.request<Envelope<PreviousPlan | null>>("get", "/api/mini/daily-reports/previous-plan", {
      params: { report_date, exclude_id },
    }),
  detail: (id: string) =>
    http.request<Envelope<DailyReportRow>>(
      "get",
      `/api/mini/daily-reports/${encodeURIComponent(id)}`,
    ),
  options: () =>
    http.request<Envelope<DailyReportOptions>>(
      "get",
      "/api/mini/daily-reports/options",
    ),
  list: (params: {
    page: number;
    page_size: number;
    mine: boolean;
    keyword?: string;
    project_id?: string;
    start_date?: string;
    end_date?: string;
  }) =>
    http.request<Envelope<{ items: DailyReportRow[]; total: number }>>(
      "get",
      "/api/mini/daily-reports",
      { params },
    ),
  save: (id: string, data: DailyReportInput) =>
    http.request<Envelope<DailyReportRow>>(
      id ? "put" : "post",
      `/api/mini/daily-reports${id ? `/${id}` : ""}`,
      { data },
    ),
  confirm: (id: string, reviewId: string, updates: FeedbackUpdate[]) =>
    http.request<Envelope<DailyReportRow>>(
      "post",
      `/api/mini/daily-reports/${encodeURIComponent(id)}/confirm`,
      { data: { review_id: reviewId, updates } },
    ),
  updateTaskStatus: (taskId: string, statusCode: string) =>
    http.request<Envelope<{ id: string; status_code: string }>>(
      "patch",
      `/api/mini/daily-reports/tasks/${encodeURIComponent(taskId)}`,
      { data: { status_code: statusCode } },
    ),
};
