import { requestApi } from "@/api/client";
import type { FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";
export type SlotView = {
  key: string;
  seq: number;
  title: string;
  time: string;
  start: string;
  end: string;
  place: string;
  desc: string;
  mode: "punch" | "biz";
  linkUrl?: string;
  linkLabel?: string;
  status: "upcoming" | "open" | "done" | "late" | "missed";
  statusText: string;
  doneCount: number;
  needCount: number;
  evidence: string;
  punched_at: string;
  photo?: FileItem;
};
export type DutyBoard = {
  date: string;
  class_id: string;
  class_name: string;
  teacher_id: string;
  teacher: string;
  done: number;
  total: number;
  late: number;
  missed: number;
  slots: SlotView[];
};
export type DutyClass = {
  value: string;
  label: string;
  teacher_id: string;
  teacher: string;
};
const base = "/api/duty_eight/teacher";
export const dutyOptions = () =>
  requestApi<{ today: string; server_time: string; classes: DutyClass[] }>({
    path: `${base}/options`,
  });
export const dutyBoard = (class_id: string) =>
  requestApi<DutyBoard>({
    path: `${base}/board`,
    data: { class_id },
    timeout: 30000,
  });
export const savePunch = (data: {
  class_id: string;
  slot_key: string;
  photo_id: string;
}) =>
  requestApi<{ id: string; late: boolean }>({
    path: `${base}/punches`,
    method: "POST",
    data,
    timeout: 30000,
  });
