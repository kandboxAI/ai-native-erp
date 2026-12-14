import { http } from "@/utils/http";

/**
 * 教师画像（需求 2 / 批次 P2-2 · Q-2）真实后端接口。
 *
 * - 后端：`backend/app/modules/education/portrait_api.py`（`/api/education/portrait/*`）；
 * - 权限口径：
 *   - 读取画像快照 / 本人画像 → `education:portrait:view`
 *   - 维护画像维度与指标 → `education:portrait:manage`
 *   - 计算画像、补录人工指标、发布与归档 → `education:portrait:aggregate`
 *   - 教务科汇总画像 → `education:portrait:summary`
 *   - 导出 → `education:portrait:export`
 * - **需求 2 的权限隔离**：教师端只用 `getMyPortrait`（`/portrait/me`），
 *   服务层按 `visibility_code` 抹掉考核打分并把 `score_hidden` 置真；
 *   教务端用列表 / 详情 / 汇总，走 `data_scope` 收窄。
 * - 画像合成口径（维度分 / 综合分 / 等级 / 排名 / 优势短板 / 成长任务建议）
 *   **全部由后端计算**（`portrait_service.py`），前端只做展示。
 */

export type PortraitResult<T = any> = {
  success?: boolean;
  code?: number;
  message?: string;
  data: T;
};

/** 实时事实卡片；与画像快照及 AI 输入独立。所有缺失值保留 null。 */
export type PortraitOverview = {
  week_lessons: {
    occurrence_key: string;
    date: string;
    start_time: string | null;
    end_time: string | null;
    course_name: string;
    class_name: string;
    room_name: string;
    occurrence_code: string;
  }[];
  profile: {
    id: string;
    teacher_no: string;
    full_name: string;
    department_name: string | null;
    hire_date: string | null;
    service_years: number | null;
    employment_status_name: string | null;
    is_active: boolean;
    title_name: string | null;
    education_name: string | null;
    teacher_type_name: string | null;
    head_teacher_classes: string[];
    courses: string[];
    mobile_masked: string | null;
    contact_status: "ready" | "missing" | "restricted";
  };
  period: {
    term_name: string;
    academic_year_no: string;
    start_date: string;
    end_date: string;
  } | null;
  week: { start_date: string; end_date: string };
  workload: {
    status: "ready" | "partial" | "unavailable";
    periods: number | null;
    previous_periods: number | null;
    delta: number | null;
    message: string;
  };
  classroom: {
    status: "ready" | "empty" | "hidden" | "no_period";
    average_score: number | null;
    record_count: number | null;
  };
  preparation: {
    status: "ready" | "empty" | "no_period";
    rate: number | null;
    submitted_count: number | null;
    expected_count: number | null;
  };
  monthly_preparation?: PortraitOverview["preparation"];
  training: { status: "not_integrated"; hours: null; annual_target: null };
};

export function getPortraitOverview(teacherId?: string) {
  return http.request<PortraitResult<PortraitOverview>>(
    "get",
    teacherId
      ? `/api/education/portrait/overview/${encodeURIComponent(teacherId)}`
      : "/api/education/portrait/overview/me",
    { timeout: 45000 }
  );
}

export function getPortraitOverviewTeachers() {
  return http.request<
    PortraitResult<{
      items: { id: string; teacher_no: string; full_name: string }[];
    }>
  >("get", "/api/education/portrait/overview/teachers");
}
export type PortraitPage<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type PortraitDictItem = { value: string; label: string };

export type PortraitDimension = {
  id: string;
  org_id: string;
  dimension_key: string;
  dimension_name: string;
  short_name: string;
  dimension_group_code: string;
  description: string | null;
  weight: number;
  color: string | null;
  sort_no: number;
  is_active: boolean;
  visible_to_teacher: boolean;
};

export type PortraitMetric = {
  id: string;
  org_id: string;
  dimension_id: string;
  metric_key: string;
  metric_name: string;
  source_code: string;
  weight: number;
  is_manual: boolean;
  visible_to_teacher: boolean;
  description: string | null;
  sort_no: number;
  is_active: boolean;
};

export type PortraitTeacherRow = {
  id: string;
  teacher_no: string;
  full_name: string;
  org_id: string;
  department_id: string | null;
  department_name: string;
};

export type PortraitOptions = {
  dimensions: PortraitDimension[];
  metrics: PortraitMetric[];
  period_types: PortraitDictItem[];
  dimension_groups: PortraitDictItem[];
  metric_sources: PortraitDictItem[];
  visibilities: PortraitDictItem[];
  statuses: PortraitDictItem[];
  growth_sources: PortraitDictItem[];
  growth_statuses: PortraitDictItem[];
  levels: PortraitDictItem[];
  title_levels: PortraitDictItem[];
  education_levels: PortraitDictItem[];
  departments: Array<{ id: string; department_name: string }>;
  periods: Array<{ period_type_code: string; period_label: string }>;
  watch_score: number;
};

/** 画像快照里的结构信息（职称 / 学历 / 教龄 / 班主任 / 主教学科…）。 */
export type PortraitStructure = {
  title_level_code?: string | null;
  title_level_name?: string | null;
  highest_education_code?: string | null;
  highest_education_name?: string | null;
  teacher_type_code?: string | null;
  department_name?: string | null;
  birth_date?: string | null;
  gender_code?: string | null;
  hire_date?: string | null;
  employment_status_code?: string | null;
  teaching_age?: number | null;
  age?: number | null;
  is_head_teacher?: boolean;
  head_teacher_class_count?: number;
  course_count?: number;
  subject_name?: string | null;
  [key: string]: unknown;
};

export type PortraitRawValue = {
  score: number | null;
  source: string;
  sourceLabel?: string;
  sampleSize?: number;
  summary?: string;
  updatedAt?: string;
  levelCode?: string | null;
  [key: string]: unknown;
};

export type PortraitHighlight = {
  key: string;
  name: string;
  score: number;
};

export type PortraitRisk = {
  key: string;
  name: string;
  score?: number | null;
  reason: string;
};

export type PortraitSnapshot = {
  id: string;
  org_id: string;
  teacher_id: string;
  teacher_no: string;
  teacher_name: string;
  department_id: string | null;
  department_name: string | null;
  subject_name: string | null;
  period_type_code: "semester" | "academic_year" | string;
  period_label: string;
  period_start: string | null;
  period_end: string | null;
  structure: PortraitStructure;
  dimension_scores: Record<string, number | null>;
  metric_scores: Record<string, number | null>;
  source_snapshots: Record<string, PortraitRawValue>;
  total_score: number | null;
  level_code: string | null;
  department_rank: number | null;
  school_rank: number | null;
  highlights: PortraitHighlight[];
  risks: PortraitRisk[];
  suggestions: string[];
  completeness: number;
  visibility_code: string;
  status_code: "draft" | "published" | "archived" | string;
  computed_at: string | null;
  published_at: string | null;
  updated_at: string | null;
  remark: string | null;
  /** 教师端：true 表示考核打分已被抹掉（需求 2）。 */
  score_hidden?: boolean;
};

export type PortraitGrowth = {
  id: string;
  org_id: string;
  snapshot_id: string | null;
  teacher_id: string;
  teacher_name: string | null;
  dimension_key: string | null;
  title: string;
  content: string | null;
  source_code: string;
  due_date: string | null;
  status_code: string;
  progress: number;
  completed_at: string | null;
  remark: string | null;
  updated_at: string | null;
};

export type PortraitMyView = {
  visible: boolean;
  reason: string;
  teacher: { id: string; teacher_no: string | null; full_name: string | null } | null;
  snapshot: PortraitSnapshot | null;
  growths: PortraitGrowth[];
};

export type PortraitSummary = {
  period_type_code: string | null;
  period_label: string | null;
  teacher_count: number;
  snapshot_count: number;
  pending_growth_count: number;
  uncovered_teachers: Array<{ teacher_id: string; teacher_name: string; teacher_no: string }>;
  structure: {
    total: number;
    head_teacher_count: number;
    average_age: number | null;
    average_teaching_age: number | null;
    age_distribution: Array<{ code: string; label: string; value: number }>;
    title_distribution: Array<{ code: string; label: string; value: number }>;
    education_distribution: Array<{ code: string; label: string; value: number }>;
    department_distribution: Array<{ code: string; label: string; value: number }>;
    teacher_type_distribution: Array<{ code: string; label: string; value: number }>;
  };
  dimension_averages: Array<{
    key: string;
    name: string;
    short_name: string;
    weight: number;
    color: string | null;
    average: number | null;
    sample_size: number;
  }>;
  level_distribution: Array<{ code: string; label: string; value: number }>;
  top_teachers: Array<{
    teacher_id: string;
    teacher_no: string;
    teacher_name: string;
    department_name: string | null;
    total_score: number;
    level_code: string | null;
  }>;
  watch_teachers: Array<{
    teacher_id: string;
    teacher_no: string;
    teacher_name: string;
    department_name: string | null;
    total_score: number | null;
    level_code: string | null;
    risks: PortraitRisk[];
  }>;
  teacher_ids_in_scope: string[];
};

export type PortraitAggregateResult = {
  period_type_code: string;
  period_label: string;
  snapshot_count: number;
  items: PortraitSnapshot[];
};

// ───────── 选项与配置 ─────────
export function getPortraitOptions() {
  return http.request<PortraitResult<PortraitOptions>>("get", "/api/education/portrait/options");
}

export function listPortraitDimensions() {
  return http.request<PortraitResult<{ items: PortraitDimension[] }>>("get", "/api/education/portrait/dimensions");
}

export function createPortraitDimension(payload: Partial<PortraitDimension>) {
  return http.request<PortraitResult<PortraitDimension>>("post", "/api/education/portrait/dimensions", { data: payload });
}

export function updatePortraitDimension(dimensionId: string, payload: Partial<PortraitDimension>) {
  return http.request<PortraitResult<PortraitDimension>>("patch", `/api/education/portrait/dimensions/${dimensionId}`, {
    data: payload
  });
}

export function deletePortraitDimension(dimensionId: string) {
  return http.request<PortraitResult<{ id: string; deleted: boolean }>>(
    "delete",
    `/api/education/portrait/dimensions/${dimensionId}`
  );
}

export function createPortraitMetric(payload: Partial<PortraitMetric>) {
  return http.request<PortraitResult<PortraitMetric>>("post", "/api/education/portrait/metrics", { data: payload });
}

export function updatePortraitMetric(metricId: string, payload: Partial<PortraitMetric>) {
  return http.request<PortraitResult<PortraitMetric>>("patch", `/api/education/portrait/metrics/${metricId}`, {
    data: payload
  });
}

export function deletePortraitMetric(metricId: string) {
  return http.request<PortraitResult<{ id: string; deleted: boolean }>>(
    "delete",
    `/api/education/portrait/metrics/${metricId}`
  );
}

// ───────── 教师清单 ─────────
export function listPortraitTeachers(params: { keyword?: string; department_id?: string } = {}) {
  return http.request<PortraitResult<{ items: PortraitTeacherRow[]; total: number }>>(
    "get",
    "/api/education/portrait/teachers",
    { params }
  );
}

// ───────── 画像快照 ─────────
export function listPortraitSnapshots(params: {
  period_type_code?: string;
  period_label?: string;
  department_id?: string;
  level_code?: string;
  status_code?: string;
  visibility_code?: string;
  teacher_id?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) {
  return http.request<PortraitResult<PortraitPage<PortraitSnapshot>>>("get", "/api/education/portrait/snapshots", {
    params
  });
}

export function getPortraitSnapshot(snapshotId: string) {
  return http.request<PortraitResult<PortraitSnapshot>>("get", `/api/education/portrait/snapshots/${snapshotId}`);
}

export function aggregatePortrait(payload: {
  period_type_code?: string;
  period_label?: string;
  period_start?: string;
  period_end?: string;
  department_id?: string;
  teacher_ids?: string[];
  visibility_code?: string;
  remark?: string;
}) {
  return http.request<PortraitResult<PortraitAggregateResult>>("post", "/api/education/portrait/snapshots/aggregate", {
    data: payload
  });
}

export function savePortraitManualScore(payload: {
  teacher_id: string;
  metric_key: string;
  score: number | null;
  period_type_code: string;
  period_label: string;
  remark?: string | null;
}) {
  return http.request<PortraitResult<PortraitSnapshot>>("post", "/api/education/portrait/snapshots/manual", {
    data: payload
  });
}

export function publishPortrait(payload: {
  snapshot_ids?: string[];
  period_type_code?: string;
  period_label?: string;
  visibility_code?: string;
}) {
  return http.request<PortraitResult<{ published: number; snapshot_ids: string[] }>>(
    "post",
    "/api/education/portrait/snapshots/publish",
    { data: payload }
  );
}

export function archivePortrait(payload: {
  snapshot_ids?: string[];
  period_type_code?: string;
  period_label?: string;
}) {
  return http.request<PortraitResult<{ archived: number; snapshot_ids: string[] }>>(
    "post",
    "/api/education/portrait/snapshots/archive",
    { data: payload }
  );
}

// ───────── 教师本人 / 教务科汇总 ─────────
/** 教师本人画像：**不依赖数据范围**，考核打分按 `visibility_code` 隐藏。 */
export function getMyPortrait(params: { period_type_code?: string; period_label?: string } = {}) {
  return http.request<PortraitResult<PortraitMyView>>("get", "/api/education/portrait/me", { params });
}

export function getPortraitSummary(params: { period_type_code?: string; period_label?: string; department_id?: string }) {
  return http.request<PortraitResult<PortraitSummary>>("get", "/api/education/portrait/summary", { params });
}

// ───────── 成长任务 ─────────
export function listPortraitGrowths(params: {
  teacher_id?: string;
  dimension_key?: string;
  status_code?: string;
  source_code?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) {
  return http.request<PortraitResult<PortraitPage<PortraitGrowth>>>("get", "/api/education/portrait/growths", {
    params
  });
}

export function createPortraitGrowth(payload: {
  teacher_id: string;
  dimension_key?: string | null;
  title: string;
  content?: string | null;
  source_code?: string;
  due_date?: string | null;
  remark?: string | null;
}) {
  return http.request<PortraitResult<PortraitGrowth>>("post", "/api/education/portrait/growths", { data: payload });
}

export function updatePortraitGrowth(
  growthId: string,
  payload: {
    title?: string;
    content?: string | null;
    status_code?: string;
    progress?: number;
    due_date?: string | null;
    remark?: string | null;
  }
) {
  return http.request<PortraitResult<PortraitGrowth>>("patch", `/api/education/portrait/growths/${growthId}`, {
    data: payload
  });
}

// ───────── 导出 ─────────
export function downloadPortraitExport(params: {
  period_type_code?: string;
  period_label?: string;
  department_id?: string;
  level_code?: string;
}) {
  return http.request<Blob>("get", "/api/education/portrait/export", { params, responseType: "blob" });
}
