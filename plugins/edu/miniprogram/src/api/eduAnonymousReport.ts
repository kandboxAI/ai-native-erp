import { requestApi } from "@/api/client";
import type { FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";
export const categoryOptions = [
  "校园欺凌",
  "设施隐患",
  "师德师风",
  "餐饮后勤",
  "其他",
] as const;
export const areaOptions = [
  "教学区",
  "宿舍区",
  "食堂",
  "操场",
  "校门口",
  "其他",
];
export type AnonymousCategory = (typeof categoryOptions)[number];
export type AnonymousReport = {
  id: string;
  reported_at: string;
  category: string;
  area: string;
  location: string;
  description: string;
  status: string;
  process_note: string;
  version: number;
  photos?: FileItem[];
};
const base = "/api/anonymous_report/student";
export const saveAnonymousReport = (data: {
  category: AnonymousCategory;
  area: string;
  location: string;
  description: string;
  photo_ids: string[];
}) =>
  requestApi<AnonymousReport>({
    path: base,
    method: "POST",
    data,
    timeout: 30000,
  });
export const myAnonymousReports = (page = 1) =>
  requestApi<{ items: AnonymousReport[]; total: number }>({
    path: base,
    data: { page, page_size: 10 },
  });
export const getAnonymousReport = (id: string) =>
  requestApi<AnonymousReport>({ path: `${base}/${id}` });
