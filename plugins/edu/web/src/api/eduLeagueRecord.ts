import { http } from "@/utils/http/index";
import type { FileItem } from "@/api/systemFile";

type Result<T> = { code: number; message: string; data: T };
export type LeagueRecordType = "league_lesson" | "league_activity";
export type LeagueWorkRecord = {
  id: string; org_id: string; record_type_code: LeagueRecordType; title: string;
  record_date: string; location: string; content: string; recorder_name: string;
  created_at: string; updated_at: string; can_manage: boolean; participant_count?: number;
  students?: { id: string; student_name: string }[]; photos?: FileItem[]; attachments?: FileItem[];
};
export type LeagueRecordPayload = {
  record_type_code: LeagueRecordType; title: string; record_date: string;
  location: string; content: string; student_ids: string[]; photo_ids: string[]; attachment_ids: string[];
};
const base = "/api/education/league-records";
export const getLeagueRecords = (params: Record<string, unknown>) =>
  http.request<Result<{ items: LeagueWorkRecord[]; total: number }>>("get", base, { params });
export const getLeagueRecord = (id: string) =>
  http.request<Result<LeagueWorkRecord>>("get", `${base}/${encodeURIComponent(id)}`);
export const saveLeagueRecord = (data: LeagueRecordPayload, id?: string) =>
  http.request<Result<{ id: string }>>(id ? "put" : "post", id ? `${base}/${encodeURIComponent(id)}` : base, { data });
export const deleteLeagueRecord = (id: string) =>
  http.request<Result<{ id: string }>>("delete", `${base}/${encodeURIComponent(id)}`);
export const getLeagueRecordStudents = (keyword: string, org_id?: string) =>
  http.request<Result<{ items: { id: string; label: string }[] }>>("get", `${base}/students`, { params: { keyword, org_id } });
