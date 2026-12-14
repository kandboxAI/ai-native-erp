import { http } from "@/utils/http";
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
  cancellation_reason?: string | null;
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
  can_use_in_portrait?: boolean;
  level_label?: string;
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
  level_rules: ExamLevelRule[];
  has_scores: boolean;
};
export type ClassProgress = {
  id: string;
  sheet_id: string;
  name: string;
  grade_level?: number;
  status_code: string;
  version_no: number;
  return_reason: string | null;
};
export type Detail = {
  can_set_portrait?: boolean;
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
  can_submit?: boolean;
  can_configure?: boolean;
  rows: Row[];
  total: number;
  completed_count: number;
  expected_count: number;
  student_count: number;
  absent_count: number;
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
export const examOptions = () =>
  http.request<{ data: Options }>("get", `${base}/options`);
export const exams = (term_id?: string) =>
  http.request<{ data: Exam[] }>("get", `${base}/exams`, {
    params: { term_id },
  });
export const saveSubject = (data: Record<string, unknown>, id?: string) =>
  http.request(id ? "put" : "post", `${base}/subjects${id ? `/${id}` : ""}`, {
    data,
  });
export const saveExam = (data: Record<string, unknown>, id?: string) =>
  http.request(id ? "put" : "post", `${base}/exams${id ? `/${id}` : ""}`, {
    data,
  });
export const deleteExam = (id: string) =>
  http.request("delete", `${base}/exams/${id}`);
export const confirmExam = (id: string) =>
  http.request("post", `${base}/exams/${id}/confirm`);
export const examDetail = (id: string, params: Record<string, unknown>) =>
  http.request<{ data: Detail }>("get", `${base}/exams/${id}`, { params });
export const entryExams = (term_id?: string) =>
  http.request<{ data: Exam[] }>("get", `${base}/entry/exams`, {
    params: { term_id },
  });
export const reviewExport = (id: string) =>
  http.request<Blob>("get", `${base}/review/exams/${id}/export`, {
    responseType: "blob",
  });
export const entryDetail = (id: string, params: Record<string, unknown>) =>
  http.request<{ data: Detail }>("get", `${base}/entry/exams/${id}`, {
    params,
  });
export type ClassReview = {
  id: string;
  sheet_id: string;
  class_name: string;
  grade_level: number;
  head_teacher: string;
  student_count: number;
  subject_count: number;
  expected_count: number;
  completed_count: number;
  absent_count: number;
  status_code: string;
  version_no: number;
  submitted_at: string | null;
  return_reason: string | null;
};
export type ReviewProgress = {
  exam: Detail["exam"] & { cancellation_reason?: string | null };
  summary: {
    class_count: number;
    submitted_count: number;
    pending_count: number;
    student_count: number;
    expected_count: number;
    completed_count: number;
  };
  grade_levels: number[];
  can_publish: boolean;
  rows: ClassReview[];
  total: number;
};
export const reviewProgress = (id: string, params: Record<string, unknown>) =>
  http.request<{ data: ReviewProgress }>("get", `${base}/review/exams/${id}`, {
    params,
  });
export const reviewClass = (
  id: string,
  class_id: string,
  params: Record<string, unknown>,
) =>
  http.request<{ data: Detail }>(
    "get",
    `${base}/review/exams/${id}/classes/${class_id}`,
    { params },
  );
export const reviewHistory = (
  id: string,
  class_id: string,
  mark_id: string,
  page: number,
) =>
  http.request<{ data: { items: MarkHistory[]; total: number } }>(
    "get",
    `${base}/review/exams/${id}/classes/${class_id}/marks/${mark_id}/history`,
    { params: { page, page_size: 20 } },
  );
export const configSave = (
  id: string,
  classId: string,
  subjectId: string,
  data: Record<string, unknown>,
) =>
  http.request(
    "put",
    `${base}/exams/${id}/classes/${classId}/subjects/${subjectId}`,
    { data },
  );
export const marksSave = (
  id: string,
  classId: string,
  data: Record<string, unknown>,
) =>
  http.request("put", `${base}/exams/${id}/classes/${classId}/marks`, { data });
export const classAction = (
  id: string,
  classId: string,
  action: "submit" | "return",
  data: Record<string, unknown>,
) =>
  http.request("post", `${base}/exams/${id}/classes/${classId}/${action}`, {
    data,
  });
export const examAction = (
  id: string,
  action: "publish" | "withdraw",
  data: Record<string, unknown>,
) => http.request("post", `${base}/exams/${id}/${action}`, { data });
export const template = (id: string, classId: string) =>
  http.request<Blob>("get", `${base}/exams/${id}/classes/${classId}/template`, {
    responseType: "blob",
  });
export const exportResults = (
  id: string,
  class_id?: string,
  grade_level?: number,
) =>
  http.request<Blob>("get", `${base}/exams/${id}/export`, {
    params: { class_id, grade_level },
    responseType: "blob",
  });
export const importMarks = (id: string, classId: string, file: File) => {
  const data = new FormData();
  data.append("file", file);
  return http.request<{
    data: {
      valid: boolean;
      errors: { row: number; message: string }[];
      student_count: number;
    };
  }>("post", `${base}/exams/${id}/classes/${classId}/import`, {
    data,
    headers: { "Content-Type": "multipart/form-data" },
  });
};
export const followupSave = (
  id: string,
  classId: string,
  markId: string,
  data: Record<string, unknown>,
) =>
  http.request(
    "post",
    `${base}/exams/${id}/classes/${classId}/marks/${markId}/followups`,
    { data },
  );

export type MarkHistory = {
  id: string;
  created_at: string;
  reason: string;
  before: {
    score_value: number | null;
    is_absent: boolean;
    items: { name: string; value: number | null }[];
  };
  after: {
    score_value: number | null;
    is_absent: boolean;
    items: { name: string; value: number | null }[];
  };
};
export const markHistory = (
  examId: string,
  classId: string,
  markId: string,
  page: number,
) =>
  http.request<{ data: { items: MarkHistory[]; total: number } }>(
    "get",
    `${base}/exams/${examId}/classes/${classId}/marks/${markId}/history`,
    { params: { page, page_size: 20 } },
  );

export const cancelArrangement = (id: string, data: Record<string, unknown>) =>
  http.request("post", `${base}/exams/${id}/cancel`, { data });

export type GradeSubjects = { grade_level: number; subject_ids: string[] };
export type GradeSummary = {
  grade_level: number;
  class_count: number;
  student_count: number;
};
export type SubjectArrangement = {
  version_no: number;
  is_readonly: boolean;
  grades: GradeSummary[];
  grade_subjects: GradeSubjects[];
};
export const examGradeOptions = (term_id: string, on_date: string) =>
  http.request<{ data: GradeSummary[] }>("get", `${base}/grade-options`, {
    params: { term_id, on_date },
  });
export const examSubjects = (id: string) =>
  http.request<{ data: SubjectArrangement }>(
    "get",
    `${base}/exams/${id}/subjects`,
  );
export const saveExamSubjects = (
  id: string,
  data: {
    version_no: number;
    grade_subjects: GradeSubjects[];
    confirm_removal?: boolean;
  },
) =>
  http.request<{ data: { requires_confirmation: boolean; message?: string } }>(
    "put",
    `${base}/exams/${id}/subjects`,
    { data },
  );

export type ExamLevelRule = {
  level_code: string;
  level_label: string;
  min_score: number;
  max_score: number;
};
export type ExamLevelRules = {
  version_no: number;
  can_edit: boolean;
  can_submit?: boolean;
  can_configure?: boolean;
  rules: ExamLevelRule[];
};
export const examLevelRules = (id: string) =>
  http.request<{ data: ExamLevelRules }>(
    "get",
    `${base}/exams/${id}/level-rules`,
  );
export const saveExamLevelRules = (
  id: string,
  data: { version_no: number; rules: ExamLevelRule[] },
) =>
  http.request<{ data: ExamLevelRules }>(
    "put",
    `${base}/exams/${id}/level-rules`,
    { data },
  );

export const setPortraitScope = (
  exam: string,
  klass: string,
  mark: string,
  data: { version_no: number; can_use_in_portrait: boolean },
) =>
  http.request<{ data: { version_no: number; can_use_in_portrait: boolean } }>(
    "patch",
    `${base}/exams/${exam}/classes/${klass}/marks/${mark}/portrait-scope`,
    { data },
  );
