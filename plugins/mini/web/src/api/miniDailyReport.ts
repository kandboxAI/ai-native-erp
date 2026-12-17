import { http } from "@/utils/http";

type Envelope<T> = { code: number; message: string; data: T };
export type DailyReportInput = {
  report_date: string;
  project_id: string | null;
  task_id: string | null;
  work_content: string;
  next_plan: string | null;
  blockers: string | null;
};
export type DailyReportRow = DailyReportInput & {
  id: string;
  employee_name: string;
  org_name: string;
  project_name: string;
  task_name: string;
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
};
