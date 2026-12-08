import { http } from "@/utils/http";

/**
 * 教学质量评估（需求 16 / 批次 P2-1 · Q-1/Q-3）真实后端接口。
 *
 * - 后端：`backend/app/modules/education/quality_api.py`（`/api/education/quality/*`）；
 * - 权限口径：
 *   - 读取（选项 / 指标 / 任务 / 记录 / 看板）→ `education:quality:view`
 *   - 维护任务与指标定义 → `education:quality:manage`
 *   - 聚合、补录人工评分、调整权重 → `education:quality:aggregate`
 *   - 发布与归档 → `education:quality:publish`
 *   - 导出 → `education:quality:export`
 * - 取数（Q-3）：六路数据由后端 `education/metrics.py` 只读聚合，
 *   前端只做展示，不再自行拼装指标分。
 */

export type QualityResult<T = any> = {
  success?: boolean;
  code?: number;
  message?: string;
  data: T;
};

export type QualityPage<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type QualityMetricDef = {
  id: string;
  metric_key: string;
  metric_name: string;
  short_name: string;
  metric_group_code: "quality" | "performance";
  source_code: string;
  is_manual: boolean;
  default_weight: number;
  description: string | null;
  sort_no: number;
  is_active: boolean;
};

export type QualityOptions = {
  organizations: Array<{ value: string; label: string }>;
  teachers: Array<{
    id: string;
    teacher_no: string;
    full_name: string;
    org_id: string;
    department_id: string | null;
    department_name: string;
  }>;
  departments: Array<{ id: string; department_name: string }>;
  metrics: QualityMetricDef[];
  period_types: Array<{ value: string; label: string }>;
  task_statuses: Array<{ value: string; label: string }>;
  metric_groups: Array<{ value: string; label: string }>;
  metric_sources: Array<{ value: string; label: string }>;
  levels: Array<{ value: string; label: string }>;
  quality_metric_keys: string[];
  performance_metric_keys: string[];
  default_quality_weights: Record<string, number>;
  default_performance_weights: Record<string, number>;
};

export type QualityTaskRow = {
  id: string;
  org_id: string;
  org_name: string;
  task_no: string;
  title: string;
  period_type_code: "semester" | "academic_year";
  period_label: string;
  period_start: string | null;
  period_end: string | null;
  department_id: string | null;
  department_name: string | null;
  status_code: "draft" | "aggregating" | "pending" | "published" | "archived";
  quality_weights: Record<string, number | string>;
  performance_weights: Record<string, number | string>;
  teacher_count: number;
  teacher_ids: string[];
  record_count: number;
  incomplete_count: number;
  aggregated_at: string | null;
  published_at: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  remark: string | null;
};

export type QualityRecordRow = {
  id: string;
  task_id: string;
  teacher_id: string;
  teacher_no: string;
  teacher_name: string;
  department_id: string | null;
  department_name: string;
  subject_name: string | null;
  metric_scores: Record<string, number | null>;
  source_snapshots: Record<string, any>;
  collaboration_remark: string | null;
  attendance: Record<string, any>;
  employment: Record<string, any>;
  teaching_quality_score: number | null;
  performance_score: number | null;
  level_code: string | null;
  department_rank: number | null;
  school_rank: number | null;
  completeness: number;
  alerts: string[];
  suggestions: string[];
  computed_at: string | null;
  updated_at: string | null;
};

export type QualityDashboard = {
  task: QualityTaskRow;
  teacher_count: number;
  scored_count: number;
  average_score: number | null;
  average_completeness: number;
  levels: Record<string, number>;
  metric_averages: Record<string, number | null>;
  departments: Array<{
    department_name: string;
    teacher_count: number;
    average_score: number;
  }>;
  top: QualityRecordRow[];
  bottom: QualityRecordRow[];
};

export type QualityTaskForm = {
  org_id: string;
  title: string;
  period_type_code: "semester" | "academic_year";
  period_label: string;
  period_start?: string | null;
  period_end?: string | null;
  department_id?: string | null;
  teacher_ids?: string[];
  quality_weights?: Record<string, number>;
  performance_weights?: Record<string, number>;
  remark?: string | null;
};

/** 选项：教师（含部门）/ 部门 / 指标定义 / 各类字典 / 默认权重。 */
export function getQualityOptions() {
  return http.request<QualityResult<QualityOptions>>(
    "get",
    "/api/education/quality/options"
  );
}

export function getQualityMetrics() {
  return http.request<QualityResult<{ items: QualityMetricDef[] }>>(
    "get",
    "/api/education/quality/metrics"
  );
}

export function saveQualityMetric(
  metricKey: string,
  payload: Partial<
    Pick<
      QualityMetricDef,
      | "metric_name"
      | "short_name"
      | "default_weight"
      | "description"
      | "sort_no"
      | "is_active"
    >
  >
) {
  return http.request<QualityResult<QualityMetricDef>>(
    "patch",
    `/api/education/quality/metrics/${metricKey}`,
    {
      data: payload
    }
  );
}

// ───────── 评估任务 ─────────
export function listQualityTasks(params: {
  page?: number;
  page_size?: number;
  keyword?: string;
  status_code?: string;
  department_id?: string;
  period_type_code?: string;
}) {
  return http.request<QualityResult<QualityPage<QualityTaskRow>>>(
    "get",
    "/api/education/quality/tasks",
    { params }
  );
}

export function getQualityTask(taskId: string) {
  return http.request<QualityResult<QualityTaskRow>>(
    "get",
    `/api/education/quality/tasks/${taskId}`
  );
}

export function createQualityTask(payload: QualityTaskForm) {
  return http.request<QualityResult<QualityTaskRow>>(
    "post",
    "/api/education/quality/tasks",
    { data: payload }
  );
}

export function updateQualityTask(
  taskId: string,
  payload: Partial<QualityTaskForm>
) {
  return http.request<QualityResult<QualityTaskRow>>(
    "patch",
    `/api/education/quality/tasks/${taskId}`,
    { data: payload }
  );
}

export function deleteQualityTask(taskId: string) {
  return http.request<QualityResult<{ id: string; deleted: boolean }>>(
    "delete",
    `/api/education/quality/tasks/${taskId}`
  );
}

export function aggregateQualityTask(
  taskId: string,
  payload: { teacher_ids?: string[]; date_from?: string; date_to?: string } = {}
) {
  return http.request<
    QualityResult<{
      task_id: string;
      teacher_count: number;
      record_count: number;
      period_start: string;
      period_end: string;
      status_code: string;
    }>
  >("post", `/api/education/quality/tasks/${taskId}/aggregate`, {
    data: payload
  });
}

export function saveQualityTaskWeights(
  taskId: string,
  payload: {
    quality_weights: Record<string, number>;
    performance_weights: Record<string, number>;
  }
) {
  return http.request<QualityResult<{ task_id: string; record_count: number }>>(
    "post",
    `/api/education/quality/tasks/${taskId}/weights`,
    { data: payload }
  );
}

export function publishQualityTask(taskId: string) {
  return http.request<QualityResult<{ id: string; status_code: string }>>(
    "post",
    `/api/education/quality/tasks/${taskId}/publish`
  );
}

export function archiveQualityTask(taskId: string) {
  return http.request<QualityResult<{ id: string; status_code: string }>>(
    "post",
    `/api/education/quality/tasks/${taskId}/archive`
  );
}

// ───────── 评估记录 ─────────
export function listQualityRecords(params: {
  task_id?: string;
  department_id?: string;
  level_code?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) {
  return http.request<QualityResult<QualityPage<QualityRecordRow>>>(
    "get",
    "/api/education/quality/records",
    { params }
  );
}

export function getQualityRecord(recordId: string) {
  return http.request<QualityResult<QualityRecordRow>>(
    "get",
    `/api/education/quality/records/${recordId}`
  );
}

export function saveQualityManualScore(payload: {
  record_id: string;
  score: number | null;
  remark?: string | null;
}) {
  return http.request<QualityResult<QualityRecordRow>>(
    "post",
    "/api/education/quality/records/manual",
    {
      data: payload
    }
  );
}

// ───────── 看板与导出 ─────────
export function getQualityDashboard(params: {
  task_id: string;
  mine?: boolean;
}) {
  return http.request<QualityResult<QualityDashboard>>(
    "get",
    "/api/education/quality/dashboard",
    { params }
  );
}

export function downloadQualityExport(params: {
  task_id: string;
  department_id?: string;
  level_code?: string;
}) {
  return http.request<Blob>("get", "/api/education/quality/export", {
    params,
    responseType: "blob"
  });
}
