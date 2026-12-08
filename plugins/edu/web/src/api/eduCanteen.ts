import { http } from "@/utils/http/index";

export type DataResult<T = any> = { code: number; message: string; data: T };
export type PageResult<T> = DataResult<{
  list: T[];
  total: number;
  page: number;
  page_size: number;
}>;

export type Dish = {
  id: string;
  org_id: string;
  dish_no: string;
  dish_name: string;
  category_code: string;
  category_label: string;
  description?: string;
  is_active: boolean;
  created_at?: string;
  recipe_id?: string;
  meal_type?: "breakfast" | "lunch" | "dinner" | "lunch_dinner" | "all" | null;
  source_code: "recipe" | "manual";
  source_label: string;
};

export type SurveyMenuOptions = {
  source_code: "official" | "draft" | "none" | "ambiguous";
  message: string;
  plan?: {
    id: string;
    plan_no: string;
    plan_name: string;
    status_code: string;
  };
  dishes: Dish[];
  dish_ids: string[];
  auto_apply: boolean;
};

export type Survey = {
  id: string;
  org_id: string;
  title: string;
  service_date: string;
  meal_type_code: string;
  meal_type_label: string;
  meal_standard: number;
  start_at: string;
  start_at_value: string;
  end_at: string;
  end_at_value: string;
  status_code: string;
  status_label: string;
  dish_count: number;
  submission_count: number;
  qr_content: string;
  dishes?: any[];
  overall_average?: number | null;
  comments?: string[];
};

export type CanteenOption = {
  value: string;
  label: string;
};

export type CanteenOptions = {
  dishes: Dish[];
  organizations: CanteenOption[];
  default_org_id?: string | null;
  meal_types: Array<CanteenOption & { default_standard: number }>;
  categories: CanteenOption[];
};

export type SurveyRespondent = {
  submission_id: string;
  student_name: string;
  student_no: string;
  class_name: string;
  grade_level?: number;
  overall_rating: number | null;
  comment?: string;
  submitted_at: string;
  rated_dish_count: number;
  dish_ratings: Array<{
    dish_name: string;
    overall_rating: number;
    saltiness_code: string | null;
    oiliness_code: string | null;
    temperature_rating: number | null;
    portion_rating: number | null;
    appearance_rating: number | null;
    wish_repeat: boolean | null;
    comment?: string;
  }>;
};

export const getCanteenOptions = () =>
  http.request<DataResult<CanteenOptions>>("get", "/api/canteen/options");
export const getDishes = (data: Record<string, any>) =>
  http.request<PageResult<Dish>>("post", "/api/canteen/dishes/list", { data });
export const syncRecipeDishes = (orgId: string) =>
  http.request<
    DataResult<{
      created_count: number;
      updated_count: number;
      disabled_count: number;
      total_count: number;
    }>
  >("post", "/api/canteen/dishes/sync", { data: { org_id: orgId } });
export const createDish = (data: Record<string, any>) =>
  http.request<DataResult<Dish>>("post", "/api/canteen/dishes", { data });
export const updateDish = (id: string, data: Record<string, any>) =>
  http.request<DataResult<Dish>>("put", `/api/canteen/dishes/${id}`, { data });
export const deleteDish = (id: string) =>
  http.request<DataResult>("delete", `/api/canteen/dishes/${id}`);

export const getCanteenSurveys = (data: Record<string, any>) =>
  http.request<PageResult<Survey>>("post", "/api/canteen/surveys/list", {
    data
  });
export const getSurveyMenuOptions = (params: {
  service_date: string;
  meal_type_code: string;
  org_id: string;
}) =>
  http.request<DataResult<SurveyMenuOptions>>(
    "post",
    "/api/canteen/surveys/menu-options",
    { data: params }
  );
export const getCanteenSurvey = (id: string) =>
  http.request<DataResult<Survey>>("get", `/api/canteen/surveys/${id}`);
export const getCanteenSurveyRespondents = (id: string) =>
  http.request<DataResult<{ list: SurveyRespondent[]; total: number }>>(
    "get",
    `/api/canteen/surveys/${id}/respondents`
  );
export const createCanteenSurvey = (data: Record<string, any>) =>
  http.request<DataResult<Survey>>("post", "/api/canteen/surveys", { data });
export const updateCanteenSurvey = (id: string, data: Record<string, any>) =>
  http.request<DataResult<Survey>>("put", `/api/canteen/surveys/${id}`, {
    data
  });
export const deleteCanteenSurvey = (id: string) =>
  http.request<DataResult>("delete", `/api/canteen/surveys/${id}`);
export const publishCanteenSurvey = (id: string) =>
  http.request<DataResult<Survey>>(
    "post",
    `/api/canteen/surveys/${id}/publish`
  );
export const closeCanteenSurvey = (id: string) =>
  http.request<DataResult<Survey>>("post", `/api/canteen/surveys/${id}/close`);

export const downloadSalesTemplate = () =>
  http.request<Blob>("get", "/api/canteen/sales/template", {
    responseType: "blob"
  });
export const importCanteenSales = (file: File) => {
  const data = new FormData();
  data.append("file", file);
  return http.request<DataResult>("post", "/api/canteen/sales/import", {
    data,
    headers: { "Content-Type": "multipart/form-data" }
  });
};
export const getCanteenSales = (params: Record<string, any>) =>
  http.request<DataResult<{ list: any[] }>>("get", "/api/canteen/sales", {
    params
  });
export type CanteenAnalyticsQuery = {
  month?: string;
  date_from?: string;
  date_to?: string;
  meal_type_code?: string;
  dish_id?: string;
  group_by?: string;
};
export type CanteenMealSummary = {
  meal_type_code: string;
  meal_type_label: string;
  survey_count: number;
  response_count: number;
  rated_response_count: number;
  overall_rating: number | null;
  positive_rate: number | null;
};
export type CanteenAnalytics = {
  period: { month: string | null; date_from: string | null; date_to: string | null };
  summary: Record<string, number | null>;
  meals: CanteenMealSummary[];
  dishes: any[];
  trend: any[];
  keywords: any[];
  comments: string[];
  groups: any[];
};
export const getCanteenAnalytics = (params: CanteenAnalyticsQuery) =>
  http.request<DataResult<CanteenAnalytics>>("get", "/api/canteen/analytics", { params });
export const exportCanteenAnalytics = (params: CanteenAnalyticsQuery) =>
  http.request<Blob>("get", "/api/canteen/analytics/export", {
    params,
    responseType: "blob"
  });
