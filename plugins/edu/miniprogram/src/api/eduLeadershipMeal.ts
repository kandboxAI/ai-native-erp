import { requestApi } from "@/api/client";
import { fileUrl, uploadPhoto } from "@plugins/edu/miniprogram/src/api/eduFile";

export type LeadershipMealType = "lunch" | "dinner";

export interface LeadershipMealLeaderOption {
  user_id: string;
  display_name: string;
  department_name: string | null;
}

export interface LeadershipMealLeader {
  user_id: string;
  user_name_snapshot: string;
}

export const getLeadershipMealLeaders = (keyword = "") =>
  requestApi<{ items: LeadershipMealLeaderOption[]; has_more: boolean }>({
    path: `/api/leadership-meals/leaders?keyword=${encodeURIComponent(keyword)}`,
  });

export interface LeadershipMealFoodOption {
  recipe_id: string;
  food_name: string;
}

export interface LeadershipMealFoodOptions {
  menu_plan_id: string | null;
  can_manual: boolean;
  items: LeadershipMealFoodOption[];
}

export const getLeadershipMealFoods = (serviceDate: string, mealType: LeadershipMealType) =>
  requestApi<LeadershipMealFoodOptions>({
    path: `/api/leadership-meals/foods?service_date=${encodeURIComponent(serviceDate)}&meal_type_code=${encodeURIComponent(mealType)}`,
  });

export interface LeadershipMealPhoto {
  id: string;
  file_name: string;
  content_type: string;
  file_size: number;
  url: string;
}

export interface LeadershipMealRecord {
  id: string;
  service_date: string;
  meal_type_code: LeadershipMealType;
  meal_type_label: string;
  leader_names: string;
  leaders: LeadershipMealLeader[];
  menu_plan_id: string | null;
  food_names_snapshot: string | null;
  foods: { recipe_id: string | null; food_name_snapshot: string }[];
  dining_summary: string;
  issues?: string;
  reporter_name: string;
  submitted_at: string;
  photos: LeadershipMealPhoto[];
  can_delete: boolean;
}

export interface LeadershipMealListResult {
  items: LeadershipMealRecord[];
  total: number;
  page: number;
  page_size: number;
  view_all: boolean;
  can_delete: boolean;
}

export interface LeadershipMealTodayStatus {
  date: string;
  lunch_submitted: boolean;
  dinner_submitted: boolean;
}

export function getLeadershipMealRecords(params?: {
  serviceDate?: string;
  mealType?: LeadershipMealType;
}) {
  const query = ["page=1", "page_size=100"];
  if (params?.serviceDate)
    query.push(`service_date=${encodeURIComponent(params.serviceDate)}`);
  if (params?.mealType)
    query.push(`meal_type_code=${encodeURIComponent(params.mealType)}`);
  return requestApi<LeadershipMealListResult>({
    path: `/api/leadership-meals/records?${query.join("&")}`,
  });
}

export const getLeadershipMealTodayStatus = () =>
  requestApi<LeadershipMealTodayStatus>({
    path: "/api/leadership-meals/records/today-status",
  });

export const getLeadershipMealRecord = (id: string) =>
  requestApi<LeadershipMealRecord>({
    path: `/api/leadership-meals/records/${encodeURIComponent(id)}`,
  });

export const createLeadershipMealRecord = (data: {
  service_date: string;
  meal_type_code: LeadershipMealType;
  leader_user_ids: string[];
  menu_plan_id?: string;
  recipe_ids: string[];
  manual_food_names: string[];
  dining_summary: string;
  issues?: string;
  photo_ids: string[];
}) =>
  requestApi<LeadershipMealRecord>({
    path: "/api/leadership-meals/records",
    method: "POST",
    data,
  });

export const deleteLeadershipMealRecord = (id: string) =>
  requestApi<{ id: string }>({
    path: `/api/leadership-meals/records/${encodeURIComponent(id)}`,
    method: "DELETE",
  });

/** 上传一张就餐照片，返回文件 ID。 */
export const uploadLeadershipMealPhoto = (filePath: string) =>
  uploadPhoto(filePath, "leadership_meal_photo");

/** 照片的临时签名地址（记录详情已带 photos）。 */
export const leadershipMealPhotoUrl = (photo: LeadershipMealPhoto) =>
  fileUrl(photo.url);
