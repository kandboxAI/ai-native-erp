import { http } from "@/utils/http";
import type { Config, Item } from "./educationExamRegister";
const base = "/api/education/grades/register/statistics/exams";
export type Exam = {
  id: string;
  exam_name: string;
  status_code: string;
  start_date: string;
};
export type Kind =
  | "all"
  | "excellent"
  | "good"
  | "pass"
  | "fail"
  | "absent"
  | "missing"
  | "unclassified";
export type Filter = {
  grade_level?: number;
  class_id?: string;
  subject_id?: string;
  full_score?: number;
};
export type Metrics = {
  expected_count: number;
  completed_count: number;
  actual_count: number;
  student_count: number;
  failed_students: number;
  absent_students: number;
  missing_students: number;
  average: number | null;
  highest: number | null;
  lowest: number | null;
  average_rate: number | null;
  pass_rate: number | null;
  excellent_rate: number | null;
  distribution: Record<Exclude<Kind, "all">, number>;
};
export type SubjectRow = Metrics & {
  key: string;
  grade_level: number;
  subject_id: string;
  subject_name: string;
  full_score: number;
  class_count: number;
};
export type ClassRow = Metrics & {
  class_id: string;
  class_name: string;
  grade_level: number;
  status_code: string;
};
export type Configuration = Config & {
  class_id: string;
  class_name: string;
  grade_level: number;
};
export type Summary = {
  exam: Exam;
  summary: Metrics & { class_count: number; submitted_count: number };
  grade_levels: number[];
  classes: { id: string; name: string; grade_level: number }[];
  subjects: { id: string; name: string }[];
  subject_rows: SubjectRow[];
  class_rows: ClassRow[];
  configurations: Configuration[];
};
export type Student = {
  mark_id: string;
  student_name: string;
  student_no: string;
  class_name: string;
  grade_level: number;
  subject_name: string;
  full_score: number;
  score_value: number | null;
  status: Kind;
  level_label: string | null;
  items: Item[];
  followups: {
    kind_key: string;
    attempt_date: string;
    score_value: number;
    full_score: number;
    explanation: string;
  }[];
};
export const exams = (term_id?: string) =>
  http.request<{ data: Exam[] }>("get", base, { params: { term_id } });
export const summary = (exam: string, params: Filter) =>
  http.request<{ data: Summary }>("get", `${base}/${exam}`, { params });
export const students = (
  exam: string,
  params: Filter & {
    kind: Kind;
    keyword: string;
    page: number;
    page_size: number;
  },
) =>
  http.request<{ data: { rows: Student[]; total: number } }>(
    "get",
    `${base}/${exam}/students`,
    { params },
  );
