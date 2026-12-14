import { requestApi } from "@/api/client";

export type PlateMeal = "breakfast" | "lunch" | "dinner";
export interface PlateCountRecord {
  id: string;
  service_date: string;
  meal_type_code: PlateMeal;
  plate_count: number;
  revision: number;
  updated_at: string;
}
export interface PlateCountDay {
  service_date: string;
  org_id: string;
  records: PlateCountRecord[];
  total_count: number;
  reported_meals: number;
  is_archived: boolean;
  is_editable: boolean;
}
export interface PlateCountMonth {
  month: string;
  total_count: number;
  days: Array<{
    service_date: string;
    total_count: number;
    meals: Partial<Record<PlateMeal, number>>;
  }>;
}

export const getPlateCountDay = (service_date: string) =>
  requestApi<PlateCountDay>({ path: "/api/canteen/plate-counts/day", data: { service_date } });

export const getPlateCountMonth = (month: string) =>
  requestApi<PlateCountMonth>({ path: "/api/canteen/plate-counts/month", data: { month } });

export const savePlateCount = (data: {
  service_date: string;
  meal_type_code: PlateMeal;
  plate_count: number;
  expected_revision: number;
}) => requestApi<PlateCountRecord>({ path: "/api/canteen/plate-counts", method: "PUT", data });
