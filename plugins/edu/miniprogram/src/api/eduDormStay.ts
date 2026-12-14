import { requestApi } from "@/api/client";

export type StayRecord = {
  id: string;
  student: string;
  student_id?: string;
  student_no: string;
  student_name: string;
  class_name: string;
  gender?: string;
  building: string;
  room_no: string;
  bed_no: string;
  weekend_friday: string;
  stay_dates?: string[] | null;
  reason: string;
  operator: string;
  created_at: string;
};

export type StayStudent = {
  student: string;
  student_id: string;
  student_no: string;
  student_name: string;
  class_name: string;
  class_id?: string;
  gender: string;
  building?: string;
  room_no?: string;
  bed_no?: string;
  lodging?: string;
};

export type StayClassOption = {
  value: string;
  label: string;
  teacher: string;
  teacher_id: string;
};

type Page<T> = { items: T[]; total: number; page: number; page_size: number };

const base = "/api/education/dormitory";
const clean = (v: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(v).filter(([, x]) => x !== "" && x != null),
  );

function dateKey(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function addDays(base: string, days: number) {
  const date = new Date(`${base}T00:00:00`);
  date.setDate(date.getDate() + days);
  return dateKey(date);
}

/** 当前或即将到来的周末对应的周五。 */
export function currentWeekendFriday(d = new Date()) {
  const date = new Date(d);
  const day = date.getDay();
  if (day === 0) date.setDate(date.getDate() - 2);
  else if (day === 6) date.setDate(date.getDate() - 1);
  else if (day < 5) date.setDate(date.getDate() + (5 - day));
  return dateKey(date);
}

export function weekendOptions(count = 6) {
  const current = currentWeekendFriday();
  const start = addDays(current, -7);
  return Array.from({ length: count }, (_, index) => addDays(start, index * 7));
}

export function weekendLabel(friday: string) {
  if (!friday) return "";
  return `${friday.slice(5)} ~ ${addDays(friday, 2).slice(5)}`;
}

export function weekendDateOptions(friday: string) {
  const weekdays = ["五", "六", "日"];
  return weekdays.map((weekday, index) => {
    const value = addDays(friday, index);
    return { value, label: `${value.slice(5)} ${weekday}` };
  });
}

export function dormitoryText(row: {
  building?: string;
  room_no?: string;
  bed_no?: string;
}) {
  if (!row.building && !row.room_no) return "走读";
  return [row.building, row.room_no, row.bed_no ? `${row.bed_no}床` : ""]
    .filter(Boolean)
    .join(" ");
}

export const stayOptions = () =>
  requestApi<{
    rooms: unknown[];
    classes: StayClassOption[];
    teachers: Array<{ value: string; label: string }>;
  }>({
    path: `${base}/options`,
    data: { purpose: "stay" },
    timeout: 30000,
  });

export const listStayStudents = async (keyword = "") => {
  const rows = await requestApi<StayStudent[]>({
    path: `${base}/students`,
    data: clean({ keyword, purpose: "stay" }),
    timeout: 30000,
  });
  return rows
    .filter(row => row.lodging === "boarding")
    .map(row => ({
      ...row,
      student: row.student || row.student_id,
      student_id: row.student_id || row.student,
    }));
};

export const listStays = (params: {
  weekend_friday?: string;
  class_name?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) =>
  requestApi<Page<StayRecord>>({
    path: `${base}/stays`,
    data: clean({ page: 1, page_size: 100, ...params }),
    timeout: 30000,
  });

export const saveStay = (data: {
  id?: string;
  student_ids: string[];
  weekend_friday: string;
  stay_dates?: string[];
  reason?: string;
}) =>
  requestApi<{ ids: string[] }>({
    path: `${base}/stays`,
    method: "POST",
    data: clean(data),
    timeout: 30000,
  });

export const cancelStay = (id: string) =>
  requestApi<{ id: string }>({
    path: `${base}/stays/${id}`,
    method: "DELETE",
    timeout: 30000,
  });
