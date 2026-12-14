import type { MobileGradeResults } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";
import { requestApi } from "@/api/client";

type RawMobileGrades = {
  students: {
    id: string;
    student_no: string;
    name: string;
    class_name: string;
  }[];
  current_student_id: string | null;
  results: {
    id: string;
    sheet_id: string;
    term_name: string;
    exam_type_label: string;
    class_name: string;
    course_no: string;
    course_name: string;
    score_value: number | null;
    score_level_label: string | null;
    is_absent: boolean;
    published_at: string;
  }[];
};
export async function getMobileGradeResults(
  studentId?: string,
): Promise<MobileGradeResults> {
  const data = await requestApi<RawMobileGrades>({
    method: "GET",
    path: "/api/education/grades/mobile",
    data: studentId ? { student_id: studentId } : {},
  });
  return {
    students: data.students.map((row) => ({
      id: row.id,
      studentNo: row.student_no,
      name: row.name,
      className: row.class_name || "",
    })),
    currentStudentId: data.current_student_id || undefined,
    results: data.results.map((row) => ({
      id: row.id,
      sheetId: row.sheet_id,
      schoolYear: "",
      termName: row.term_name,
      examType: row.exam_type_label,
      className: row.class_name,
      courseCode: row.course_no,
      courseName: row.course_name,
      score: row.score_value,
      grade: row.is_absent ? "缺考" : row.score_level_label || "未评定",
      publishedAt: row.published_at,
    })),
  };
}
export type TeacherGradeSheet = {
  id: string;
  exam_name: string;
  class_name: string;
  course_name: string;
  teacher_name: string;
  status_label: string;
  student_count: number;
  entered_count: number;
  published_at?: string;
  term_name?: string;
};
export type TeacherGradeDetail = TeacherGradeSheet & {
  scores: {
    id: string;
    student_no: string;
    student_name: string;
    score_value: number | null;
    score_level_label: string | null;
    is_absent: boolean;
  }[];
};
export const listTeacherGradeSheets = (page: number, classId: string, courseId: string) =>
  requestApi<{ list: TeacherGradeSheet[]; total: number }>({
    path: "/api/education/grades/mobile/sheets/list",
    method: "POST",
    data: { page, page_size: 20, class_id: classId || undefined, course_id: courseId || undefined },
  });
export type TeacherGradeFilter = { class_id: string; class_name: string; course_id: string; course_name: string };
export const teacherGradeFilters = () => requestApi<TeacherGradeFilter[]>({
  path: "/api/education/grades/mobile/sheets/options",
});
export const teacherGradeDetail = (id: string) =>
  requestApi<TeacherGradeDetail>({
    path: `/api/education/grades/mobile/sheets/${encodeURIComponent(id)}`,
  });
