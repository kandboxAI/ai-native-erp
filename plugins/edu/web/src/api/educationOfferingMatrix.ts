import { http } from "@/utils/http";
type Result<T = any> = { code: number; message: string; data: T };
export type MatrixRecord = Record<string, any>;
const base = "/api/education/offering-matrix";
export const matrixGet = (path: string, params?: MatrixRecord) =>
  http.request<Result>("get", base + path, { params });
export const matrixPost = (path: string, data: MatrixRecord) =>
  http.request<Result>("post", base + path, { data, timeout: 120000 });
export const matrixPut = (path: string, data: MatrixRecord) =>
  http.request<Result>("put", base + path, { data });
export function matrixRead(
  file: File,
  term_id: string,
  org_id: string,
  sheet_name = "",
) {
  const data = new FormData();
  data.append("file", file);
  data.append("term_id", term_id);
  if (org_id) data.append("org_id", org_id);
  if (sheet_name) data.append("sheet_name", sheet_name);
  return http.request<Result>("post", base + "/read", {
    data,
    timeout: 120000,
    transformRequest: [
      (body, headers) => {
        delete headers["Content-Type"];
        return body;
      },
    ],
  });
}
export async function matrixTemplate(term_id: string, org_id: string) {
  const data = await http.request<Blob>("get", base + "/template", {
    params: { term_id, org_id: org_id || undefined },
    responseType: "blob",
  });
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = "学校开课安排表.xlsx";
  a.click();
  URL.revokeObjectURL(url);
}
