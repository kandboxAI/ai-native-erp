import { http } from "@/utils/http/index";
export { todayText } from "@plugins/edu/web/src/api/eduHygiene";
export type DutySlot = {
  key: string;
  seq: number;
  title: string;
  time: string;
  place: string;
  evidence: string;
  status: string;
  statusText: string;
  punched_at: string;
  photo?: { name: string; url: string };
  remark?: string;
};
export type DutyDayRow = {
  id: string;
  date: string;
  class_id: string;
  class_name: string;
  teacher_id: string;
  teacher: string;
  done: number;
  total: number;
  late: number;
  missed: number;
  slots: DutySlot[];
};
type Response<T> = { code: number; message: string; data: T };
export const listDutyDays = (params: Record<string, unknown>) =>
  http.request<Response<{ items: DutyDayRow[]; total: number }>>(
    "get",
    "/api/duty_eight",
    {
      params: Object.fromEntries(
        Object.entries(params).filter(([, v]) => v !== "" && v != null),
      ),
    },
  );
export const getDutyDay = (
  row: Pick<DutyDayRow, "date" | "class_id" | "teacher_id">,
) =>
  http.request<Response<DutyDayRow>>("get", "/api/duty_eight/board", {
    params: {
      date: row.date,
      class_id: row.class_id,
      teacher_id: row.teacher_id,
    },
    timeout: 30000,
  });
export const statusTagType = (
  status: string,
): "success" | "warning" | "danger" | "info" =>
  status === "done"
    ? "success"
    : status === "late"
      ? "warning"
      : status === "missed"
        ? "danger"
        : "info";
