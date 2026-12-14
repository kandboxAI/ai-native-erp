import { http } from "@/utils/http";
import type { FileItem } from "@/api/systemFile";

type ApiResponse<T> = { code: number; message: string; data: T };
export type LeadershipMealType = "lunch" | "dinner";
export type LeadershipMealRecord = {
  id: string;
  service_date: string;
  meal_type_code: LeadershipMealType;
  meal_type_label: string;
  leader_names: string;
  leaders: { user_id: string; user_name_snapshot: string }[];
  menu_plan_id: string | null;
  food_names_snapshot: string | null;
  foods: { recipe_id: string | null; food_name_snapshot: string }[];
  dining_summary: string;
  issues: string | null;
  reporter_name: string;
  submitted_at: string;
  photos: FileItem[];
};
export type LeadershipMealFilter = {
  date_from?: string;
  date_to?: string;
  meal_type_code?: LeadershipMealType;
  keyword?: string;
};
export type LeadershipMealList = {
  items: LeadershipMealRecord[];
  total: number;
  page: number;
  page_size: number;
  view_all: boolean;
};

export const getLeadershipMealRecords = (
  params: LeadershipMealFilter & { page: number; page_size: number },
) =>
  http.request<ApiResponse<LeadershipMealList>>(
    "get",
    "/api/leadership-meals/records",
    { params },
  );

export const getLeadershipMealRecord = (id: string) =>
  http.request<ApiResponse<LeadershipMealRecord>>(
    "get",
    `/api/leadership-meals/records/${encodeURIComponent(id)}`,
  );

export const exportLeadershipMealRecords = (params: LeadershipMealFilter) =>
  http.request<Blob>("get", "/api/leadership-meals/records/export", {
    params,
    responseType: "blob",
    timeout: 120000,
  });
