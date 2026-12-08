import { requestApi, apiBaseUrl } from "@/api/client";
import { appStore } from "@/store/app";
import { fileUrl } from "@/api/systemFile";

export type StudentWork = {
  id: string;
  title: string;
  studentId: string;
  studentName: string;
  className: string;
  instructorId: string;
  instructor: string;
  description: string;
  score: number | null;
  comment: string;
  status: string;
  statusLabel: string;
  publishedAt: string;
};
export type WorkOptions = {
  teachers: Array<{ id: string; name: string }>;
  students: Array<{
    id: string;
    name: string;
    classId: string;
    className: string;
  }>;
  classes: Array<{ id: string; name: string }>;
  currentTeacherId: string;
  canManage: boolean;
  canPublish: boolean;
};
export type WorkMedia = {
  cover_url: string;
  materials: Array<{
    id: string;
    name: string;
    type_code: string;
    url: string;
  }>;
};
const path = "/api/education/student-works";
export const workOptions = () =>
  requestApi<WorkOptions>({ path: `${path}/options` });
export const listWorks = (data: Record<string, unknown>) =>
  requestApi<{ list: StudentWork[]; total: number }>({
    path: `${path}/mobile/mine`,
    data,
  });
export const getWork = (id: string) =>
  requestApi<StudentWork>({ path: `${path}/${id}` });
export const workMedia = (id: string) =>
  requestApi<WorkMedia>({ path: `${path}/mobile/${id}/media` });
export const createWork = (data: Record<string, unknown>) =>
  requestApi<StudentWork>({
    path: `${path}/mobile`,
    method: "POST",
    data,
    timeout: 120000,
  });
export const scoreWork = (id: string, score: number, comment: string) =>
  requestApi({
    path: `${path}/${id}/score`,
    method: "POST",
    data: { score, comment },
  });
export const publishWork = (id: string) =>
  requestApi({ path: `${path}/${id}/publish`, method: "POST" });
export async function downloadWorkFile(url: string): Promise<string> {
  const target = fileUrl(url);
  return new Promise((resolve, reject) =>
    uni.downloadFile({
      url: target,
      header: target.startsWith(apiBaseUrl + "/api/")
        ? {
            Authorization: `Bearer ${appStore.state.account?.accessToken || ""}`,
          }
        : undefined,
      success: (response) =>
        response.statusCode === 200
          ? resolve(response.tempFilePath)
          : reject(new Error("文件暂时无法读取，请刷新重试")),
      fail: () => reject(new Error("文件下载失败")),
    }),
  );
}
