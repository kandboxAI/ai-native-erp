import { requestApi } from "@/api/client";

export interface LeaveOption { value: string; label: string }
export type LeaveArrangement = "pending" | "substitute" | "self_study";
export interface TeacherLeaveLesson {
  id: string; schedule_entry_id: string; occurrence_date: string; occurrence_date_source: string;
  class_name?: string; course_name?: string; period_count: number; arrange_code: LeaveArrangement | "cancel";
  arrange_label: string; substitute_teacher_name?: string; is_required: boolean; remark?: string;
}
export interface SubstituteRecommendation {
  candidates: { teacher_id: string; teacher_name: string; reasons: string[]; tags: string[]; priority_group: number }[];
  suggestion?: string | null;
}
export interface TeacherLeaveItem {
  can_arrange?: boolean;
  substitute_exclude_ids?: string[];
  id: string; leave_no: string; teacher_name?: string; leave_type_label: string;
  from_at: string; to_at: string; leave_days: number; reason?: string;
  status_code: string; status_label: string; review_note?: string; reviewed_at?: string;
  can_withdraw?: boolean; item_count: number; arranged_count: number;
  items?: TeacherLeaveLesson[];
}
const path = "/api/education/teacher-leaves";
export const getTeacherLeaveOptions = () => requestApi<{leave_types: LeaveOption[]; statuses: LeaveOption[]; teachers: LeaveOption[]}>({ path: `${path}/options` });
export const listMyTeacherLeaves = (page: number, status?: string) => requestApi<{items: TeacherLeaveItem[]; total: number}>({
  path: `${path}/list`, method: "POST", data: { mine: true, page, page_size: 20, status_code: status || undefined }
});
export const listTeacherLeaveReviews = (page: number, status?: string) => requestApi<{items: TeacherLeaveItem[]; total: number}>({
  path: `${path}/list`, method: "POST", data: { mine: false, page, page_size: 20, status_code: status || undefined },
});
export const reviewTeacherLeave = (id: string, approved: boolean, review_note: string) =>
  requestApi<TeacherLeaveItem>({
    path: `${path}/${encodeURIComponent(id)}/review`, method: "POST", timeout: 30000, data: { approved, review_note },
  });
export const getTeacherLeave = (id: string) => requestApi<TeacherLeaveItem>({ path: `${path}/${encodeURIComponent(id)}` });
export const createTeacherLeave = (data: {leave_type_code: string; from_at: string; to_at: string; reason: string}) =>
  requestApi<TeacherLeaveItem>({ path, method: "POST", data });
export const withdrawTeacherLeave = (id: string) => requestApi<TeacherLeaveItem>({ path: `${path}/${encodeURIComponent(id)}/withdraw`, method: "POST" });


export const recommendLeaveSubstitutes = (id: string, lesson: TeacherLeaveLesson) =>
  requestApi<SubstituteRecommendation>({
    path: `${path}/${encodeURIComponent(id)}/recommend`,
    data: { schedule_entry_id: lesson.schedule_entry_id, occurrence_date: lesson.occurrence_date },
    timeout: 30000,
  });

export const saveLeaveArrangement = (id: string, lesson: TeacherLeaveLesson, code: LeaveArrangement, teacherId?: string) =>
  requestApi<TeacherLeaveItem>({
    path: `${path}/${encodeURIComponent(id)}/items`, method: "POST", timeout: 30000,
    data: { items: [{
      schedule_entry_id: lesson.schedule_entry_id,
      occurrence_date: lesson.occurrence_date,
      occurrence_date_source: lesson.occurrence_date_source,
      arrange_code: code,
      substitute_teacher_id: code === "substitute" ? teacherId : null,
      is_required: lesson.is_required,
      remark: lesson.remark,
    }] },
  });
