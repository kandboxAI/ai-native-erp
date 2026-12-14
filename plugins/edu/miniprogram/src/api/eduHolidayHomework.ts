import { requestApi } from "@/api/client";
import { fileUrl, type FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";
export type Mode = "teacher" | "family";
export type Batch = {
  id: string;
  title: string;
  start_date: string;
  end_date: string;
  deadline: string;
  assignment: string;
  attachments: FileItem[];
  alert_days: number;
  classes?: { value: string; label: string }[];
};
export type Day = {
  status: "future" | "pending" | "submitted" | "late" | "missed";
  submitted_at: string;
  photo_count: number;
  version: number | null;
};
export type Student = {
  student_id: string;
  student_no: string;
  student_name: string;
  class_id: string;
  class_name: string;
  days: Record<string, Day>;
  streak: number;
  submitted_count: number;
  missed_count: number;
  alert: boolean;
};
/** 作业照片：id 为文件 ID；url 为签名地址或本地临时路径 */
export type Photo = { id: string; url: string };
export type Submission = {
  id: string;
  date: string;
  photos: string[];
  photo_files: FileItem[];
  note: string;
  source: string;
  submitted_at: string;
  version: number;
};
export type RecordDetail = {
  record: Submission | null;
  guardian_name: string;
  relation: string;
  mobile: string;
};
const base = (mode: Mode) => `/api/holiday_homework/${mode}/batches`;
export const listBatches = (mode: Mode) =>
  requestApi<Batch[]>({ path: base(mode) });

export async function openAssignmentAttachment(file: FileItem) {
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    window.open(fileUrl(file.url), "_blank", "noopener,noreferrer");
    return;
  }
  try {
    const { url } = await requestApi<FileItem>({ path: `/api/files/${file.id}/url` });
    const signedUrl = fileUrl(url);
    if (file.file_kind === "image") {
      await uni.previewImage({ urls: [signedUrl] });
      return;
    }
    const downloaded = await uni.downloadFile({ url: signedUrl });
    if (downloaded.statusCode !== 200 || !downloaded.tempFilePath) {
      throw new Error("附件下载失败，请重试");
    }
    const extension = file.file_name.split(".").pop()?.toLowerCase();
    const fileType = ["doc", "docx", "xls", "xlsx", "ppt", "pptx", "pdf"].find(value => value === extension);
    await uni.openDocument({ filePath: downloaded.tempFilePath, fileType, showMenu: true });
  } catch (error) {
    uni.showToast({ title: error instanceof Error ? error.message : "当前无法打开此附件", icon: "none" });
  }
}

export const tracking = (mode: Mode, batch: string) =>
  requestApi<{ items: Student[]; server_time: string }>({
    path: `${base(mode)}/${batch}/tracking`,
  });
export const dayRecord = (
  mode: Mode,
  batch: string,
  student: string,
  day: string,
) =>
  requestApi<RecordDetail>({
    path: `${base(mode)}/${batch}/students/${student}/record`,
    data: { day },
    timeout: 30000,
  }).then((data) => ({
    ...data,
    record: data.record && {
      ...data.record,
      photos: data.record.photos.map(fileUrl),
      photo_files: data.record.photo_files.map((p) => ({
        ...p,
        url: fileUrl(p.url),
      })),
    },
  }));
export const saveSubmission = (
  batch: string,
  data: {
    student_id: string;
    date: string;
    photo_ids: string[];
    note: string;
    expected_version?: number;
  },
) =>
  requestApi<Submission>({
    path: `${base("family")}/${batch}/submissions`,
    method: "POST",
    data,
    timeout: 30000,
  });
export const statusText = (state: Day["status"] | undefined) =>
  ({
    future: "未到日期 / 非应交日",
    pending: "待上传",
    submitted: "已上传",
    late: "补交 / 迟交",
    missed: "未交",
  })[state || "future"];
