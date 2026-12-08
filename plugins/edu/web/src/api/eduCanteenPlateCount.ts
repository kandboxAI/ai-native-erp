import { http } from "@/utils/http";

export interface PlateCountFilter {
  date_from?: string;
  date_to?: string;
}
export interface PlateCountDailyRow {
  id: string;
  org_id: string;
  org_name: string;
  service_date: string;
  breakfast_count: number | null;
  lunch_count: number | null;
  dinner_count: number | null;
  total_count: number;
  reported_meals: number;
  is_archived: boolean;
}
export const getPlateCountReport = (params: PlateCountFilter & { page: number; page_size: number }) =>
  http.request<{ code: number; message: string; data: { items: PlateCountDailyRow[]; total: number } }>(
    "get", "/api/canteen/plate-counts/report", { params },
  );

export const exportPlateCountReport = (params: PlateCountFilter) =>
  http.request<Blob>("get", "/api/canteen/plate-counts/export", { params, responseType: "blob" });
