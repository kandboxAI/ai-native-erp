/**
 * 教学质量评估（需求 16 / P2-1）的**真实数据源适配层**。
 *
 * 历史包袱：本文件原名 `mock.ts`，此前承载 localStorage 演示数据。P2-1 接入后端后
 * 改为「指标定义 / 教师名单 / 默认权重」的服务端投影——文件名保留是为了不动页面里
 * 已有的 `from "./mock"` 导入。
 *
 * 约定：
 * - 三个导出数组（`qualityMetricMeta` / `performanceMetricMeta` / `teacherProfiles`）是
 *   **reactive 空壳**，由 `applyQualityOptions()` 就地从 `/api/education/quality/options` 灌入。
 *   必须保持「同一引用、原地 splice」，否则页面的 computed 不会重新求值（P1-3 踩过同类坑）。
 * - 这里不做任何计算：指标得分一律由后端 `education/metrics.py` 只读聚合。
 */

import { reactive } from "vue";

import type {
  QualityMetricDef,
  QualityOptions
} from "@plugins/edu/web/src/api/educationQuality";

import {
  performanceMetricKeys,
  qualityMetricKeys,
  type PerformanceMetricKey,
  type PerformanceMetricMeta,
  type QualityMetricKey,
  type QualityMetricMeta,
  type TeacherProfile,
  type WeightMap
} from "./types";

/** 后端 seed 的默认权重（`quality_service.DEFAULT_METRICS`），拉取失败时兜底展示。 */
export const defaultQualityWeights = reactive<WeightMap<QualityMetricKey>>({
  classroom: 25,
  collaboration: 15,
  homework: 15,
  exam: 20,
  lessonPlan: 15,
  satisfaction: 10
});

export const defaultPerformanceWeights = reactive<
  WeightMap<PerformanceMetricKey>
>({
  teachingQuality: 70,
  attendance: 20,
  employment: 10
});

export const qualityMetricMeta = reactive<QualityMetricMeta[]>([]);
export const performanceMetricMeta = reactive<PerformanceMetricMeta[]>([]);
export const teacherProfiles = reactive<TeacherProfile[]>([]);
export const organizationOptions = reactive<
  Array<{ value: string; label: string }>
>([]);

/** 最近一次 `/options` 结果（部门字典与教师部门映射供任务表单使用）。 */
let latestOptions: QualityOptions | null = null;

export function qualityOptions(): QualityOptions | null {
  return latestOptions;
}

/** 部门名称 → 部门 id；「全校」或未命中返回 null（后端 `department_id = null` 即全校）。 */
export function departmentIdOf(name: string | null | undefined): string | null {
  if (!name || name === "全校") return null;
  return (
    latestOptions?.departments.find(item => item.department_name === name)
      ?.id ?? null
  );
}

/** 部门 id → 部门名称。 */
export function departmentNameOf(id: string | null | undefined): string {
  if (!id) return "全校";
  return (
    latestOptions?.departments.find(item => item.id === id)?.department_name ??
    "全校"
  );
}

function metricSourceLabel(
  options: QualityOptions,
  sourceCode: string
): string {
  return (
    options.metric_sources.find(item => item.value === sourceCode)?.label ??
    sourceCode
  );
}

/** 把服务端选项投影到本模块的三个 reactive 数组与默认权重。 */
export function applyQualityOptions(options: QualityOptions): void {
  latestOptions = options;
  organizationOptions.splice(
    0,
    organizationOptions.length,
    ...(options.organizations ?? [])
  );

  const qualityDefs = options.metrics.filter(
    item => item.metric_group_code === "quality"
  );
  const performanceDefs = options.metrics.filter(
    item => item.metric_group_code === "performance"
  );

  qualityMetricMeta.splice(
    0,
    qualityMetricMeta.length,
    ...qualityDefs
      .filter(
        (item): item is QualityMetricDef & { metric_key: QualityMetricKey } =>
          (qualityMetricKeys as readonly string[]).includes(item.metric_key)
      )
      .map(item => ({
        key: item.metric_key,
        label: item.metric_name,
        shortLabel: item.short_name,
        source: metricSourceLabel(options, item.source_code),
        description: item.description ?? "",
        manual: item.is_manual
      }))
  );

  performanceMetricMeta.splice(
    0,
    performanceMetricMeta.length,
    ...performanceDefs
      .filter(
        (
          item
        ): item is QualityMetricDef & { metric_key: PerformanceMetricKey } =>
          (performanceMetricKeys as readonly string[]).includes(item.metric_key)
      )
      .map(item => ({
        key: item.metric_key,
        label: item.metric_name,
        description: item.description ?? ""
      }))
  );

  teacherProfiles.splice(
    0,
    teacherProfiles.length,
    ...options.teachers.map(item => ({
      id: item.id,
      orgId: item.org_id,
      employeeNo: item.teacher_no,
      name: item.full_name,
      department: item.department_name || "未分部门",
      subject: "",
      employmentRole: "",
      employmentApplicable: false
    }))
  );

  for (const key of qualityMetricKeys) {
    const value = options.default_quality_weights[key];
    if (typeof value === "number") defaultQualityWeights[key] = value;
  }
  for (const key of performanceMetricKeys) {
    const value = options.default_performance_weights[key];
    if (typeof value === "number") defaultPerformanceWeights[key] = value;
  }
}

/** 部门下拉选项（「全校」恒在首位）。 */
export function departmentOptions(): string[] {
  const names = new Set<string>();
  for (const item of latestOptions?.departments ?? [])
    names.add(item.department_name);
  for (const teacher of teacherProfiles) {
    if (teacher.department && teacher.department !== "未分部门")
      names.add(teacher.department);
  }
  return ["全校", ...Array.from(names)];
}
