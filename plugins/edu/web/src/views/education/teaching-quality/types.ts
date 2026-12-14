export const qualityMetricKeys = [
  "classroom",
  "collaboration",
  "homework",
  "exam",
  "lessonPlan",
  "satisfaction"
] as const;

export const performanceMetricKeys = [
  "teachingQuality",
  "attendance",
  "employment"
] as const;

export type QualityMetricKey = (typeof qualityMetricKeys)[number];
export type PerformanceMetricKey = (typeof performanceMetricKeys)[number];
export type EvaluationLevel = "A" | "B" | "C" | "D" | "E";
export type TaskStatus =
  "draft" | "aggregating" | "pending" | "published" | "archived";
export type PeriodType = "semester" | "academicYear";

export type WeightMap<T extends string> = Record<T, number>;

export interface TeachingQualityConfig {
  qualityWeights: WeightMap<QualityMetricKey>;
  performanceWeights: WeightMap<PerformanceMetricKey>;
  updatedAt: string;
}

export interface QualityMetricMeta {
  key: QualityMetricKey;
  label: string;
  shortLabel: string;
  source: string;
  description: string;
  manual?: boolean;
}

export interface PerformanceMetricMeta {
  key: PerformanceMetricKey;
  label: string;
  description: string;
}

export interface TeacherProfile {
  id: string;
  orgId: string;
  employeeNo: string;
  name: string;
  department: string;
  subject: string;
  employmentRole: string;
  employmentApplicable: boolean;
}

export interface SourceSnapshot {
  metric: QualityMetricKey;
  score: number | null;
  source: string;
  sourceLabel: string;
  sampleSize: number;
  updatedAt: string;
  summary: string;
}

export interface AttendanceSnapshot {
  score: number;
  attendanceRate: number;
  lateCount: number;
  earlyLeaveCount: number;
  leaveDays: number;
  absentCount: number;
  summary: string;
}

export interface EmploymentSnapshot {
  applicable: boolean;
  score: number | null;
  role: string;
  graduateCount: number;
  employedCount: number;
  employmentRate: number | null;
  summary: string;
}

export interface EvaluationRecord {
  id: string;
  taskId: string;
  teacherId: string;
  teacherName: string;
  employeeNo: string;
  department: string;
  subject: string;
  metricScores: Record<QualityMetricKey, number | null>;
  sourceSnapshots: Record<QualityMetricKey, SourceSnapshot>;
  collaborationRemark: string;
  attendance: AttendanceSnapshot;
  employment: EmploymentSnapshot;
  teachingQualityScore: number | null;
  performanceScore: number | null;
  level: EvaluationLevel | "-";
  departmentRank: number | null;
  schoolRank: number | null;
  completeness: number;
  alerts: string[];
  suggestions: string[];
  updatedAt: string;
}

export interface EvaluationTask {
  id: string;
  orgId: string;
  orgName: string;
  title: string;
  periodType: PeriodType;
  periodLabel: string;
  department: string;
  teacherIds: string[];
  status: TaskStatus;
  qualityWeights: WeightMap<QualityMetricKey>;
  performanceWeights: WeightMap<PerformanceMetricKey>;
  createdBy: string;
  createdAt: string;
  updatedAt: string;
  publishedAt: string;
  archivedAt: string;
  aggregatedAt: string;
  remark: string;
  /** 服务端统计：该任务已生成的评估记录数（P2-1 起由后端返回）。 */
  recordCount: number;
  /** 服务端统计：指标不完整的记录数，用于「能否发布」的提示与按钮禁用。 */
  incompleteCount: number;
}

export interface TeachingQualityState {
  config: TeachingQualityConfig;
  tasks: EvaluationTask[];
  records: EvaluationRecord[];
}

export interface TaskFormValue {
  orgId: string;
  title: string;
  periodType: PeriodType;
  periodLabel: string;
  department: string;
  teacherIds: string[];
  remark: string;
}
