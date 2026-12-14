import { http } from "@/utils/http";

type DataResult<T> = { code: number; message: string; data: T };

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
  eventComplete: boolean;
  resumeEligibilityIssues: string[];
  evidenceLevel: "A" | "B" | "C" | "D" | null;
  evidenceLevelLabel: string;
  status:
    | "draft"
    | "pending"
    | "returned"
    | "rejected"
    | "verified"
    | "self_attested"
    | "recorded";
  statusLabel?: string;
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

export type DigitalResumeReviewQueue = {
  student: {
    id: string;
    studentNo: string;
    name: string;
    className: string;
    majorName: string;
  };
  items: DigitalResumeItem[];
  records: DigitalResumeItem[];
  auditLog: Array<{
    id: string;
    time: string;
    actor: string;
    action: string;
    target: string;
  }>;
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

const base = "/api/education/student-digital-resume";

export const getMyDigitalResume = () =>
  http.request<DataResult<DigitalResumeMine>>("get", `${base}/mine`);

export const generateDigitalResumeVideo = (data: {
  destination_code:
    | "academic_transfer"
    | "vocational_admission"
    | "manufacturing"
    | "new_media"
    | "entrepreneurship";
  target_position: string;
}) =>
  http.request<DataResult<DigitalResumeVideoJob>>(
    "post",
    `${base}/video/generate`,
    { data },
  );

export const getMyDigitalResumeVideo = () =>
  http.request<DataResult<DigitalResumeVideoJob | null>>(
    "get",
    `${base}/video/mine`,
  );

export const getMyDigitalResumePdf = () =>
  http.request<Blob>("get", `${base}/resume/pdf`, {
    responseType: "blob",
    timeout: 30_000,
  });

export const saveDigitalResumeToPersonalKnowledge = (data: {
  file_name: string;
  content_type: "application/pdf";
  content_base64: string;
}) =>
  http.request<DataResult<{ id: string; file_name: string; saved_at: string }>>(
    "post",
    "/api/knowledge/material-library/save",
    { data },
  );

export const getDigitalResumeReviewQueue = (studentId: string) =>
  http.request<DataResult<DigitalResumeReviewQueue>>(
    "get",
    `${base}/review/queue?student_id=${encodeURIComponent(studentId)}`,
  );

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
  http.request<DataResult<{ id: string; status: string }>>(
    "post",
    `${base}/evidence`,
    { data },
  );

export const updateDigitalResumeEvidence = (
  id: string,
  data: Record<string, unknown>,
) =>
  http.request<DataResult<{ id: string; status: string }>>(
    "put",
    `${base}/evidence/${encodeURIComponent(id)}`,
    { data },
  );

export const submitDigitalResumeEvidence = (id: string) =>
  http.request<DataResult<{ id: string; status: string }>>(
    "post",
    `${base}/evidence/${id}/submit`,
  );

export const reviewDigitalResumeEvidence = (
  id: string,
  data: { decision: "approve" | "return" | "reject"; feedback: string },
) =>
  http.request<DataResult<{ id: string; status: string }>>(
    "post",
    `${base}/review/${id}`,
    { data },
  );

export const setDigitalResumeConsent = (data: {
  source_type_code: string;
  source_id: string;
  purpose_code?: "resume" | "application";
  is_granted: boolean;
}) =>
  http.request<
    DataResult<{ sourceType: string; sourceId: string; isGranted: boolean }>
  >("put", `${base}/consents`, { data });

export const getDigitalResumePreview = (studentId: string) =>
  http.request<Blob>(
    "get",
    `${base}/resume?student_id=${encodeURIComponent(studentId)}`,
    { responseType: "blob" },
  );

export const getDigitalResumeVideo = (studentId: string) =>
  http.request<DataResult<DigitalResumeVideoJob | null>>(
    "get",
    `${base}/review/video?student_id=${encodeURIComponent(studentId)}`,
  );

export const getDigitalResumeVideoFile = (videoId: string) =>
  http.request<Blob>(
    "get",
    `${base}/video/${encodeURIComponent(videoId)}/file`,
    { responseType: "blob", timeout: 120_000 },
  );
