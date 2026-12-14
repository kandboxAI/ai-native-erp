import { http } from "@/utils/http";
type Result<T = any> = { code: number; message: string; data: T };
const base = "/api/education/fee/year-schemes";
export const yearFeeOptions = (params: Record<string, unknown>) =>
  http.request<Result>("get", `${base}/options`, { params });
export const yearFeeSchemes = (org_id?: string) =>
  http.request<Result>("get", base, { params: { org_id } });
export const yearFeeDetail = (id: string) =>
  http.request<Result>("get", `${base}/${id}`);
export const createYearFee = (data: Record<string, unknown>) =>
  http.request<Result>("post", base, { data });
export const deleteYearFee = (id: string, revision: number) =>
  http.request<Result>("delete", `${base}/${id}`, { params: { revision } });
export const saveYearProject = (
  id: string,
  projectId: string | undefined,
  data: Record<string, unknown>,
) =>
  http.request<Result>(
    projectId ? "put" : "post",
    `${base}/${id}/projects${projectId ? `/${projectId}` : ""}`,
    { data },
  );
export const removeYearProject = (
  id: string,
  projectId: string,
  revision: number,
) =>
  http.request<Result>("delete", `${base}/${id}/projects/${projectId}`, {
    params: { revision },
  });
export const confirmYearFee = (id: string, data: Record<string, unknown>) =>
  http.request<Result>("post", `${base}/${id}/confirm`, { data });
export const issueYearFee = (id: string, data: Record<string, unknown>) =>
  http.request<Result>("post", `${base}/${id}/issue`, { data });

export const downloadYearPriceTemplate = (id: string, scope: string) =>
  http.request<Blob>("get", `${base}/${id}/price-template`, {
    params: { scope },
    responseType: "blob",
  });
