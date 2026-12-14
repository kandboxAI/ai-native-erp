import { requestApi } from "@/api/client";

export interface FamilyReceipt {
  reading_summary?: string;
  has_reading_details?: boolean;
  has_home_checkin?: boolean;
  id: string;
  scene_name: string;
  title: string;
  content: string | null;
  occurred_at: string;
  student_name: string;
  class_name: string;
  requires_confirmation: boolean;
  recipient_count: number;
  read_count: number;
  confirmed_count: number;
  delivery: string;
  external_sent_count: number;
  external_pending_count: number;
  external_failed_count: number;
  task_id: string | null;
  task_status: string | null;
  task_reason: string | null;
  task_result: string | null;
  can_resend: boolean;
  can_close_task: boolean;
}

const base = "/api/education/family-notices";
export type ReadingDetail = { context_name: string; recipient_name: string; audience_name: string; status: string; read_at: string | null; needs_followup: boolean };
export const familyReadingDetails = (id: string) => requestApi<{ reading_summary: string; reading_details: ReadingDetail[] }>({ path: `${base}/${id}/reading-details` });
export type HomeCheckins = {
  total: number;
  confirmed_count: number;
  pending_count: number;
  no_account_count: number;
  items: {
    student_id: string;
    student_name: string;
    status: "未打卡" | "已打卡";
    has_account: boolean;
    checked_in_at: string | null;
  }[];
};
export const familyHomeCheckins = (id: string) =>
  requestApi<HomeCheckins>({ path: `/api/education/safety-notices/checkins/${id}` });
export const listFamilyReceipts = (page: number, scene_key?: string) =>
  requestApi<{ items: FamilyReceipt[]; total: number }>({
    path: base,
    data: { page, page_size: 20, ...(scene_key ? { scene_key } : {}) },
  });

export const resendFamilyNotice = (id: string) =>
  requestApi<{ added: number; retried: number; bound: number }>({
    path: `${base}/${id}/resend`,
    method: "POST",
  });

export const closeFamilyContact = (id: string, note: string) =>
  requestApi<{ id: string }>({
    path: `${base}/tasks/${id}/close`,
    method: "POST",
    data: { note },
  });
