/**
 * 考试成绩、听评课、满意度调查接口（字段名与数据库一致，snake_case）。
 */
import { http } from "@/utils/http/index";

export type ApiResult<T = any> = {
  code?: number;
  message?: string;
  data: T;
};

export type ApiPage<T = any> = ApiResult<{
  list: T[];
  total: number;
  page: number;
  page_size: number;
}>;

export type Option = { value: string; label: string };

export type AuditLog = {
  id: string;
  target_id?: string | null;
  action_code: string;
  content?: string | null;
  actor_user_id?: string | null;
  actor_name?: string | null;
  created_at?: string | null;
};

/* ───────── 考试与成绩 ───────── */

export type ScoreSheetStatus =
  "draft" | "pending_review" | "published" | "returned" | "withdrawn";

export type ScoreRow = {
  can_use_in_portrait?: boolean;
  id: string;
  student_id: string;
  student_no?: string | null;
  student_name?: string | null;
  score_value?: number | null;
  score_level_code?: string | null;
  score_level_label?: string | null;
  is_absent: boolean;
  is_makeup: boolean;
  remark?: string | null;
  rank?: number | null;
  /** 需求 6：分项得分，key = 分项配置 id */
  item_values?: Record<string, number | null>;
  item_remarks?: Record<string, string>;
};

export type ScoreHistory = {
  id: string;
  score_id: string;
  student_name?: string | null;
  old_score_value?: number | null;
  new_score_value?: number | null;
  reason: string;
  actor_name?: string | null;
  created_at?: string | null;
};

export type ScoreSheet = {
  can_edit?: boolean;
  id: string;
  sheet_no: string;
  exam_id: string;
  exam_name?: string | null;
  exam_type_code?: string | null;
  exam_type_label?: string | null;
  offering_id: string;
  term_id?: string | null;
  term_name?: string | null;
  class_id?: string | null;
  class_no?: string | null;
  class_name?: string | null;
  course_id?: string | null;
  course_no?: string | null;
  course_name?: string | null;
  teacher_id?: string | null;
  teacher_name?: string | null;
  /** 需求 6：该开课计划已配置的分项个数；列表页据此显示「N 个分项」入口 */
  item_count?: number;
  full_score: number;
  source_code: "manual" | "import";
  status_code: ScoreSheetStatus;
  status_label: string;
  student_count: number;
  entered_count: number;
  submitted_at?: string | null;
  published_at?: string | null;
  updated_at?: string | null;
  scores?: ScoreRow[];
  /** 需求 6：该开课计划的分项配置（为空表示直接录总成绩） */
  score_items?: (ScoreItemConfig & { id: string })[];
  has_items?: boolean;
  audits?: AuditLog[];
  histories?: ScoreHistory[];
  histories_total?: number;
  last_reason?: string | null;
};

export type Exam = {
  id: string;
  term_id: string;
  exam_type_code: string;
  exam_type_label: string;
  exam_name: string;
  start_date?: string | null;
  end_date?: string | null;
  scope_code: string;
};

export type ScoreOptions = {
  terms: (Option & {
    academic_year_no?: string | null;
    term_name: string;
    is_current: boolean;
  })[];
  exams: (Option & {
    term_id: string;
    exam_type_code: string;
    exam_type_label: string;
  })[];
  exam_types: Option[];
  exam_scopes: Option[];
  score_levels: Option[];
  offerings: (Option & {
    term_id: string;
    class_id: string;
    class_name: string;
    course_id: string;
    course_name: string;
  })[];
  can_enter: boolean;
  can_review: boolean;
  can_config: boolean;
  can_export?: boolean;
};

export type ScoreLevelRule = {
  id?: string;
  level_code: string;
  level_label?: string | null;
  min_score: number;
  max_score: number;
  valid_from?: string;
  valid_to?: string | null;
};

export type ScoreWrite = {
  can_use_in_portrait?: boolean;
  student_id: string;
  score_value?: number | null;
  /** 需求 6：分项得分；有分项配置时总成绩由后端按占比合成 */
  items?: {
    item_config_id: string;
    item_value?: number | null;
    remark?: string | null;
  }[];
  is_absent?: boolean;
  is_makeup?: boolean;
  remark?: string | null;
};

/** 需求 6：成绩分项配置（卷面 / 课堂表现等构成类型与占比） */
export type ScoreItemConfig = {
  id?: string;
  item_code: string;
  item_name: string;
  weight_ratio: number;
  full_score: number;
  sort_no?: number;
  is_required?: boolean;
  remark?: string | null;
};

export type ScoreItemConfigResult = {
  sheet_id: string;
  exam_name: string | null;
  has_items: boolean;
  items: ScoreItemConfig[];
};

const gradeUrl = "/api/education/grades";

export const getScoreOptions = () =>
  http.request<ApiResult<ScoreOptions>>("get", `${gradeUrl}/options`);
export const getExams = (data: Record<string, any> = {}) =>
  http.request<ApiResult<Exam[]>>("post", `${gradeUrl}/exams/list`, { data });
export const saveExam = (data: Record<string, any>, id?: string) =>
  http.request<ApiResult<Exam>>(
    id ? "put" : "post",
    `${gradeUrl}/exams${id ? `/${id}` : ""}`,
    { data },
  );
export const deleteExam = (id: string) =>
  http.request<ApiResult>("delete", `${gradeUrl}/exams/${id}`);
export const getScoreSheets = (data: Record<string, any>) =>
  http.request<ApiPage<ScoreSheet>>("post", `${gradeUrl}/sheets/list`, {
    data,
  });
export const getScoreSheet = (id: string) =>
  http.request<ApiResult<ScoreSheet>>("get", `${gradeUrl}/sheets/${id}`);
export const getScoreHistory = (sheetId: string, page: number, pageSize: number) =>
  http.request<ApiResult<{ items: ScoreHistory[]; total: number }>>(
    "get", `${gradeUrl}/sheets/${sheetId}/history`,
    { params: { page, page_size: pageSize } },
  );
export const createScoreSheet = (data: {
  exam_id: string;
  offering_id: string;
  full_score?: number;
}) =>
  http.request<ApiResult<ScoreSheet>>("post", `${gradeUrl}/sheets`, { data });

export const getScoreItemConfigs = (sheetId: string) =>
  http.request<ApiResult<ScoreItemConfigResult>>(
    "get",
    `${gradeUrl}/sheets/${sheetId}/score-items`,
  );

export const saveScoreItemConfigs = (
  sheetId: string,
  items: ScoreItemConfig[],
) =>
  http.request<ApiResult<ScoreItemConfigResult>>(
    "put",
    `${gradeUrl}/sheets/${sheetId}/score-items`,
    { data: { items } },
  );

/** 需求 6 给出的专业课默认口径：卷面 60% + 课堂表现 40%（后端 `DEFAULT_SCORE_ITEMS` 同源） */
export const DEFAULT_SCORE_ITEMS: ScoreItemConfig[] = [
  {
    item_code: "paper",
    item_name: "卷面",
    weight_ratio: 60,
    full_score: 100,
    sort_no: 1,
    is_required: true,
  },
  {
    item_code: "class_performance",
    item_name: "课堂表现",
    weight_ratio: 40,
    full_score: 100,
    sort_no: 2,
    is_required: true,
  },
];

/** 分项类型字典 `edu_score_item_type` 的预设项，供配置弹窗下拉 */
export const SCORE_ITEM_TYPES: Option[] = [
  { label: "卷面", value: "paper" },
  { label: "理论", value: "theory" },
  { label: "实操", value: "practical" },
  { label: "课堂表现", value: "class_performance" },
  { label: "平时作业", value: "homework" },
  { label: "技能考核", value: "skill" },
  { label: "作品评分", value: "work" },
  { label: "其他", value: "other" },
];
export const saveScores = (
  id: string,
  scores: ScoreWrite[],
  submit = false,
  reason?: string,
) =>
  http.request<ApiResult<ScoreSheet>>(
    "post",
    `${gradeUrl}/sheets/${id}/${submit ? "submit" : "save"}`,
    { data: { scores, reason } },
  );
export const reviewScoreSheet = (id: string, reason?: string) =>
  http.request<ApiResult<ScoreSheet>>(
    "post",
    `${gradeUrl}/sheets/${id}/review`,
    { data: { reason } },
  );
export const returnScoreSheet = (id: string, reason: string) =>
  http.request<ApiResult<ScoreSheet>>(
    "post",
    `${gradeUrl}/sheets/${id}/return`,
    { data: { reason } },
  );
export const withdrawScoreSheet = (id: string, reason: string) =>
  http.request<ApiResult<ScoreSheet>>(
    "post",
    `${gradeUrl}/sheets/${id}/withdraw`,
    { data: { reason } },
  );
export const correctScore = (
  id: string,
  data: {
    score_id: string;
    can_use_in_portrait?: boolean;
    score_value?: number | null;
    is_absent?: boolean;
    reason: string;
  },
) =>
  http.request<ApiResult<ScoreSheet>>(
    "post",
    `${gradeUrl}/sheets/${id}/correct`,
    { data },
  );
export const downloadScoreTemplate = () =>
  http.request<Blob>("get", `${gradeUrl}/import/template`, {
    responseType: "blob",
  });
/**
 * Excel 导入成绩。
 *
 * `overwrite` 决定未出现在 Excel 里的学生怎么处理：
 * - `false`（默认）增量导入：只写 Excel 里的学生，其他学生已有成绩**原样保留**（分批录入用）；
 * - `true` 全表覆盖：以本次 Excel 为准，清空未出现的学生（教师重新导出完整名单后使用）。
 */
export const importScoreWorkbook = (
  examId: string,
  file: File,
  overwrite = false,
) => {
  const data = new FormData();
  data.append("exam_id", examId);
  data.append("file", file);
  data.append("overwrite", overwrite ? "true" : "false");
  return http.request<ApiResult<Record<string, any>>>(
    "post",
    `${gradeUrl}/import`,
    { data },
    { headers: { "Content-Type": "multipart/form-data" } },
  );
};
export const getScoreLevelRules = () =>
  http.request<ApiResult<ScoreLevelRule[]>>("get", `${gradeUrl}/rules`);
export const saveScoreLevelRules = (
  rules: ScoreLevelRule[],
  valid_from?: string,
) =>
  http.request<ApiResult<ScoreLevelRule[]>>("put", `${gradeUrl}/rules`, {
    data: { rules, valid_from },
  });

export const exportScoreSheet = (sheetId: string) =>
  http.request<Blob>("get", `${gradeUrl}/sheets/${sheetId}/export`, {
    responseType: "blob",
  });

/* ───────── 听评课 ───────── */

export type LessonEvaluationStatus =
  | "draft"
  | "pending_evaluation"
  | "evaluating"
  | "pending_review"
  | "approved"
  | "returned"
  | "voided";

export type LessonEvaluationScoreItem = {
  key: string;
  label: string;
  max_score: number;
  description?: string | null;
};

export type LessonEvaluationDimension = {
  key: string;
  label: string;
  weight: number;
  items: LessonEvaluationScoreItem[];
};

export type LessonEvaluationTemplate = {
  id: string;
  template_name: string;
  description?: string | null;
  dimension_config: LessonEvaluationDimension[];
  is_active: boolean;
  created_at?: string;
  updated_at?: string;
};

export type LessonEvaluationAssignment = {
  id: string;
  evaluator_user_id: string;
  evaluator_name: string;
  status_code: Exclude<LessonEvaluationStatus, "draft">;
  status_label: string;
  is_overdue: boolean;
  can_score: boolean;
  scores: Record<string, number>;
  dimension_scores: {
    key: string;
    label: string;
    score: number;
    max_score: number;
  }[];
  total_score?: number | null;
  score_level_code?: string | null;
  score_level_label?: string | null;
  highlights?: string | null;
  issues?: string | null;
  suggestions?: string | null;
  submitted_at?: string | null;
  reviewed_by?: string | null;
  reviewer_name?: string | null;
  review_note?: string | null;
};

export type LessonEvaluationTask = {
  id: string;
  task_no: string;
  evaluation_type_code: string;
  evaluation_type_label: string;
  schedule_entry_id: string;
  status_code: LessonEvaluationStatus;
  status_label: string;
  scheduled_date: string;
  deadline_at?: string | null;
  deadline_at_value?: string | null;
  is_overdue: boolean;
  remark?: string | null;
  template_id: string;
  template_name?: string | null;
  published_at?: string | null;
  void_reason?: string | null;
  term_name?: string | null;
  plan_name?: string | null;
  class_id?: string | null;
  class_name: string;
  course_id?: string | null;
  course_name: string;
  room_name?: string | null;
  slot_name: string;
  start_time?: string | null;
  weekday?: number | null;
  teacher_id: string;
  teacher_name: string;
  teacher_no?: string | null;
  assignments: LessonEvaluationAssignment[];
  evaluator_user_ids: string[];
  assignment_count: number;
  approved_count: number;
  template_snapshot?: LessonEvaluationDimension[];
  audits?: AuditLog[];
};

export type LessonEvaluationEntry = {
  id: string;
  weekday: number;
  slot_id: string;
  slot_name: string;
  start_time?: string | null;
  consecutive_periods: number;
  class_id: string;
  class_name: string;
  course_id: string;
  course_name: string;
  room_name?: string | null;
  teachers: {
    teacher_id: string;
    teacher_name?: string | null;
    teacher_role_code: string;
  }[];
};

export type LessonEvaluationOptions = {
  on_date?: string;
  calendar_note?: string | null;
  term: { id: string; term_name: string; start_date: string; end_date: string };
  plan: { id: string; plan_name: string };
  entries: LessonEvaluationEntry[];
  templates: LessonEvaluationTemplate[];
  evaluation_types: Option[];
  evaluators: {
    user_id: string;
    name: string;
    teacher_id?: string | null;
    teacher_no?: string | null;
    is_teacher: boolean;
  }[];
};

const lessonEvaluationUrl = "/api/education/lesson-evaluations";

export const getLessonEvaluationOptions = (on_date?: string) =>
  http.request<ApiResult<LessonEvaluationOptions>>(
    "get",
    `${lessonEvaluationUrl}/options`,
    { params: { on_date } },
  );
export const getLessonEvaluationTemplates = (params?: Record<string, any>) =>
  http.request<ApiResult<LessonEvaluationTemplate[]>>(
    "get",
    `${lessonEvaluationUrl}/templates`,
    { params },
  );
export const createLessonEvaluationTemplate = (data: Record<string, any>) =>
  http.request<ApiResult<LessonEvaluationTemplate>>(
    "post",
    `${lessonEvaluationUrl}/templates`,
    { data },
  );
export const updateLessonEvaluationTemplate = (
  id: string,
  data: Record<string, any>,
) =>
  http.request<ApiResult<LessonEvaluationTemplate>>(
    "put",
    `${lessonEvaluationUrl}/templates/${id}`,
    { data },
  );
export const copyLessonEvaluationTemplate = (id: string) =>
  http.request<ApiResult<LessonEvaluationTemplate>>(
    "post",
    `${lessonEvaluationUrl}/templates/${id}/copy`,
  );
export const deleteLessonEvaluationTemplate = (id: string) =>
  http.request<ApiResult>("delete", `${lessonEvaluationUrl}/templates/${id}`);
export const getLessonEvaluationTasks = (data: Record<string, any>) =>
  http.request<ApiPage<LessonEvaluationTask>>(
    "post",
    `${lessonEvaluationUrl}/tasks/list`,
    { data },
  );
export const getLessonEvaluationTask = (id: string) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "get",
    `${lessonEvaluationUrl}/tasks/${id}`,
  );
export const createLessonEvaluationTask = (data: Record<string, any>) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "post",
    `${lessonEvaluationUrl}/tasks`,
    { data },
  );
export const updateLessonEvaluationTask = (
  id: string,
  data: Record<string, any>,
) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "put",
    `${lessonEvaluationUrl}/tasks/${id}`,
    { data },
  );
export const publishLessonEvaluationTask = (id: string) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "post",
    `${lessonEvaluationUrl}/tasks/${id}/publish`,
  );
export const voidLessonEvaluationTask = (id: string, reason: string) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "post",
    `${lessonEvaluationUrl}/tasks/${id}/void`,
    { data: { reason } },
  );
export const deleteLessonEvaluationTask = (id: string) =>
  http.request<ApiResult>("delete", `${lessonEvaluationUrl}/tasks/${id}`);
export const saveLessonEvaluationScore = (
  id: string,
  data: {
    scores: Record<string, number>;
    highlights?: string;
    issues?: string;
    suggestions?: string;
  },
  submit = false,
) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "post",
    `${lessonEvaluationUrl}/assignments/${id}/${submit ? "submit" : "save"}`,
    { data },
  );
export const reviewLessonEvaluationScore = (
  id: string,
  approved: boolean,
  note?: string,
) =>
  http.request<ApiResult<LessonEvaluationTask>>(
    "post",
    `${lessonEvaluationUrl}/assignments/${id}/review`,
    { data: { approved, note } },
  );

/* ───────── 满意度调查 ───────── */

export type SatisfactionRating =
  "very_satisfied" | "satisfied" | "dissatisfied" | "very_dissatisfied";

export type SurveyStatus = "draft" | "published" | "closed" | "cancelled";

export type SurveyItemStatistics = {
  item_id: string;
  course_id: string;
  course_name?: string | null;
  teacher_id: string;
  teacher_name?: string | null;
  sort_no?: number | null;
  counts: Record<SatisfactionRating, number>;
  total: number;
  satisfaction_rate: number;
  explanations?: string[];
};

export type SurveySummary = {
  id: string;
  title: string;
  month_start_date: string;
  month: string;
  class_id: string;
  class_no?: string | null;
  class_name?: string | null;
  deadline_at?: string | null;
  deadline_at_value?: string | null;
  status_code: SurveyStatus;
  status_label: string;
  published_at?: string | null;
  closed_at?: string | null;
  submitted_count: number;
  student_count: number;
  completion_rate: number;
  reminder_count: number;
  last_reminded_at?: string | null;
};

export type SurveyDetail = SurveySummary & {
  items: SurveyItemStatistics[];
  responses: {
    id: string;
    student_no?: string | null;
    student_name?: string | null;
    identity_mode_code: "real_name" | "anonymous";
    identity_mode_label: string;
    submitted_at?: string | null;
    answers: {
      item_id: string;
      course_name?: string | null;
      teacher_name?: string | null;
      rating_code: SatisfactionRating;
      rating_label: string;
      explanation?: string | null;
    }[];
  }[];
};

export type SurveyOptions = {
  classes: (Option & { class_no: string; student_count: number })[];
  teachers: (Option & { teacher_no: string })[];
  courses: (Option & { course_no: string })[];
  majors: (Option & { major_no: string })[];
};

export type SurveyOfferingItem = {
  course_id: string;
  course_name: string;
  teacher_id: string;
  teacher_name?: string | null;
  sort_no: number;
};

const satisfactionUrl = "/api/education/satisfaction";

export const getSurveyOptions = () =>
  http.request<ApiResult<SurveyOptions>>("get", `${satisfactionUrl}/options`);
export const getSurveyOfferingItems = (classId: string) =>
  http.request<ApiResult<SurveyOfferingItem[]>>(
    "get",
    `${satisfactionUrl}/offering-items`,
    { params: { class_id: classId } },
  );
export const getSurveys = (data: Record<string, any>) =>
  http.request<ApiPage<SurveySummary>>("post", `${satisfactionUrl}/list`, {
    data,
  });
export const createSurvey = (data: Record<string, any>) =>
  http.request<ApiResult<SurveyDetail>>("post", satisfactionUrl, { data });
export const updateSurvey = (id: string, data: Record<string, any>) =>
  http.request<ApiResult<SurveyDetail>>("put", `${satisfactionUrl}/${id}`, {
    data,
  });
export const deleteSurvey = (id: string, force = false) =>
  http.request<ApiResult<{ deleted: boolean }>>(
    "delete",
    `${satisfactionUrl}/${id}`,
    { params: { force } },
  );
export const getSurveyDetail = (id: string) =>
  http.request<ApiResult<SurveyDetail>>("get", `${satisfactionUrl}/${id}`);
export const publishSurvey = (id: string) =>
  http.request<ApiResult<SurveyDetail>>(
    "post",
    `${satisfactionUrl}/${id}/publish`,
  );
export const closeSurvey = (id: string) =>
  http.request<ApiResult<SurveyDetail>>(
    "post",
    `${satisfactionUrl}/${id}/close`,
  );
export const remindSurvey = (id: string) =>
  http.request<ApiResult<{ recipient_count: number; pending_count: number }>>(
    "post",
    `${satisfactionUrl}/${id}/remind`,
  );
export const exportSurvey = (id: string) =>
  http.request<Blob>("get", `${satisfactionUrl}/${id}/export`, {
    responseType: "blob",
  });
export const getMySurveySummary = () =>
  http.request<
    ApiResult<{
      teacher: { id: string; name?: string | null; teacher_no: string };
      list: {
        survey_id: string;
        title: string;
        month: string;
        class_name?: string | null;
        closed_at?: string | null;
        items: SurveyItemStatistics[];
      }[];
    }>
  >("get", `${satisfactionUrl}/teacher/mine`);
