import { requestApi } from "@/api/client";

const base = "/api/education/student-portraits";
const students = `${base}/mobile/students`;

export interface PortraitStudent {
  id: string;
  student_name: string;
  student_no: string;
}

export interface PortraitVersion {
  requires_regeneration?: boolean;
  id: string;
  version_no: number;
  generated_at: string;
  source_counts?: { interviews?: number };
  source_cutoff_at?: string;
  plain_text?: string;
  editable_text?: string;
  headline?: string;
  report_summary?: string;
  advisor_comment?: string;
  items?: { item_kind_key: string; content: string; sort_no: number }[];
  source_log_ids?: string[];
}

export type ArchiveRow = Record<string, string | number | null>;

export interface PortraitDetail {
  student: PortraitStudent & {
    major_name?: string;
    class_name?: string;
    cohort?: string;
    joining_date?: string;
    registration_status_code?: string;
    residence_type?: string;
    head_teacher_name?: string;
    avatar_url?: string;
    student_mobile_number?: string;
    guardians?: (string | null)[];
  };
  sections: Record<string, ArchiveRow[]>;
  latest: PortraitVersion | null;
  changed_interviews: number;
  can_manage: boolean;
  can_send: boolean;
  can_view_fees?: boolean;
}

type Page<T> = { items: T[]; total: number };
const studentPath = (id: string) => `${students}/${encodeURIComponent(id)}`;

export const listPortraitStudents = (keyword: string, page: number) =>
  requestApi<Page<PortraitStudent> & { can_search: boolean }>({ path: students, data: { keyword, page } });
export const getPortraitDetail = (id: string) =>
  requestApi<PortraitDetail>({ path: studentPath(id) });
export const listPortraitVersions = (id: string, page: number) =>
  requestApi<Page<PortraitVersion>>({ path: `${studentPath(id)}/history`, data: { page } });
export const getPortraitVersion = (id: string, versionId: string) =>
  requestApi<PortraitVersion>({ path: `${studentPath(id)}/revisions/${encodeURIComponent(versionId)}` });
export const generatePortrait = (id: string) =>
  requestApi({ path: `${base}/generate`, method: "POST", data: { student_id: id }, timeout: 130000 });
export const editPortrait = (id: string, versionId: string, text: string) =>
  requestApi({ path: `${base}/edit`, method: "POST", data: { student_id: id, base_portrait_id: versionId, text } });
export const sendPortrait = (id: string, versionId: string) =>
  requestApi<{ status: string; recipient_count: number }>({
    path: `${base}/revisions/${encodeURIComponent(versionId)}/send-to-guardians`,
    method: "POST", data: { student_id: id },
  });
