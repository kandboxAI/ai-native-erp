import { http } from "@/utils/http";
type Result<T> = { code: number; message: string; data: T };
export type LedgerRow = Record<string, any>;
const base = "/api/education/fee-ledger";
export const ledgerGet = <T = any>(
  path: string,
  params?: Record<string, unknown>,
) => http.request<Result<T>>("get", base + path, { params });
export const ledgerSave = (data: LedgerRow) =>
  http.request<Result<any>>("post", base + "/bills", { data });
export const ledgerDelete = (row: LedgerRow) =>
  http.request<Result<any>>("delete", base + "/bills/" + row.id, {
    params: { version_no: row.version_no },
  });
export const ledgerWithdraw = (id: string) =>
  http.request<Result<any>>("post", `${base}/batches/${id}/withdraw`);
export function ledgerUpload(
  file: File,
  preview: boolean,
  kind: string,
  term: string,
  cutoff: string,
) {
  const data = new FormData();
  data.append("file", file);
  data.append("kind", kind);
  if (kind === "bill") {
    data.append("term_id", term);
    data.append("cutoff_date", cutoff);
  }

  return http.request<Result<any>>(
    "post",
    base + (preview ? "/preview" : "/import"),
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
export async function ledgerTemplate(kind: string) {
  const blob = await http.request<Blob>("get", base + "/template/" + kind, {
    responseType: "blob",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = {
    bill: "学期学费账单模板.xlsx",
    cash: "现金缴费记录模板.xlsx",
    finance: "财务系统清单模板.xlsx",
  }[kind];
  link.click();
  URL.revokeObjectURL(url);
}
export const money = (n: unknown) =>
  Number(n ?? 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

export const ledgerSaveReceipt = (data: LedgerRow) =>
  http.request<Result<any>>("post", base + "/receipts", { data });
export const ledgerDeleteReceipt = (row: LedgerRow) =>
  http.request<Result<any>>("delete", base + "/receipts/" + row.id, {
    params: { version_no: row.version_no },
  });
