import { http } from "@/utils/http/index";

export type ArchiveKind = "recipe" | "ingredient";
export type ArchivePreview = {
  changes: Array<{
    sheet: string;
    row: number;
    name: string;
    action: string;
    formula_status: string;
    formula_line_count?: number | null;
  }>;
  errors: Array<{ sheet: string; row: number; message: string }>;
  created: number;
  updated: number;
  token: string;
};

export const archiveDownload = (
  kind: ArchiveKind,
  action: "template" | "export",
  params: Record<string, unknown>
) =>
  http.request<Blob>("get", `/api/canteen/${kind}/archive/${action}`, {
    params,
    responseType: "blob",
    timeout: 120000
  });

export function archiveUpload(
  kind: ArchiveKind,
  action: "preview",
  file: File
): Promise<{ data: ArchivePreview }>;
export function archiveUpload(
  kind: ArchiveKind,
  action: "confirm",
  file: File,
  token: string
): Promise<{ data: { created: number; updated: number } }>;
export function archiveUpload(
  kind: ArchiveKind,
  action: "preview" | "confirm",
  file: File,
  token?: string
) {
  const data = new FormData();
  data.append("file", file);
  if (token) data.append("token", token);
  return http.request("post", `/api/canteen/${kind}/archive/${action}`, {
    data,
    timeout: 120000,
    transformRequest: [
      (body: unknown, headers: Record<string, unknown>) => {
        delete headers["Content-Type"];
        return body;
      }
    ]
  });
}
