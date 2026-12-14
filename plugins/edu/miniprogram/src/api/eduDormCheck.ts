import { requestApi } from "@/api/client";
import { fileUrl, type FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";
export const STUDENT_STATUS_OPTIONS = [
  "在寝",
  "晚归",
  "未归",
  "请假不在",
] as const;
export type DormStudentStatus = (typeof STUDENT_STATUS_OPTIONS)[number];
export type DormOccupantCheck = {
  can_use_in_portrait?: boolean;
  student: string;
  student_no: string;
  student_name: string;
  class_name: string;
  bed_no: string;
  status: DormStudentStatus;
  checked: boolean;
};
export type DormCheckRecord = {
  id: string;
  version: number;
  date: string;
  building: string;
  room: string;
  result: string;
  remark: string;
  /** 照片临时签名地址 */
  photos?: string[];
  inspector: string;
  checked_at: string;
  occupants: DormOccupantCheck[];
};
export type RoomWithCheck = {
  room_id: string;
  building: string;
  room: string;
  occupants: DormOccupantCheck[];
  check: DormCheckRecord | null;
  record: DormCheckRecord | null;
  check_id: string | null;
  version: number | null;
  can_write: boolean;
};
export type BuildingSummary = {
  building: string;
  should: number;
  checked: number;
  pending: number;
  ok: number;
  issue: number;
};
const base = "/api/education/dormitory/mobile";
const clean = (v: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(v).filter(([, x]) => x !== "" && x != null),
  );
type WireRecord = Omit<DormCheckRecord, "photos"> & { photos?: FileItem[] };
type WireRoom = Omit<RoomWithCheck, "check" | "record"> & {
  check: WireRecord | null;
  record: WireRecord | null;
};
type RoomList = { date: string; items: RoomWithCheck[]; can_write: boolean };
const adaptRecord = (r: WireRecord | null): DormCheckRecord | null =>
  r && { ...r, photos: (r.photos || []).map((p) => fileUrl(p.url)) };
const adaptRooms = (data: Omit<RoomList, "items"> & { items: WireRoom[] }) => ({
  ...data,
  items: data.items.map((row) => ({
    ...row,
    check: adaptRecord(row.check),
    record: adaptRecord(row.record),
  })),
});
export type DormDuty = { id: string; duty_date: string; starts_at: string; ends_at: string; teachers: { id: string; name: string }[] };
export const getDormContexts = () => requestApi<{can_standard: boolean; duties: DormDuty[]; default_duty_id: string | null}>({path: `${base}/context`});
export const listDormRooms = async (building = "", class_id = "", duty_id = "") =>
  adaptRooms(
    await requestApi<Omit<RoomList, "items"> & { items: WireRoom[] }>({
      path: `${base}/rooms`,
      data: clean({ building, class_id, duty_id }),
      timeout: 30000,
    }),
  );
export const getDormRoom = async (room_id: string, class_id = "", duty_id = "") =>
  adaptRooms(
    await requestApi<Omit<RoomList, "items"> & { items: WireRoom[] }>({
      path: `${base}/rooms/${room_id}`,
      data: clean({ class_id, duty_id }),
      timeout: 30000,
    }),
  );
export const saveRoomCheck = (data: {
  room_id: string;
  class_id?: string;
  duty_id?: string;
  check_id: string | null;
  version: number | null;
  remark: string;
  photo_id: string;
  occupants: { student_id: string; status: DormStudentStatus; can_use_in_portrait?: boolean }[];
}) =>
  requestApi<{ id: string; version: number }>({
    path: `${base}/checks`,
    method: "POST",
    data: clean(data),
    timeout: 30000,
  });
export function buildingSummaries(rooms: RoomWithCheck[]): BuildingSummary[] {
  const result = new Map<string, BuildingSummary>();
  for (const r of rooms) {
    const summary = result.get(r.building) || {
      building: r.building,
      should: 0,
      checked: 0,
      pending: 0,
      ok: 0,
      issue: 0,
    };
    summary.should++;
    if (!r.check) summary.pending++;
    else {
      summary.checked++;
      if (r.check.result === "全部在寝") summary.ok++;
      else summary.issue++;
    }
    result.set(r.building, summary);
  }
  return [...result.values()];
}
export const resultTone = (result?: string) =>
  !result ? "pending" : result === "全部在寝" ? "ok" : "issue";
export const roomSummary = (check: DormCheckRecord | null) =>
  check ? (check.result === "全部在寝" ? "在寝正常" : "查寝异常") : "未查";
export const statusTone = (status: string) =>
  status === "在寝"
    ? "ok"
    : status === "晚归"
      ? "late"
      : status === "请假不在"
        ? "leave"
        : "issue";
