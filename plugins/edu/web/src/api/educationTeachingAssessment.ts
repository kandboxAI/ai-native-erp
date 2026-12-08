import { http } from "@/utils/http";
import type { PortraitResult } from "./educationPortrait";

export type AssessmentScoreKey =
  | "ethics_score" | "moral_education_score" | "attendance_score"
  | "planning_score" | "preparation_score" | "classroom_score"
  | "assignment_score" | "research_score" | "feedback_score";

export type AssessmentEvidence = {
  ethics: { violations: number; unfinished_assignments: number; has_illegal_conduct: boolean } | null;
  moral_education_violations: number | null;
  planning: { late_or_unqualified: number; missing_over_one_week: number } | null;
  preparation: {
    required_count: number | null;
    completed_count: number | null;
    missing_in_class: boolean;
    ghostwritten: boolean;
    poor_quality: boolean;
    progress_violations: number;
    meets_a_requirements: boolean;
  } | null;
  assignment_grade: "A" | "B" | "C" | "D" | null;
  research: {
    sharing_count: number;
    sharing_points: number;
    demonstration_count: number;
    demonstration_points: number;
  } | null;
  feedback_percentage: number | null;
};

export type AssessmentRecommendation = {
  references: {
    lesson_plan_expected: number;
    lesson_plan_submitted: number;
    lesson_plan_due_expected: number;
    lesson_plan_due_submitted: number;
    classroom_evaluation_count: number;
    classroom_evaluation_average: number | null;
  };
  suggestions: Partial<Record<AssessmentScoreKey, { score: number; source: string }>>;
};

type ScoreValue = number | string;
type ResearchEvidence = NonNullable<AssessmentEvidence["research"]>;
type EvidenceSnapshot = Omit<AssessmentEvidence, "research" | "feedback_percentage"> & {
  research: (Omit<ResearchEvidence, "sharing_points" | "demonstration_points"> & {
    sharing_points: ScoreValue;
    demonstration_points: ScoreValue;
  }) | null;
  feedback_percentage: ScoreValue | null;
};

export type AssessmentRecord = {
  evaluation_month: string;
  version_no: number;
  total_score: ScoreValue;
  scores: Record<AssessmentScoreKey, ScoreValue>;
  evidence: EvidenceSnapshot;
  recommendation: AssessmentRecommendation;
  note: string;
  updated_at: string;
};

type AssessmentDetail = {
  record: AssessmentRecord | null;
  history: Pick<AssessmentRecord, "evaluation_month" | "total_score" | "updated_at">[];
  recommendation: AssessmentRecommendation;
};

const path = (id: string) => `/api/education/portrait/teaching-assessments/${id}`;

export type AssessmentListRow = Pick<AssessmentRecord, "evaluation_month" | "total_score" | "scores"> & { teacher_id: string; teacher_name: string };
export function listTeachingAssessments(params: { evaluation_month: string; teacher_id?: string; min_score?: number; max_score?: number; page: number; page_size: number }) {
  return http.request<PortraitResult<{ items: AssessmentListRow[]; total: number }>>("get", "/api/education/portrait/teaching-assessments", { params });
}

export function getTeachingAssessment(id: string, evaluation_month: string) {
  return http.request<PortraitResult<AssessmentDetail>>("get", path(id), { params: { evaluation_month } });
}

export function recommendTeachingAssessment(id: string, evaluation_month: string, evidence: AssessmentEvidence) {
  return http.request<PortraitResult<AssessmentRecommendation>>("post", `${path(id)}/recommend`, {
    data: { evaluation_month, evidence }
  });
}

export function saveTeachingAssessment(id: string, data: {
  evaluation_month: string;
  version_no: number;
  scores: Record<AssessmentScoreKey, number>;
  note: string;
  evidence: AssessmentEvidence;
}) {
  return http.request<PortraitResult<AssessmentRecord>>("put", path(id), { data });
}
