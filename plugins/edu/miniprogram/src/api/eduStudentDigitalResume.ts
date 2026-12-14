import { apiBaseUrl, refreshApiSession, requestApi } from "@/api/client";
import { appStore } from "@/store/app";

export const DIGITAL_RESUME_EVIDENCE_SCENE =
  "edu_student_digital_resume_evidence";

export type DigitalResumeItem = {
  id: string;
  evidenceId: string | null;
  kind: "project" | "assignment" | "certificate" | "internship" | "growth";
  sourceType: string;
  sourceId: string;
  title: string;
  date: string;
  activityStartDate?: string | null;
  activityEndDate?: string | null;
  source: string;
  summary: string;
  contribution: string;
  result: string;
  participants: string[];
  capabilityTags: string[];
  aiUsage: string;
  aiUsed: boolean;
  files: string[];
  evidenceLinks: string[];
  originalEvidence: string[];
  status:
    | "draft"
    | "pending"
    | "returned"
    | "rejected"
    | "verified"
    | "self_attested"
    | "recorded";
  statusLabel: string;
  eventComplete: boolean;
  resumeEligibilityIssues: string[];
  evidenceLevel: "A" | "B" | "C" | "D" | null;
  evidenceLevelLabel: string;
  archiveOrigin?: "student" | "assistant";
  sourceRecord?: boolean;
  reviewer?: string;
  reviewedAt?: string;
  reviewFeedback?: string;
  resumeEligible: boolean;
  consentGranted: boolean;
  consentScopes: Array<"resume" | "application">;
};

export type DigitalResumeMine = {
  student: {
    id: string;
    studentNo: string;
    name: string;
    className: string;
    majorName: string;
  };
  items: DigitalResumeItem[];
  auditLog: Array<{
    id: string;
    time: string;
    actor: string;
    action: string;
    target: string;
  }>;
  counts: { all: number; verified: number; pending: number; resume: number };
};

export type DigitalResumeVideoJob = {
  id: string;
  status: "queued" | "generating" | "ready" | "failed";
  progress: number;
  destinationCode: string;
  destinationLabel: string;
  targetPosition: string;
  durationSeconds: number;
  error: string | null;
  createdAt: string;
  completedAt: string | null;
  hasVideo: boolean;
};

export type DigitalResumeArchiveCandidate = {
  evidence_type_code: "project";
  title: string;
  summary: string;
  contribution: string;
  result: string | null;
  participants: string[];
  capability_tags: string[];
  activity_start_date: string | null;
  activity_end_date: string | null;
  ai_used: true;
  ai_usage_summary: string;
  ai_session_ref: string;
  ai_run_ref: string | null;
  source_run_count: number;
  confirmation_required: true;
  attachments_required_from_student: true;
};

const base = "/api/education/student-digital-resume";

export const getMyDigitalResume = () =>
  requestApi<DigitalResumeMine>({ path: `${base}/mine` });

export const generateDigitalResumeVideo = (data: {
  destination_code:
    | "academic_transfer"
    | "vocational_admission"
    | "manufacturing"
    | "new_media"
    | "entrepreneurship";
  target_position: string;
}) =>
  requestApi<DigitalResumeVideoJob>({
    path: `${base}/video/generate`,
    method: "POST",
    data,
    timeout: 30_000,
  });

export const getMyDigitalResumeVideo = () =>
  requestApi<DigitalResumeVideoJob | null>({ path: `${base}/video/mine` });

export async function downloadDigitalResumeVideo(videoId: string) {
  const ownerId = appStore.state.account?.userId;
  if (!ownerId) throw new Error("请先登录后再预览视频简历。");
  if ((appStore.state.account?.expiresAt || 0) <= Date.now() + 30_000) {
    await refreshApiSession();
  }
  const download = () =>
    new Promise<UniApp.DownloadSuccessData>((resolve, reject) => {
      const token = appStore.state.account?.accessToken;
      if (!token || appStore.state.account?.userId !== ownerId) {
        reject(new Error("登录状态已变化，请重新操作。"));
        return;
      }
      uni.downloadFile({
        url: `${apiBaseUrl}${base}/video/${encodeURIComponent(videoId)}/file`,
        header: { Authorization: `Bearer ${token}` },
        timeout: 120_000,
        success: resolve,
        fail: (error) =>
          reject(new Error(error.errMsg || "视频简历下载失败，请重试。")),
      });
    });

  let response = await download();
  if (response.statusCode === 401) {
    await refreshApiSession();
    response = await download();
  }
  if (response.statusCode < 200 || response.statusCode >= 300) {
    throw new Error(`视频简历获取失败（HTTP ${response.statusCode}）。`);
  }
  return response.tempFilePath;
}

export async function downloadDigitalResumePdf() {
  const ownerId = appStore.state.account?.userId;
  if (!ownerId) throw new Error("请先登录后再导出简历。");
  if ((appStore.state.account?.expiresAt || 0) <= Date.now() + 30_000) {
    await refreshApiSession();
  }

  const download = () =>
    new Promise<UniApp.DownloadSuccessData>((resolve, reject) => {
      const token = appStore.state.account?.accessToken;
      if (!token || appStore.state.account?.userId !== ownerId) {
        reject(new Error("登录状态已变化，请重新操作。"));
        return;
      }
      uni.downloadFile({
        url: `${apiBaseUrl}${base}/resume/pdf`,
        header: { Authorization: `Bearer ${token}` },
        timeout: 30_000,
        success: resolve,
        fail: (error) =>
          reject(new Error(error.errMsg || "PDF 简历下载失败，请重试。")),
      });
    });

  let response = await download();
  if (response.statusCode === 401) {
    await refreshApiSession();
    response = await download();
  }
  if (response.statusCode === 409) {
    throw new Error("还没有已授权用于简历的成长记录，请先完成核验并授权。");
  }
  if (response.statusCode < 200 || response.statusCode >= 300) {
    throw new Error(`PDF 简历导出失败（HTTP ${response.statusCode}）。`);
  }
  return response.tempFilePath;
}

export function shareOrSaveDigitalResume(filePath: string) {
  type ShareFileOptions = {
    filePath: string;
    fileName: string;
    success?: () => void;
    fail?: (error: { errMsg?: string }) => void;
  };
  type WeChatRuntime = typeof globalThis & {
    wx?: { shareFileMessage?: (options: ShareFileOptions) => void };
  };
  const wechat = (globalThis as WeChatRuntime).wx;
  if (wechat?.shareFileMessage) {
    return new Promise<void>((resolve, reject) => {
      wechat.shareFileMessage?.({
        filePath,
        fileName: "数字分身简历.pdf",
        success: resolve,
        fail: (error) =>
          reject(new Error(error.errMsg || "简历分享失败，请重试。")),
      });
    });
  }
  if (typeof document !== "undefined") {
    const link = document.createElement("a");
    link.href = filePath;
    link.download = "数字分身简历.pdf";
    link.click();
    return Promise.resolve();
  }
  return Promise.reject(new Error("当前客户端不支持导出 PDF 简历文件。"));
}

export const previewDigitalResumeArchive = (sessionId: string) =>
  requestApi<DigitalResumeArchiveCandidate>({
    path: `${base}/archive/preview`,
    method: "POST",
    data: { session_id: sessionId },
  });

export const createDigitalResumeEvidence = (data: {
  evidence_type_code: "project" | "growth";
  title: string;
  summary: string;
  contribution: string;
  result?: string;
  activity_start_date: string;
  activity_end_date: string;
  participants: string[];
  capability_tags: string[];
  ai_used: boolean;
  ai_usage_summary?: string;
  ai_session_ref?: string;
  attachment_ids: string[];
  evidence_links: string[];
}) =>
  requestApi<{ id: string; status: string }>({
    path: `${base}/evidence`,
    method: "POST",
    data,
  });

export const submitDigitalResumeEvidence = (id: string) =>
  requestApi<{ id: string; status: string }>({
    path: `${base}/evidence/${encodeURIComponent(id)}/submit`,
    method: "POST",
  });

export const updateDigitalResumeEvidence = (
  id: string,
  data: {
    evidence_type_code: "project" | "growth";
    title: string;
    summary: string;
    contribution: string;
    result?: string | null;
    activity_start_date: string;
    activity_end_date: string;
    participants: string[];
    capability_tags: string[];
    ai_used: boolean;
    ai_usage_summary?: string;
    attachment_ids?: string[];
    evidence_links?: string[];
  },
) =>
  requestApi<{ id: string; status: string }>({
    path: `${base}/evidence/${encodeURIComponent(id)}`,
    method: "PUT",
    data,
  });

export const setDigitalResumeConsent = (data: {
  source_type_code: string;
  source_id: string;
  purpose_code: "resume" | "application";
  is_granted: boolean;
}) =>
  requestApi<{ sourceType: string; sourceId: string; isGranted: boolean }>({
    path: `${base}/consents`,
    method: "PUT",
    data,
  });
