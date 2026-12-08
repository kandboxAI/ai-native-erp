/* ───────── 自动排课求解、排考与教师个人课表（需求 3 / B-3） ───────── */

import { http } from "@/utils/http";

type ApiResult<T = any> = { code?: number; message?: string; data: T };
type Option = { value: string; label: string };

/** 未排上的原因码（后端 `scheduling_solver.REASON_*`，是给教务科看的解释而非错误） */
export type SolveReasonCode =
  | "没有满足硬约束的时段"
  | "没有满足条件的场地（类型或容量）"
  | "尚未指定主讲教师"
  | "未填写周课时"
  | "开课计划未确认";

/** 硬约束拦截码（后端 `scheduling_solver.BLOCK_*`） */
export type BlockReasonCode =
  | "班级时间冲突"
  | "教师时间冲突"
  | "场地时间冲突"
  | "教师该时段不可排课"
  | "场地类型不匹配"
  | "场地容量不足";

/** 试算出的一个排课块；联班组一块里含多个 offering_ids，rooms 与之按序对应 */
export type SolveBlock = {
  offering_ids: string[];
  weekday: number;
  start_slot_id: string;
  consecutive_periods: number;
  rooms: string[];
  score: number;
  reasons: BlockReasonCode[];
};

/** 没排上的开课计划与原因 */
export type UnplacedOffering = {
  offering_id: string;
  offering_no: string;
  class_name: string;
  course_name: string;
  planned_periods: number;
  scheduled_periods: number;
  remaining_periods: number;
  reason: SolveReasonCode | string;
  detail: string;
};

/** 逐天节次占用率（需求「一周满排 38 节」的直观核对） */
export type Occupancy = {
  /** 每天可排节次总数 */
  slots_per_day: number;
  /** key 为 weekday（1~5） */
  by_weekday: Record<string, { used: number; total: number; rate: number }>;
};

export type SolveStats = {
  engine?: string;
  solution_status?: "FEASIBLE" | "OPTIMAL" | "INFEASIBLE" | "UNKNOWN" | "INVALID";
  complete?: boolean;
  wall_time_seconds?: number;
  feasible_seconds?: number;
  selected_classes?: number;
  selected_offerings?: number;
  remaining_periods?: number;
  attempts?: number;
  repair_moves?: number;
  /** 求解单元数（联班组算 1 个） */
  units: number;
  blocks: number;
  /** 已排节次总数 */
  scheduled_periods: number;
  unplaced: number;
  /** 跳过的开课计划数（未确认 / 无课时 / 无教师） */
  skipped: number;
  /** 硬约束拦截计数：原因码 → 次数 */
  blocked_reasons: Record<string, number>;
  /** 求解前已有（手工）条目数，它们已作为占用参与冲突计算 */
  locked_entries: number;
  occupancy: Occupancy;
};

export type SolveResult = {
  self_study?: { arranged_periods: number; issues: Array<{ code: string; message: string }> };
  diagnostics?: Array<{
    code: string;
    message: string;
    offering_nos: string[];
  }>;
  term_id: string;
  term_name: string;
  plan_id: string | null;
  plan_name: string | null;
  blocks: SolveBlock[];
  unplaced: UnplacedOffering[];
  skipped: Array<{
    offering_id: string;
    offering_no: string;
    class_name: string;
    course_name: string;
    reason: string;
  }>;
  stats: SolveStats;
};

export type SolveValidation = {
  /** 无 hard 级问题才算通过（soft 仅提示） */
  valid: boolean;
  summary: { offerings: number; entries: number; hard: number; soft: number };
  issues: Array<{ level: string; message: string } & Record<string, any>>;
};

export type SolveApplyResult = Omit<SolveResult, "plan_id" | "plan_name"> & {
  plan_id: string;
  /** 本次落库的条目数 */
  applied: number;
  /** 落库后的真实校验结果（来自 ``timetable_service.validate_plan``） */
  validation: SolveValidation;
};

/** 容量核对结果（需求「全校 30 多个班级一周满排 38 节」） */
export type CapacityReport = {
  selected_offerings: number;
  scheduled_periods: number;
  remaining_periods: number;
  skipped: Array<{ offering_no: string; reason: string }>;
  classes: Array<{
    class_id: string;
    class_name: string;
    offering_count: number;
    required_periods: number;
    scheduled_periods: number;
    remaining_periods: number;
    normal_required_periods: number;
    normal_capacity: number;
  }>;
  diagnostics?: Array<{
    code: string;
    message: string;
    offering_nos: string[];
  }>;
  term_id: string;
  term_name: string;
  /** 在读班级数 */
  class_count: number;
  /** 每天可排节次数 */
  slots_per_day: number;
  /** 需要排的节次总数（各开课计划周课时之和） */
  required_periods: number;
  /** 一周总容量（``slots_per_day × 5``） */
  weekly_capacity: number;
  occupancy: Occupancy;
  /** 硬约束拦截统计 */
  blocked_reasons: Record<string, number>;
  /** 排不下的开课计划与原因 */
  unplaced: UnplacedOffering[];
};

export type SolvePayload = {
  org_id?: string;
  term_id?: string;
  plan_id?: string;
  /** 只排这些班级；不传＝全校（主任务书 B-P1 口径为单年级试点） */
  class_ids?: string[];
  /** 只排这些开课计划 */
  offering_ids?: string[];
  /** 单周课时上限 */
  max_periods_per_offering?: number;
  /** 应用时先清掉方案里旧的自动条目 */
  replace?: boolean;
};

/* ───────── 排考 ───────── */

/** 状态；字典 `edu_exam_session_status` */
export type ExamSessionStatus =
  "draft" | "scheduled" | "in_progress" | "closed" | "cancelled";

export type ExamSession = {
  id: string;
  exam_id: string;
  offering_id: string;
  offering_no: string;
  class_id: string | null;
  class_name: string;
  course_name: string;
  lead_teacher_id: string | null;
  lead_teacher_name: string;
  session_date: string;
  weekday: number;
  start_slot_id: string;
  start_slot_name: string;
  consecutive_periods: number;
  room_id: string | null;
  room_name: string;
  invigilator_teacher_id: string | null;
  invigilator_teacher_name: string;
  full_score: string | number;
  score_sheet_id: string | null;
  status_code: ExamSessionStatus;
  status_label: string;
  remark?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
};

export type ExamSessionOption = Option & {
  /** exams：所属学期与起止日期 */
  term_id?: string;
  start_date?: string | null;
  end_date?: string | null;
  /** time_slots：开始时间与是否教学节 */
  start_time?: string;
  is_teaching?: boolean;
  /** rooms：场地类型 */
  room_type_code?: string;
};

export type ExamSessionOptions = {
  offerings: ExamSessionOption[];
  exams: ExamSessionOption[];
  time_slots: ExamSessionOption[];
  rooms: ExamSessionOption[];
  teachers: ExamSessionOption[];
  statuses: Option[];
};

export type ExamSessionAutoPlan = {
  org_id?: string;
  exam_id: string;
  schedule_source_key?: "formal_calendar" | "legacy_weekly" | "approved_actual";
  school_timezone?: string;
  /** 不传取考试的起止日期 */
  start_date?: string;
  end_date?: string;
  /** 可用的开始节次；不传＝全部可排节次 */
  slot_ids?: string[];
  /** 可用考场；不传＝按班级固定教室 */
  room_ids?: string[];
  /** 顺带生成成绩单；默认 true（需求要求「自动生成成绩单」） */
  generate_sheets?: boolean;
  /** 已排定的场次是否覆盖重排 */
  overwrite?: boolean;
  full_score?: number;
  invigilator_teacher_id?: string;
  /** 限定排考的开课计划；不传＝考试范围内全部 */
  offering_ids?: string[];
};

export type ExamSessionAutoPlanResult = {
  planned: number;
  /** 没排上的开课计划与原因 */
  failed: Array<{
    offering_id: string;
    offering_no: string;
    session_date: string;
    reason: string;
  }>;
  summary: {
    exam_id: string;
    window: { start: string; end: string };
    offerings: number;
    created: number;
    unplanned: number;
    generated_sheets: boolean;
  };
  sessions: Array<{
    id: string;
    offering_id: string;
    offering_no: string;
    session_date: string;
    start_slot_id: string;
  }>;
};

/* ───────── 教师个人课表 ───────── */

/** 一节课；`role_code` 为 lead/assistant/substitute，`is_changed` 表示该课次来自调代课 */
export type MyLesson = {
  occurrence_key?: string;
  joint_group_no?: string;
  accounting?: { base: number; added: number; reduced: number; actual: number; reason: string };
  schedule_entry_id: string;
  offering_id: string | null;
  is_fixed_duty?: boolean;
  offering_no: string;
  class_id: string;
  class_name: string;
  course_name: string;
  lead_teacher_name: string;
  room_id: string | null;
  room_name: string;
  weekday: number;
  start_slot_id: string;
  start_slot_name: string;
  start_time: string;
  end_time: string;
  periods: number;
  week_pattern_code?: string | null;
  role_code: "lead" | "assistant" | "substitute" | "homeroom";
  role_label: string;
  weekday_label: string;
  is_changed: boolean;
  /** false 表示仅保留原安排供核对，本人无需授课，不计入授课课时。 */
  is_teaching?: boolean;
  change_type_code?: string | null;
  change_label?: string | null;
  remark?: string | null;
};

export type MyScheduleResult = {
  leaves?: { leave_type: string; from_at: string; to_at: string }[];
  error?: string;
  calendar_note?: string | null;
  changed_periods?: number;
  changes?: {
    entry_id: string;
    change_type_code: string;
    label: string;
    course_name: string;
    periods: number;
    reason?: string;
  }[];
  teacher?: {
    teacher_id: string;
    teacher_no: string;
  } | null;
  term_id?: string;
  term_name?: string;
  /** 日期 YYYY-MM-DD */
  date: string;
  /** 1=周一 … 5=周五 */
  weekday: number;
  weekday_label: string;
  /** 当天节次总数 */
  period_count?: number;
  /** 当天的课，按开始节次升序 */
  list: MyLesson[];
  /** 下一节课（提醒 worker 用的同一份数据） */
  upcoming?: MyLesson | null;
};

const scheduleUrl = "/api/education/schedule";
const examSessionUrl = "/api/education/exam-sessions";

/* ───────── 自动排课 ───────── */

export const previewScheduleSolve = (data: SolvePayload = {}) =>
  http.request<ApiResult<SolveResult>>("post", `${scheduleUrl}/solve/preview`, {
    data,
    timeout: 120000,
  });

export const applyScheduleSolve = (data: SolvePayload = {}) =>
  http.request<ApiResult<SolveApplyResult>>(
    "post",
    `${scheduleUrl}/solve/apply`,
    {
      data,
      timeout: 120000,
    },
  );

export const getScheduleCapacity = (data: Record<string, any> = {}) =>
  http.request<ApiResult<CapacityReport>>(
    "post",
    `${scheduleUrl}/solve/capacity`,
    {
      data,
      timeout: 120000,
    },
  );

/* ───────── 排考 ───────── */

export const getExamSessionOptions = (exam_id?: string) =>
  http.request<ApiResult<ExamSessionOptions>>(
    "get",
    `${examSessionUrl}/options`,
    { params: { exam_id } },
  );

export type ExamSessionList = {
  list: ExamSession[];
  total: number;
  page: number;
  page_size: number;
};

export const getExamSessionList = (data: Record<string, any> = {}) =>
  http.request<ApiResult<ExamSessionList>>("post", `${examSessionUrl}/list`, {
    data,
  });

export const getExamSession = (id: string) =>
  http.request<ApiResult<ExamSession>>("get", `${examSessionUrl}/${id}`);

export type ExamSessionScheduleSource = {
  schedule_source_key?: "formal_calendar" | "legacy_weekly" | "approved_actual";
  school_timezone?: string;
};

export const saveExamSession = (
  data: Record<string, any> & ExamSessionScheduleSource,
) =>
  http.request<ApiResult<ExamSession>>("post", examSessionUrl, {
    data,
    timeout: 120000,
  });

export const autoPlanExamSessions = (data: ExamSessionAutoPlan) =>
  http.request<ApiResult<ExamSessionAutoPlanResult>>(
    "post",
    `${examSessionUrl}/auto-plan`,
    { data, timeout: 120000 },
  );

export const changeExamSessionStatus = (
  id: string,
  data: { status_code: ExamSessionStatus },
) =>
  http.request<ApiResult<ExamSession>>(
    "post",
    `${examSessionUrl}/${id}/status`,
    {
      data,
    },
  );

export const deleteExamSession = (id: string) =>
  http.request<ApiResult<null>>("delete", `${examSessionUrl}/${id}`);

/* ───────── 教师个人课表与提醒 ───────── */

export const getMySchedule = (day?: string) =>
  http.request<ApiResult<MyScheduleResult>>(
    "get",
    `${scheduleUrl}/my-schedule`,
    {
      params: day ? { day } : {},
    },
  );

export const getMyCalendar = (date_from: string, date_to: string) =>
  http.request<ApiResult<{ has_teacher: boolean; days: MyScheduleResult[] }>>(
    "get",
    `${scheduleUrl}/my-calendar`,
    { params: { date_from, date_to } },
  );

export const dispatchClassReminders = () =>
  http.request<ApiResult<{ daily: number; upcoming: number }>>(
    "post",
    `${scheduleUrl}/reminders/dispatch`,
  );


export const exportInspectionRegister = (data: {
  grade_levels: number[];
  date_from: string;
  date_to: string;
}) => http.request<Blob>("post", "/api/education/timetable/inspection-register/export", {
  data, responseType: "blob", timeout: 120000,
});
