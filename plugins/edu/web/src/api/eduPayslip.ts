import { http } from "@/utils/http";
type Result<T> = { code: number; message: string; data: T };
export type PayrollRow = {
  id: string;
  name: string;
  type: string;
  type_name: string;
  sheet: string;
  row: number;
  net: string;
  gross?: string | null;
  month?: string;
  match_status: string;
  sent_at?: string | null;
  user_id?: string | null;
  candidates?: { id: string; label: string }[];
  values?: Record<string, string | null>;
  fields?: { label: string; value: string | null; group?: string }[];
};
export type Batch = {
  id: string;
  month: string;
  status: string;
  version_no: number;
  file_name: string;
  people_count: number;
  slip_count: number;
  matched_count: number;
  sent_count: number;
  net_total: string;
};
export type Detail = {
  id: string;
  month: string;
  status: string;
  version_no: number;
  columns: { id: string; key: string; label: string; group?: string }[];
  rows: PayrollRow[];
  total: number;
  overview: { type: string; name: string; count: number; net: string }[];
  summaries: {
    label: string;
    people_count: string | null;
    amount: string | null;
    remark: string;
  }[];
};
export type Preview = {
  month: string;
  total: number;
  matched: number;
  net_total: string;
  existing_id?: string;
  existing_status?: string;
  rows: (Omit<PayrollRow, "id" | "net" | "values" | "type_name"> & {
    net: string | null;
  })[];
  errors: { sheet: string; row: number; message: string }[];
  warnings: string[];
  sheets: {
    type: string;
    name: string;
    count: number;
    net_field: string;
  }[];
};
const base = "/api/education/payroll";
export const payrollRequest = <T>(
  path: string,
  params?: Record<string, unknown>,
) => http.request<Result<T>>("get", base + path, { params });
export const payrollAction = (id: string, action: string, version_no: number) =>
  http.request<Result<{ sent?: number }>>(
    "post",
    `${base}/imports/${id}/${action}`,
    { data: { version_no } },
  );
export const bindPayroll = (
  id: string,
  slip: string,
  version_no: number,
  user_id: string | null,
) =>
  http.request<Result<unknown>>(
    "patch",
    `${base}/imports/${id}/slips/${slip}/account`,
    { data: { version_no, user_id } },
  );
export function uploadPayroll(
  file: File,
  preview: boolean,
  month: string,
  replace = false,
) {
  const data = new FormData();
  data.append("file", file);
  if (month) data.append("month", month);
  data.append("replace", String(replace));
  return http.request<Result<Preview & { id: string }>>(
    "post",
    `${base}/imports${preview ? "/preview" : ""}`,
    {
      data,
      timeout: 120000,
      transformRequest: [
        (body, headers) => {
          delete headers["Content-Type"];
          return body;
        },
      ],
    },
  );
}
export const money = (n: unknown) =>
  Number(n ?? 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
export const matchName = (s: string) =>
  ({ matched: "已匹配", unmatched: "未匹配", ambiguous: "同名待核对" })[s] || s;
