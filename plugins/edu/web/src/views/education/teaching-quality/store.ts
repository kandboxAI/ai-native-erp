/**
 * 教学质量评估（需求 16 / P2-1）状态与动作层：全部走真实后端接口。
 *
 * 历史包袱：本文件此前是 localStorage 演示实现；P2-1 起改为
 * 「后端 `/api/education/quality/*` 的视图状态」，导出的名字保持向后兼容，
 * 页面只需把调用点改成 `await` 并在 `onMounted` 里做一次 `hydrateTeachingQuality()`。
 *
 * 关键约定：
 * - **综合分、等级、排名、告警与建议全部由后端计算**（`quality_service.py`），
 *   前端只做展示与表单校验，不再本地重算，避免两套口径。
 * - 记录按任务批量拉取后缓存进 `teachingQualityState.records`，
 *   任务的 `record_count` / `incomplete_count` 直接用服务端返回值。
 */

import { reactive, ref } from "vue";

import {
  aggregateQualityTask,
  archiveQualityTask,
  createQualityTask,
  deleteQualityTask,
  getQualityOptions,
  getQualityTask,
  listQualityRecords,
  listQualityTasks,
  publishQualityTask,
  saveQualityManualScore,
  saveQualityMetric,
  saveQualityTaskWeights,
  updateQualityTask,
  type QualityRecordRow,
  type QualityTaskRow
} from "@plugins/edu/web/src/api/educationQuality";

import {
  applyQualityOptions,
  defaultPerformanceWeights,
  defaultQualityWeights,
  departmentIdOf,
  qualityMetricMeta
} from "./mock";
import {
  performanceMetricKeys,
  qualityMetricKeys,
  type EvaluationLevel,
  type EvaluationRecord,
  type EvaluationTask,
  type PerformanceMetricKey,
  type QualityMetricKey,
  type SourceSnapshot,
  type TaskFormValue,
  type TeachingQualityConfig,
  type TeachingQualityState,
  type WeightMap
} from "./types";

const RECORD_PAGE_SIZE = 100;

function emptyConfig(): TeachingQualityConfig {
  return {
    qualityWeights: { ...defaultQualityWeights },
    performanceWeights: { ...defaultPerformanceWeights },
    updatedAt: ""
  };
}

export const teachingQualityState = reactive<TeachingQualityState>({
  config: emptyConfig(),
  tasks: [],
  records: []
});

/** 首次加载 / 刷新时的骨架屏开关。 */
export const teachingQualityLoading = ref(false);

function nowText(): string {
  const date = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function numberMap(
  source: Record<string, number | string> | null | undefined,
  keys: readonly string[]
): Record<string, number> {
  const result: Record<string, number> = {};
  for (const key of keys) result[key] = Number(source?.[key] ?? 0);
  return result;
}

function toTask(row: QualityTaskRow): EvaluationTask {
  return {
    id: row.id,
    orgId: row.org_id,
    orgName: row.org_name || "机构名称待更新",
    title: row.title,
    // 前端历史枚举是 camelCase（academicYear），后端字典值是 snake_case（academic_year）
    periodType:
      row.period_type_code === "academic_year" ? "academicYear" : "semester",
    periodLabel: row.period_label,
    department: row.department_name || "全校",
    teacherIds: [...(row.teacher_ids ?? [])],
    status: row.status_code,
    qualityWeights: numberMap(
      row.quality_weights,
      qualityMetricKeys
    ) as WeightMap<QualityMetricKey>,
    performanceWeights: numberMap(
      row.performance_weights,
      performanceMetricKeys
    ) as WeightMap<PerformanceMetricKey>,
    createdBy: "",
    createdAt: row.created_at ?? "",
    updatedAt: row.updated_at ?? "",
    publishedAt: row.published_at ?? "",
    archivedAt: row.archived_at ?? "",
    aggregatedAt: row.aggregated_at ?? "",
    remark: row.remark ?? "",
    recordCount: row.record_count ?? 0,
    incompleteCount: row.incomplete_count ?? 0
  };
}

function toRecord(row: QualityRecordRow): EvaluationRecord {
  const metricScores = {} as Record<QualityMetricKey, number | null>;
  const sourceSnapshots = {} as Record<QualityMetricKey, SourceSnapshot>;
  for (const key of qualityMetricKeys) {
    const raw = row.metric_scores?.[key];
    metricScores[key] = raw === null || raw === undefined ? null : Number(raw);
    const snapshot = row.source_snapshots?.[key] ?? {};
    sourceSnapshots[key] = {
      metric: key,
      score: metricScores[key],
      source: snapshot.source ?? "",
      sourceLabel:
        snapshot.sourceLabel ??
        qualityMetricMeta.find(item => item.key === key)?.source ??
        "",
      sampleSize: Number(snapshot.sampleSize ?? 0),
      updatedAt: snapshot.updatedAt ?? "",
      summary: snapshot.summary ?? ""
    };
  }
  const attendance = row.attendance ?? {};
  const employment = row.employment ?? {};
  const nullable = (value: unknown): number | null =>
    value === null || value === undefined ? null : Number(value);
  return {
    id: row.id,
    taskId: row.task_id,
    teacherId: row.teacher_id,
    teacherName: row.teacher_name,
    employeeNo: row.teacher_no,
    department: row.department_name || "未分部门",
    subject: row.subject_name ?? "",
    metricScores,
    sourceSnapshots,
    collaborationRemark: row.collaboration_remark ?? "",
    attendance: {
      score: Number(attendance.score ?? 0),
      attendanceRate: Number(attendance.attendanceRate ?? 0),
      lateCount: Number(attendance.lateCount ?? 0),
      earlyLeaveCount: Number(attendance.earlyLeaveCount ?? 0),
      leaveDays: Number(attendance.leaveDays ?? 0),
      absentCount: Number(attendance.absentCount ?? 0),
      summary: attendance.summary ?? ""
    },
    employment: {
      applicable: Boolean(employment.applicable),
      score: nullable(employment.score),
      role: employment.role ?? "",
      graduateCount: Number(employment.graduateCount ?? 0),
      employedCount: Number(employment.employedCount ?? 0),
      employmentRate: nullable(employment.employmentRate),
      summary: employment.summary ?? ""
    },
    teachingQualityScore: nullable(row.teaching_quality_score),
    performanceScore: nullable(row.performance_score),
    level: (row.level_code as EvaluationLevel | null) ?? "-",
    departmentRank: row.department_rank,
    schoolRank: row.school_rank,
    completeness: row.completeness,
    alerts: [...(row.alerts ?? [])],
    suggestions: [...(row.suggestions ?? [])],
    updatedAt: row.updated_at ?? ""
  };
}

async function fetchTaskRecords(taskId: string): Promise<EvaluationRecord[]> {
  const rows: QualityRecordRow[] = [];
  let total = 0;
  for (let page = 1; ; page += 1) {
    const response = await listQualityRecords({
      task_id: taskId,
      page,
      page_size: RECORD_PAGE_SIZE
    });
    const items = response.data?.items ?? [];
    total = response.data?.total ?? items.length;
    rows.push(...items);
    if (rows.length >= total) break;
    if (!items.length) throw new Error("评估记录未完整加载，请刷新重试");
  }
  return rows.map(toRecord);
}

function upsertTask(task: EvaluationTask): void {
  const index = teachingQualityState.tasks.findIndex(
    item => item.id === task.id
  );
  if (index >= 0) teachingQualityState.tasks[index] = task;
  else teachingQualityState.tasks.unshift(task);
}

function replaceTaskRecords(taskId: string, records: EvaluationRecord[]): void {
  for (
    let index = teachingQualityState.records.length - 1;
    index >= 0;
    index -= 1
  ) {
    if (teachingQualityState.records[index].taskId === taskId)
      teachingQualityState.records.splice(index, 1);
  }
  teachingQualityState.records.push(...records);
}

export async function refreshTask(taskId: string): Promise<void> {
  const [taskResponse, records] = await Promise.all([
    getQualityTask(taskId),
    fetchTaskRecords(taskId)
  ]);
  if (taskResponse.data.id !== taskId)
    throw new Error("评估任务不匹配，请返回任务管理重新打开");
  upsertTask(toTask(taskResponse.data));
  replaceTaskRecords(taskId, records);
}

/** 列表只加载选项和任务；详情按显式任务 ID 加载，保留其他已打开任务的记录。 */
export async function hydrateTeachingQuality(taskId?: string): Promise<void> {
  teachingQualityLoading.value = true;
  try {
    const optionsResponse = await getQualityOptions();
    if (optionsResponse.data) applyQualityOptions(optionsResponse.data);
    teachingQualityState.config = {
      qualityWeights: { ...defaultQualityWeights },
      performanceWeights: { ...defaultPerformanceWeights },
      updatedAt: nowText()
    };
    if (taskId) {
      await refreshTask(taskId);
      return;
    }
    const tasksResponse = await listQualityTasks({ page: 1, page_size: 100 });
    const tasks = (tasksResponse.data?.items ?? []).map(toTask);
    teachingQualityState.tasks.splice(
      0,
      teachingQualityState.tasks.length,
      ...tasks
    );
    // 任务列表使用服务端汇总计数；打开详情时才读取该任务的教师评估记录。
  } finally {
    teachingQualityLoading.value = false;
  }
}

/** 「恢复演示数据」按钮 → 重新拉服务端数据（不再有本地演示态）。 */
export async function resetTeachingQualityState(): Promise<void> {
  await hydrateTeachingQuality();
}

function toTaskPayload(form: TaskFormValue) {
  return {
    org_id: form.orgId,
    title: form.title,
    period_type_code: (form.periodType === "academicYear"
      ? "academic_year"
      : "semester") as "semester" | "academic_year",
    period_label: form.periodLabel,
    department_id: departmentIdOf(form.department),
    teacher_ids: [...form.teacherIds],
    remark: form.remark
  };
}

export async function createTask(
  form: TaskFormValue,
  _createdBy: string
): Promise<EvaluationTask> {
  const response = await createQualityTask(toTaskPayload(form));
  const task = toTask(response.data);
  upsertTask(task);
  replaceTaskRecords(task.id, []);
  return task;
}

export async function updateTask(
  taskId: string,
  form: TaskFormValue
): Promise<boolean> {
  const response = await updateQualityTask(taskId, toTaskPayload(form));
  upsertTask(toTask(response.data));
  return true;
}

export async function deleteTask(taskId: string): Promise<boolean> {
  await deleteQualityTask(taskId);
  const index = teachingQualityState.tasks.findIndex(
    item => item.id === taskId
  );
  if (index >= 0) teachingQualityState.tasks.splice(index, 1);
  for (
    let cursor = teachingQualityState.records.length - 1;
    cursor >= 0;
    cursor -= 1
  ) {
    if (teachingQualityState.records[cursor].taskId === taskId)
      teachingQualityState.records.splice(cursor, 1);
  }
  return true;
}

/** 聚合六路数据（听评课 / 满意度 / 教案 / 成绩 / 作业 / 坐班），生成评估记录。 */
export async function aggregateTask(taskId: string): Promise<boolean> {
  await aggregateQualityTask(taskId, {});
  await refreshTask(taskId);
  return true;
}

export async function saveCollaborationScore(
  recordId: string,
  score: number,
  remark: string
): Promise<boolean> {
  const response = await saveQualityManualScore({
    record_id: recordId,
    score,
    remark
  });
  const record = toRecord(response.data);
  const index = teachingQualityState.records.findIndex(
    item => item.id === recordId
  );
  if (index >= 0) teachingQualityState.records[index] = record;
  // 同步任务缺项计数，补录完成后才能按最新状态发布。
  if (record.taskId) await refreshTask(record.taskId);
  return true;
}

export async function updateTaskWeights(
  taskId: string,
  config: Pick<TeachingQualityConfig, "qualityWeights" | "performanceWeights">
): Promise<boolean> {
  await saveQualityTaskWeights(taskId, {
    quality_weights: { ...config.qualityWeights },
    performance_weights: { ...config.performanceWeights }
  });
  await refreshTask(taskId);
  return true;
}

export async function publishTask(taskId: string): Promise<boolean> {
  await publishQualityTask(taskId);
  await refreshTask(taskId);
  return true;
}

export async function archiveTask(taskId: string): Promise<boolean> {
  await archiveQualityTask(taskId);
  await refreshTask(taskId);
  return true;
}

/**
 * 保存默认指标权重：写回服务端的指标定义（`edu_eval_quality_metric.default_weight`），
 * 只影响后续新建任务的初始权重，不改动已有任务快照。
 */
export async function saveGlobalConfig(
  config: TeachingQualityConfig
): Promise<void> {
  const entries: Array<[string, number]> = [
    ...qualityMetricKeys.map(
      key => [key, Number(config.qualityWeights[key] ?? 0)] as [string, number]
    ),
    ...performanceMetricKeys.map(
      key =>
        [key, Number(config.performanceWeights[key] ?? 0)] as [string, number]
    )
  ];
  for (const [metricKey, weight] of entries) {
    await saveQualityMetric(metricKey, { default_weight: weight });
  }
  const optionsResponse = await getQualityOptions();
  if (optionsResponse.data) applyQualityOptions(optionsResponse.data);
  teachingQualityState.config = {
    qualityWeights: { ...defaultQualityWeights },
    performanceWeights: { ...defaultPerformanceWeights },
    updatedAt: nowText()
  };
}

// ───────── 纯展示辅助（无状态，保持原签名） ─────────
export function sumWeights(weights: Record<string, number>) {
  return Object.values(weights).reduce(
    (sum, value) => sum + Number(value || 0),
    0
  );
}

export function weightsAreValid(weights: Record<string, number>) {
  return (
    sumWeights(weights) === 100 &&
    Object.values(weights).every(
      value => Number(value) >= 0 && Number(value) <= 100
    )
  );
}

export function taskIsComplete(taskId: string) {
  const task = teachingQualityState.tasks.find(item => item.id === taskId);
  if (task) return task.recordCount > 0 && task.incompleteCount === 0;
  const records = teachingQualityState.records.filter(
    record => record.taskId === taskId
  );
  return (
    Boolean(records.length) &&
    records.every(record => record.completeness === 100)
  );
}

export function metricContribution(
  record: EvaluationRecord,
  task: EvaluationTask,
  key: QualityMetricKey
) {
  const score = record.metricScores[key];
  if (score === null) return null;
  return Number(
    ((score * Number(task.qualityWeights[key] ?? 0)) / 100).toFixed(1)
  );
}
