/* ───────── 教师请假与代课推荐（需求 4 / B-4） ───────── */

import { http } from "@/utils/http";

type ApiResult<T = any> = { code?: number; message?: string; data: T };
type ApiPage<T = any> = ApiResult<{
  items: T[];
  total: number;
  page: number;
  page_size: number;
}>;
export type Option = { value: string; label: string };

export type TeacherLeaveStatus =
  "draft" | "submitted" | "approved" | "rejected" | "withdrawn";

/** 处置方式；字典 `edu_teacher_leave_arrange` */
export type LeaveArrangeCode =
  "pending" | "substitute" | "self_study" | "cancel";

export type TeacherLeaveItem = {
  id: string;
  schedule_entry_id: string;
  occurrence_date: string;
  occurrence_date_source: string;
  course_name?: string | null;
  class_name?: string | null;
  period_count: number;
  weekday?: number | null;
  arrange_code: LeaveArrangeCode;
  arrange_label: string;
  substitute_teacher_id?: string | null;
  substitute_teacher_name?: string | null;
  recommended_teacher_id?: string | null;
  schedule_change_id?: string | null;
  is_required: boolean;
  remark?: string | null;
};

export type TeacherLeave = {
  can_arrange?: boolean;
  can_withdraw?: boolean;
  can_resubmit?: boolean;
  id: string;
  leave_no: string;
  teacher_id: string;
  teacher_no?: string | null;
  teacher_name?: string | null;
  leave_type_code: string;
  leave_type_label: string;
  /** 年假/婚假/丧假/产假/公假不扣薪（后端 `PAID_LEAVE_TYPES`） */
  is_paid_leave: boolean;
  from_at: string;
  to_at: string;
  leave_days: number | null;
  reason?: string | null;
  status_code: TeacherLeaveStatus;
  status_label: string;
  submitted_at?: string | null;
  reviewed_at?: string | null;
  review_note?: string | null;
  updated_at?: string | null;
  items?: TeacherLeaveItem[];
  item_count?: number;
  arranged_count?: number;
  period_count?: number;
  /**
   * 不能担任代课教师的 id 集合（当前含请假人本人）。
   * 后端写入时也会兜底拒绝，这里用于让代课下拉过滤掉「自己给自己代课」这种选项。
   */
  substitute_exclude_ids?: string[];
};

export type TeacherLeaveOptions = {
  leave_types: Option[];
  statuses: Option[];
  /** 代课教师下拉：全部在岗教师（**不要求有关联登录账号**） */
  teachers: Option[];
};

/** 代课推荐候选；`reasons` 是可解释理由，直接展示给教务科看 */
export type SubstituteCandidate = {
  teacher_id: string;
  teacher_name: string;
  score: number;
  reasons: string[];
  busy_period_count: number;
  priority_group: number;
  tags: string[];
};

/** 被排除的教师 + 原因（不是错误信息，是给教务科看的解释） */
export type SubstituteExcluded = {
  teacher_id: string;
  teacher_name: string;
  reason: string;
};

export type SubstituteRecommendation = {
  entry_label?: string;
  candidates: SubstituteCandidate[];
  excluded: SubstituteExcluded[];
  has_candidate: boolean;
  suggestion?: string | null;
};

export type TeacherLeaveCreate = {
  leave_type_code: string;
  from_at: string;
  to_at: string;
  reason: string;
};

export type TeacherLeaveItemWrite = {
  schedule_entry_id: string;
  occurrence_date: string;
  arrange_code: LeaveArrangeCode;
  substitute_teacher_id?: string | null;
  is_required?: boolean;
  remark?: string | null;
};

const leaveUrl = "/api/education/teacher-leaves";

export const getTeacherLeaveOptions = () =>
  http.request<ApiResult<TeacherLeaveOptions>>("get", `${leaveUrl}/options`);

export const getTeacherLeaveList = (data: Record<string, any> = {}) =>
  http.request<ApiPage<TeacherLeave>>("post", `${leaveUrl}/list`, { data });

export const getTeacherLeave = (id: string) =>
  http.request<ApiResult<TeacherLeave>>("get", `${leaveUrl}/${id}`);

/** 发起请假；受影响课次由后端按已发布课表自动展开 */
export const createTeacherLeave = (data: TeacherLeaveCreate) =>
  http.request<ApiResult<TeacherLeave>>("post", leaveUrl, { data });

export const resubmitTeacherLeave = (id: string, data: TeacherLeaveCreate) =>
  http.request<ApiResult<TeacherLeave>>("post", `${leaveUrl}/${id}/resubmit`, {
    data,
  });

/** 安排受影响课次：指定代课教师，或改自习 */
export const arrangeTeacherLeaveItems = (
  id: string,
  items: TeacherLeaveItemWrite[],
) =>
  http.request<ApiResult<TeacherLeave>>("post", `${leaveUrl}/${id}/items`, {
    data: { items },
  });

export const withdrawTeacherLeave = (id: string) =>
  http.request<ApiResult<TeacherLeave>>("post", `${leaveUrl}/${id}/withdraw`);

/** 教务科单级审批；通过时后端同事务逐节生成调代课单 */
export const reviewTeacherLeave = (
  id: string,
  payload: { approved: boolean; review_note?: string | null },
) =>
  http.request<ApiResult<TeacherLeave>>("post", `${leaveUrl}/${id}/review`, {
    data: payload,
  });

/** 代课推荐（规则打分，非黑盒）；返回候选 + 可解释理由 + 被排除名单 */
export const recommendSubstitute = (
  leaveId: string,
  params: {
    schedule_entry_id: string;
    occurrence_date: string;
    limit?: number;
  },
) =>
  http.request<ApiResult<SubstituteRecommendation>>(
    "get",
    `${leaveUrl}/${leaveId}/recommend`,
    { params },
  );
