import { http } from "@/utils/http/index";
export type ClassLogType =
  | "访谈"
  | "团委谈心谈话"
  | "催促缴费"
  | "家访"
  | "主题班会"
  | "催促早起"
  | "陪同跑操"
  | "带领早读"
  | "自习课守堂"
  | "管理午休"
  | "校园安全巡查"
  | "寝室卫生检查"
  | "违禁物品清查"
  | "安全教育"
  | "安全隐患排查"
  | "其他";
/** 照片（file_attachment）；url 为临时签名链接 */
export type Photo = { id: string; name: string; url: string };
export type Option = {
  org_id?: string;
  value: string;
  label: string;
};
export type ClassLog = {
  row_kind?: "log" | "todo";
  todo_id?: string;
  status_code?: "pending" | "completed" | "cancelled";
  status_label?: string;
  source_label?: string;
  assignee_names?: string[];
  due_at?: string | null;
  is_overdue?: boolean;
  can_handle?: boolean;
  log_id?: string | null;
  id: string;
  date: string;
  log_type: ClassLogType;
  title: string;
  class_id: string;
  class_name: string;
  student_id: string | null;
  student_name: string;
  teacher: string;
  content: string;
  parent_summary: string;
  parent_visible: boolean;
  can_use_in_portrait?: boolean;
  portrait_summary?: string;
  portrait_summary_is_revised?: boolean;
  portrait_summary_status_code?: string;
  portrait_summary_source_hash?: string;
  portrait_summary_error?: string;
  portrait_summary_generated_at?: string | null;
  notice?: string;
  recipients?: number;
  published_at: string | null;
  created_at: string;
  version: number;
  photos: Photo[];
};
export type SaveLog = {
  todo_id?: string;
  class_id: string;
  student_id: string | null;
  date: string;
  log_type: ClassLogType;
  title: string;
  content: string;
  parent_summary: string;
  parent_visible: boolean;
  can_use_in_portrait?: boolean;
  /** 照片：先经 /api/files 直传（场景 class_log_photo），提交文件 ID */
  photo_ids: string[];
  expected_version?: number;
};
export type LogOptions = {
  classes: Option[];
  recorder: string;
  types: ClassLogType[];
};
type Response<T> = { code: number; message: string; data: T };
const base = "/api/class_log";
export type InterviewRecording = {
  id: string;
  duration_ms: number;
  status_code: "ready" | "processing" | "succeeded" | "failed";
  audio: { url: string; file_name: string } | null;
};

export const listInterviewRecordings = (id: string) =>
  http.request<Response<{ items: InterviewRecording[] }>>(
    "get", `${base}/${encodeURIComponent(id)}/recordings`
  );
const clean = (params: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== "" && v != null),
  );
export const logOptions = () =>
  http.request<Response<LogOptions>>("get", `${base}/options`);
export const logStudents = (class_id: string, day: string) =>
  http.request<Response<Option[]>>("get", `${base}/students`, {
    params: { class_id, day },
  });
export const listLogs = (params: Record<string, unknown>) =>
  http.request<Response<{ items: ClassLog[]; total: number }>>("get", base, {
    params: clean(params),
  });
export const getLog = (id: string) =>
  http.request<Response<ClassLog>>("get", `${base}/${id}`);
export const saveLog = (data: SaveLog, id?: string) =>
  http.request<Response<ClassLog>>(
    id ? "put" : "post",
    id ? `${base}/${id}` : base,
    { data, timeout: 30000 },
  );
export const publishLog = (row: ClassLog) =>
  http.request<Response<ClassLog>>("post", `${base}/${row.id}/publish`, {
    data: {
      parent_visible: !row.parent_visible,
      expected_version: row.version,
    },
  });
export const deleteLog = (row: ClassLog) =>
  http.request<Response<{ id: string }>>("delete", `${base}/${row.id}`, {
    params: { expected_version: row.version },
  });

export const retryInterviewSummary = (row: ClassLog) =>
  http.request<Response<ClassLog>>("post", `${base}/${row.id}/summary`, {
    timeout: 120000,
  });
export const updatePortraitFromInterview = (row: ClassLog) =>
  http.request<Response<{ id: string; version_no: number }>>(
    "post",
    `${base}/${row.id}/student-portrait`,
    {
      data: { summary_source_hash: row.portrait_summary_source_hash },
      timeout: 120000,
    },
  );
export const summaryStates: Record<string, string> = {
  manual: "教师总结已保存",
  not_applicable: "未关联具体学生",
  waiting_review: "待转写",
  waiting_identity: "待确认发言人身份",
  ready_summary: "可点击 AI总结",
  pending: "等待 AI 总结",
  processing: "AI 总结中",
  succeeded: "摘要就绪",
  failed: "总结失败",
};
