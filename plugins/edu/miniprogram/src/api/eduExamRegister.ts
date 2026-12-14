import { requestApi } from "@/api/client";
export type Subject = {
  id: string;
  name: string;
  sort_no: number;
  is_active: boolean;
};
export type Exam = {
  id: string;
  term_id: string;
  exam_name: string;
  exam_type_code: string;
  start_date: string;
  end_date: string;
  is_confirmed: boolean;
  status_code: string;
  version_no: number;
  class_count: number;
  submitted_count: number;
};
export type Item = {
  id?: string;
  item_name: string;
  full_score: number;
  weight_ratio: number;
  score_value?: number | null;
};
export type Followup = {
  id: string;
  kind_key: string;
  attempt_date: string;
  score_value: number;
  full_score: number;
  explanation: string;
};
export type Mark = {
  mark_id: string;
  score_value: number | null;
  is_absent: boolean;
  full_score: number;
  level: string | null;
  items: Item[];
  followups: Followup[];
};
export type Row = {
  id: string;
  student_id: string;
  student_no: string;
  student_name: string;
  class_id: string;
  class_name: string;
  scores: Record<string, Mark>;
  total_score: number | null;
};
export type Config = {
  id: string;
  subject_id: string;
  subject_name: string;
  full_score: number;
  items: Item[];
};
export type ClassProgress = {
  id: string;
  sheet_id: string;
  name: string;
  status_code: string;
  version_no: number;
  return_reason: string | null;
};
export type Detail = {
  exam: Pick<
    Exam,
    "id" | "exam_name" | "status_code" | "is_confirmed" | "version_no"
  >;
  classes: ClassProgress[];
  subjects: { id: string; name: string; catalog_subject_id?: string }[];
  configs: Config[];
  class_id: string | null;
  version_no: number | null;
  can_edit: boolean;
  rows: Row[];
  total: number;
  completed_count: number;
  expected_count: number;
};
export type Options = {
  terms: { id: string; name: string; is_current: boolean }[];
  subjects: Subject[];
  exam_types: { value: string; label: string }[];
  can_config: boolean;
  can_review: boolean;
  can_entry: boolean;
};

const base = "/api/education/grades/register";
export type StudentResult = Row & {
  exam_id: string;
  exam_name: string;
  start_date: string;
  published_at: string | null;
  subjects: { id: string; name: string }[];
};
export const publishedExams = () =>
  requestApi<Exam[]>({ path: `${base}/mobile/exams` });
export const classResults = (id: string, data: Record<string, unknown>) =>
  requestApi<Detail>({
    path: `${base}/mobile/exams/${encodeURIComponent(id)}`,
    data,
  });
export const studentResults = (student_id?: string) =>
  requestApi<{
    students: { id: string; name: string; student_no: string }[];
    current_student_id: string | null;
    results: StudentResult[];
  }>({ path: `${base}/mobile`, data: { student_id } });
