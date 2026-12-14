import { http } from "@/utils/http";

type Result<T> = { code: number; message: string; data: T };
export type AdmissionPersonOption = { value: string; label: string };
const base = "/api/admission_teacher";

export const searchAdmissionPeople = (orgId: string, keyword: string) =>
  http.request<Result<AdmissionPersonOption[]>>("get", `${base}/account-options`, {
    params: { org_id: orgId, keyword },
  });

export const registerAdmissionPerson = (data: {
  org_id: string;
  existing_party_id: string;
  employment_type_code: "regular" | "part_time";
  responsible_area?: string;
}) => http.request<Result<unknown>>("post", `${base}/create`, { data });

export const bindAdmissionAccount = (id: string, data: { existing_party_id: string } | { mobile: string }) =>
  http.request<Result<unknown>>("post", `${base}/${id}/account`, { data });
