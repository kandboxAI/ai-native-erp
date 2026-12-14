import { http } from "@/utils/http/index";
export type AnonymousCategory =
  "校园欺凌" | "设施隐患" | "师德师风" | "餐饮后勤" | "其他";

export type AnonymousStatus = "待处理" | "处理中" | "已办结";

export type AnonymousReport = {
  id: string;
  reported_at: string;
  category: AnonymousCategory;
  area: string;
  location: string;
  description: string;
  photos?: { name: string; url: string }[];
  version: number;
  actions?: {
    from_status: string;
    to_status: string;
    note: string;
    actor_name: string;
    created_at: string;
  }[];
  status: AnonymousStatus;
  process_note: string;
  reporter_name?: string;
  reporter_student?: string;
  reporter_class?: string;
};

export const categoryOptions: Array<{
  label: AnonymousCategory;
  value: AnonymousCategory;
}> = [
  { label: "校园欺凌", value: "校园欺凌" },
  { label: "设施隐患", value: "设施隐患" },
  { label: "师德师风", value: "师德师风" },
  { label: "餐饮后勤", value: "餐饮后勤" },
  { label: "其他", value: "其他" }
];

export const statusOptions: Array<{
  label: AnonymousStatus;
  value: AnonymousStatus;
}> = [
  { label: "待处理", value: "待处理" },
  { label: "处理中", value: "处理中" },
  { label: "已办结", value: "已办结" }
];

export const areaOptions = [
  "教学区",
  "宿舍区",
  "食堂",
  "操场",
  "校门口",
  "其他"
];

export function statusTag(status: AnonymousStatus) {
  if (status === "已办结") return "success";
  if (status === "处理中") return "warning";
  return "danger";
}

type Response<T> = { code: number; message: string; data: T };
const base = "/api/anonymous_report";
export const listAnonymousReports = (params: Record<string, unknown>) =>
  http.request<Response<{ items: AnonymousReport[]; total: number }>>(
    "get",
    base,
    {
      params: Object.fromEntries(
        Object.entries(params).filter(([, v]) => v !== "" && v != null)
      )
    }
  );
export const getAnonymousReport = (id: string) =>
  http.request<Response<AnonymousReport>>("get", `${base}/${id}`, {
    timeout: 30000
  });
export const processAnonymousReport = (
  id: string,
  data: { status: string; process_note: string; expected_version: number }
) =>
  http.request<Response<AnonymousReport>>("post", `${base}/${id}/process`, {
    data
  });
