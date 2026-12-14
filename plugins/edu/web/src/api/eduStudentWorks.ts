import { http } from "@/utils/http";

export type DataResult<T> = { code: number; message: string; data: T };

export type StudentWorkMaterial = {
  id: string;
  name: string;
  type: string;
  typeCode: string;
  size: number;
  sizeLabel: string;
};

export type StudentWorkStatus = "pending" | "scored" | "published";

export type StudentWorkItem = {
  id: string;
  title: string;
  studentId: string;
  studentName: string;
  className: string;
  major: string;
  coverUrl: string;
  coverName: string;
  instructorId: string;
  instructor: string;
  uploadedAt: string;
  description: string;
  score: number | null;
  comment: string;
  status: StudentWorkStatus;
  statusLabel: string;
  visibleToGuardian: boolean;
  scoredAt?: string | null;
  publishedAt?: string | null;
  materials: StudentWorkMaterial[];
};

export type StudentWorkStudentOption = {
  id: string;
  name: string;
  className: string;
  classId: string;
  major: string;
  majorId: string;
};

export type StudentWorkTeacherOption = {
  id: string;
  name: string;
  teacherCode: string;
  department: string;
};

export type StudentWorkOptions = {
  students: StudentWorkStudentOption[];
  teachers: StudentWorkTeacherOption[];
  classes: { id: string; name: string }[];
  currentTeacherId: string;
  canManage: boolean;
  canPublish: boolean;
};

export type StudentWorkPage = {
  list: StudentWorkItem[];
  total: number;
  page: number;
  pageSize: number;
};

const url = "/api/education/student-works";

/** multipart 请求：不设置 Content-Type，交给浏览器带上 boundary。 */
const multipartConfig = {
  timeout: 0,
  transformRequest: [
    (body: FormData, headers: Record<string, unknown>) => {
      delete headers["Content-Type"];
      return body;
    }
  ]
};

export const getStudentWorkOptions = () =>
  http.request<DataResult<StudentWorkOptions>>("get", `${url}/options`);

export const listStudentWorks = (params: Record<string, unknown>) =>
  http.request<DataResult<StudentWorkPage>>("get", url, { params });

export const listMyStudentWorks = (params: Record<string, unknown>) =>
  http.request<DataResult<StudentWorkPage>>("get", `${url}/mobile/mine`, {
    params
  });

export const getStudentWork = (id: string) =>
  http.request<DataResult<StudentWorkItem>>("get", `${url}/${id}`);

export const createStudentWork = (data: FormData) =>
  http.request<DataResult<StudentWorkItem>>("post", url, {
    data,
    ...multipartConfig
  });

export const updateStudentWork = (id: string, data: FormData) =>
  http.request<DataResult<StudentWorkItem>>("put", `${url}/${id}`, {
    data,
    ...multipartConfig
  });

export const deleteStudentWork = (id: string) =>
  http.request<DataResult<{ deleted: boolean }>>("delete", `${url}/${id}`);

export const scoreStudentWork = (
  id: string,
  data: { score: number; comment: string }
) =>
  http.request<DataResult<{ scored: boolean }>>("post", `${url}/${id}/score`, {
    data
  });

export const publishStudentWork = (id: string) =>
  http.request<DataResult<{ published: boolean }>>(
    "post",
    `${url}/${id}/publish`
  );

export const addStudentWorkAttachments = (id: string, data: FormData) =>
  http.request<DataResult<StudentWorkItem>>(
    "post",
    `${url}/${id}/attachments`,
    { data, ...multipartConfig }
  );

export const removeStudentWorkAttachment = (id: string, attachmentId: string) =>
  http.request<DataResult<{ deleted: boolean }>>(
    "delete",
    `${url}/${id}/attachments/${attachmentId}`
  );

export const downloadStudentWorkAttachment = (
  id: string,
  attachmentId: string
) =>
  http.request<Blob>(
    "get",
    `${url}/${id}/attachments/${attachmentId}/download`,
    { responseType: "blob", timeout: 0 }
  );

export const fetchStudentWorkCover = (id: string) =>
  http.request<Blob>("get", `${url}/${id}/cover`, {
    responseType: "blob",
    timeout: 0
  });
