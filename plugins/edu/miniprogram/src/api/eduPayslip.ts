import { requestApi } from "@/api/client";
export type Payslip = {
  id: string;
  month: string;
  name: string;
  type_name: string;
  sheet: string;
  net: string;
  fields?: { label: string; value: string | null; group?: string }[];
};
export const listPayslips = (data: Record<string, unknown>) =>
  requestApi<{ rows: Payslip[]; total: number }>({
    path: "/api/education/payroll/my-slips",
    data,
  });
export const getPayslip = (id: string) =>
  requestApi<Payslip>({
    path: `/api/education/payroll/my-slips/${encodeURIComponent(id)}`,
  });
export const money = (n: unknown) =>
  Number(n ?? 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
