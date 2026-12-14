/** 招生信息（对齐 PC studentApplicant），本地 mock，后续可接 /education/save。 */

export type AdmissionsApplicant = {
  id: string;
  name: string;
  title: string;
  student_no: string;
  gender: "男" | "女" | "";
  program: string;
  admissions_teacher: string;
  application_date: string;
  academic_term: string;
  student_batch_name: string;
  paid: "是" | "否";
  residence_type: "寄宿" | "走读" | "";
  tuition_reduction: number;
  student_email_id: string;
  student_category: "统招生" | "单招生" | "";
  phone: string;
  remark: string;
  created_at: string;
};

export const PROGRAM_OPTIONS = [
  "计算机应用技术",
  "机电一体化技术",
  "护理"
];

export const GENDER_OPTIONS = ["男", "女"] as const;
export const CATEGORY_OPTIONS = ["统招生", "单招生"] as const;
export const RESIDENCE_OPTIONS = ["寄宿", "走读"] as const;
export const PAID_OPTIONS = [
  { label: "已缴清", value: "是" },
  { label: "未缴清", value: "否" }
] as const;

const STORAGE_KEY = "edu-admissions-applicants-v1";

function pad(value: number) {
  return String(value).padStart(2, "0");
}

function todayText() {
  const date = new Date();
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function nowText() {
  const date = new Date();
  return `${todayText()} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function nextApplicantNo() {
  const date = new Date();
  const stamp = `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
  return `EDU-APP-${stamp}`;
}

function readAll(): AdmissionsApplicant[] {
  try {
    const raw = uni.getStorageSync(STORAGE_KEY);
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

function writeAll(rows: AdmissionsApplicant[]) {
  uni.setStorageSync(STORAGE_KEY, rows.slice(0, 200));
}

export function loadMyApplicants(teacherName: string) {
  return readAll()
    .filter(item => item.admissions_teacher === teacherName)
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
}

export function getApplicant(id: string) {
  return readAll().find(item => item.id === id);
}

export type ApplicantDraft = {
  title: string;
  student_no?: string;
  gender: "男" | "女" | "";
  program: string;
  student_category: "统招生" | "单招生" | "";
  residence_type: "寄宿" | "走读" | "";
  paid?: "是" | "否";
  tuition_reduction?: number;
  student_email_id?: string;
  phone?: string;
  student_batch_name?: string;
  remark?: string;
};

export function saveApplicant(
  teacherName: string,
  draft: ApplicantDraft,
  id?: string
) {
  const title = draft.title.trim();
  if (!title) throw new Error("请填写学生姓名");
  if (!draft.gender) throw new Error("请选择性别");
  if (!draft.program) throw new Error("请选择专业");
  if (!draft.student_category) throw new Error("请选择招生类别");
  if (!draft.residence_type) throw new Error("请选择住宿类型");

  const rows = readAll();
  const existing = id ? rows.find(item => item.id === id) : undefined;
  const row: AdmissionsApplicant = {
    id: existing?.id || `APP-${Date.now()}`,
    name: existing?.name || nextApplicantNo(),
    title,
    student_no: (draft.student_no || "").trim(),
    gender: draft.gender,
    program: draft.program,
    admissions_teacher: teacherName,
    application_date: existing?.application_date || todayText(),
    academic_term: existing?.academic_term || "2025-2026学年 第一学期",
    student_batch_name: (draft.student_batch_name || "2025级").trim() || "2025级",
    paid: draft.paid || "否",
    residence_type: draft.residence_type,
    tuition_reduction: Number(draft.tuition_reduction) || 0,
    student_email_id: (draft.student_email_id || "").trim(),
    student_category: draft.student_category,
    phone: (draft.phone || "").trim(),
    remark: (draft.remark || "").trim(),
    created_at: existing?.created_at || nowText()
  };

  const next = existing
    ? rows.map(item => (item.id === existing.id ? row : item))
    : [row, ...rows];
  writeAll(next);
  return row;
}

export function removeApplicant(id: string) {
  writeAll(readAll().filter(item => item.id !== id));
}
