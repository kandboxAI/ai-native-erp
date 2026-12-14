import { http } from "@/utils/http";
type Reply<T> = { code: number; data: T; message: string };
export type PortraitRevision = {
  id: string;
  version_no: number | null;
  generated_at: string;
  plain_text?: string;
  source_counts: Record<string, number>;
  source_cutoff_at?: string | null;
  sources?: {
    log_id: string;
    recording_id: string | null;
    source_hash_snapshot: string;
  }[];
};
const root = "/api/education/student-portraits";
export const portraitHistory = (studentId: string, page = 1) =>
  http.request<Reply<{ items: PortraitRevision[]; total: number }>>(
    "get",
    `${root}/history`,
    { params: { student_id: studentId, page, page_size: 20 } },
  );
export const portraitRevision = (studentId: string, id: string) =>
  http.request<Reply<PortraitRevision>>("get", `${root}/revisions/${id}`, {
    params: { student_id: studentId },
  });

export const sendPortraitToGuardians = (studentId: string, id: string) =>
  http.request<Reply<{ status: "sent" | "already_sent"; recipient_count: number }>>(
    "post",
    `${root}/revisions/${id}/send-to-guardians`,
    { data: { student_id: studentId } },
  );
