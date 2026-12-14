import { requestApi } from "@/api/client";
import { fileUrl } from "@plugins/edu/miniprogram/src/api/eduFile";
import { compactQuery } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
export const LOG_TYPES = [
  "访谈",
  "团委谈心谈话",
  "催促缴费",
  "家访",
  "主题班会",
  "催促早起",
  "陪同跑操",
  "带领早读",
  "自习课守堂",
  "管理午休",
  "校园安全巡查",
  "寝室卫生检查",
  "违禁物品清查",
  "安全教育",
  "安全隐患排查",
  "其他",
] as const;
export type ClassLog = {
  id: string;
  date: string;
  log_type: string;
  title: string;
  class_name: string;
  student_name: string;
  student_id?: string | null;
  portrait_summary?: string;
  portrait_summary_is_revised?: boolean;
  portrait_summary_status_code?: string;
  portrait_summary_source_hash?: string;
  portrait_summary_error?: string;
  portrait_summary_generated_at?: string | null;
  teacher: string;
  content: string;
  parent_summary: string;
  parent_visible?: boolean;
  can_use_in_portrait?: boolean;
  notice?: string;
  recipients?: number;
  published_at: string | null;
  created_at?: string;
  version: number;
  photos: string[];
};
type WireLog = Omit<ClassLog, "photos"> & {
  photos: { name: string; url: string }[];
};
export type Option = { value: string; label: string };
const adapt = (r: WireLog): ClassLog => ({
  ...r,
  photos: r.photos.map((p) => fileUrl(p.url)),
});
const base = "/api/class_log";
export const today = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
};
export const parentFacingText = (r: ClassLog) => r.parent_summary || r.content;
export const logOptions = () =>
  requestApi<{ classes: Option[]; recorder: string }>({
    path: `${base}/options`,
  });
export const logStudents = (class_id: string, day: string) =>
  requestApi<Option[]>({ path: `${base}/students`, data: { class_id, day } });
export async function listLogs(
  params: Record<string, unknown>,
  parent = false,
) {
  const data = await requestApi<{ items: WireLog[]; total: number }>({
    path: `${base}${parent ? "/parent-feed" : ""}`,
    data: compactQuery(params),
  });
  return { ...data, items: data.items.map(adapt) };
}
export const getLog = async (id: string, parent = false) =>
  adapt(
    await requestApi<WireLog>({
      path: `${base}${parent ? "/parent-feed" : ""}/${id}`,
      timeout: 30000,
    }),
  );
export const saveLog = async (data: Record<string, unknown>) =>
  adapt(
    await requestApi<WireLog>({
      method: "POST",
      path: base,
      data,
      timeout: 30000,
    }),
  );
export const publishLog = async (r: ClassLog, parent_summary?: string) =>
  adapt(
    await requestApi<WireLog>({
      method: "POST",
      path: `${base}/${r.id}/publish`,
      data: {
        parent_visible: !r.parent_visible,
        expected_version: r.version,
        ...(parent_summary !== undefined ? { parent_summary } : {}),
      },
    }),
  );

export const retryInterviewSummary = async (row: Pick<ClassLog, "id">) =>
  adapt(
    await requestApi<WireLog>({
      method: "POST",
      path: `${base}/${row.id}/summary`,
      timeout: 120000,
    }),
  );
export const editInterviewSummary = async (row: Pick<ClassLog, "id" | "version">, content: string) =>
  adapt(await requestApi<WireLog>({
    method: "PUT",
    path: `${base}/${row.id}/summary`,
    data: { content, expected_version: row.version },
  }));
export const updatePortraitFromInterview = (row: ClassLog) =>
  requestApi<{ id: string; version_no: number }>({
    method: "POST",
    path: `${base}/${row.id}/student-portrait`,
    data: { summary_source_hash: row.portrait_summary_source_hash },
    timeout: 120000,
  });
export const summaryStates: Record<string, string> = {
  manual: "教师总结已保存",
  not_applicable: "未关联具体学生",
  waiting_review: "待转写",
  waiting_identity: "待确认发言人身份",
  ready_summary: "发言人身份已确认",
  pending: "等待 AI 总结",
  processing: "AI 总结中",
  succeeded: "摘要就绪",
  failed: "总结失败",
};

export type InterviewGuide = {
  opening: string;
  questions: { focus: string; question: string; follow_up: string }[];
  closing: string;
  portrait_version_id: string;
  portrait_version_no: number;
};
export const getInterviewGuide = (
  student_id: string,
  class_id: string,
  date: string,
) =>
  requestApi<InterviewGuide>({
    path: `${base}/interview-guide`,
    data: { student_id, class_id, date },
  });
