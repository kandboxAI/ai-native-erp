import { http } from "@/utils/http";

export type LeaveSummaryDetail = {
  id: string;
  leave_type: string;
  from_at: string;
  to_at: string;
  month_days: number;
  leave_hours: number;
  affected_lesson_count: number;
  affected_period_count: number;
};
export type LeaveSummaryRow = {
  teacher_id: string;
  teacher_no: string;
  teacher_name: string;
  month: string;
  leave_days: number;
  leave_count: number;
  leave_hours: number;
  affected_lesson_count: number;
  affected_period_count: number;
  details: LeaveSummaryDetail[];
} & Record<`${string}_days`, number>;
export type LeaveSummaryQuery = {
  month: string;
  keyword: string;
  page: number;
  page_size: number;
};
export const getLeaveSummary = (data: LeaveSummaryQuery) =>
  http.request<{
    data: {
      items: LeaveSummaryRow[];
      total: number;
      summary: {
        teacher_count: number;
        leave_count: number;
        leave_days: number;
        leave_hours: number;
        affected_lesson_count: number;
        affected_period_count: number;
      };
    };
  }>("post", "/api/education/teacher-leaves/summary/list", { data });
export const exportLeaveSummary = (data: LeaveSummaryQuery) =>
  http.request<Blob>("post", "/api/education/teacher-leaves/summary/export", {
    data,
    responseType: "blob",
  });
