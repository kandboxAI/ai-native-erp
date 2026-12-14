import { http } from "@/utils/http/index";

export type ApiResponse<T> = { code: number; message: string; data: T };
export type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type Decimalish = string | number;

export type CanteenOptions = {
  standard: Record<string, any>;
  auto_menu_rules: Array<{
    meal_type: "breakfast" | "lunch" | "dinner";
    slot_type: string;
    dish_count: number;
    default_selection_ratio: Decimalish;
    slot_label: string;
  }>;
  warehouses: Array<{
    warehouse_id: string;
    warehouse_name: string;
    org_id: string;
    label: string;
  }>;
  ingredients: Array<{
    profile_id: string;
    item_id: string;
    item_no: string;
    item_name: string;
    unit_code: string;
    food_category: string;
    nutrition_complete: boolean;
    is_active: boolean;
  }>;
  material_items: Array<{
    item_id: string;
    item_no: string;
    item_name: string;
    unit_code: string;
    stock_unit_to_kg?: Decimalish | null;
    unit_price?: Decimalish | null;
  }>;
  recipe_options: Array<{
    id: string;
    recipe_name: string;
    meal_type: string;
    slot_type: string;
    target_group: string;
    nutrition_per_serving: Record<string, Decimalish>;
  }>;
  slot_labels: Record<string, string>;
};

export type IngredientProfile = {
  id: string;
  item_id: string;
  item_no: string;
  item_name: string;
  unit_code: string;
  food_category: string;
  edible_rate: Decimalish;
  loss_rate: Decimalish;
  purchase_rounding_jin: Decimalish;
  stock_unit_to_kg: Decimalish;
  manual_purchase_price?: Decimalish | null;
  energy_kcal?: Decimalish | null;
  protein_g?: Decimalish | null;
  fat_g?: Decimalish | null;
  carbohydrate_g?: Decimalish | null;
  calcium_mg?: Decimalish | null;
  iron_mg?: Decimalish | null;
  zinc_mg?: Decimalish | null;
  vitamin_a_ug?: Decimalish | null;
  vitamin_b1_mg?: Decimalish | null;
  vitamin_b2_mg?: Decimalish | null;
  vitamin_c_mg?: Decimalish | null;
  dietary_fiber_g?: Decimalish | null;
  nutrient_source?: string | null;
  is_nutrition_complete: boolean;
  is_active: boolean;
  updated_at?: string;
  remark?: string | null;
};

type IngredientNutrientEvidence = {
  source_url?: string | null;
  source_name: string;
  amount?: Decimalish | null;
  excerpt?: string | null;
};

export type IngredientAnalysisCandidate = {
  source_url?: string | null;
  nutrient_source?: string | null;
  source_description: string;
  source_description_zh?: string | null;
  basis: string;
  match_code: "matched" | "reference";
  warnings: string[];
  can_apply: boolean;
  can_apply_manually?: boolean;
  nutrients: Record<string, Decimalish>;
  additional_nutrients: Record<string, Decimalish>;
  nutrient_evidence: Record<string, IngredientNutrientEvidence>;
  nutrient_issues: Record<string, { reason: "range" | "conflict"; candidates: IngredientNutrientEvidence[] }>;
  source_confirmed?: boolean;
};

export type IngredientAnalysisJob = {
  id: string;
  item_id: string;
  item_no: string;
  item_name: string;
  unit_code: string;
  status_code: "pending" | "processing" | "review" | "failed" | "done" | "skipped";
  analysis_version?: string | null;
  stage?: "searching" | "checking" | "summarizing" | null;
  retry_at?: string | null;
  result: {
    food_category?: string | null;
    nutrient_source?: string | null;
    source_description?: string | null;
    source_description_zh?: string | null;
    source_url?: string | null;
    match_reason?: string | null;
    source_confirmed?: boolean;
    candidates?: IngredientAnalysisCandidate[];
    stock_unit_to_kg?: Decimalish | null;
    edible_rate?: Decimalish | null;
    nutrients?: Record<string, Decimalish>;
    nutrient_evidence?: Record<string, IngredientNutrientEvidence>;
    nutrient_issues?: Record<string, { reason: "range" | "conflict"; candidates: IngredientNutrientEvidence[] }>;
    search_diagnostics?: string[];
    message?: string;
  };
};

export type RecipeIngredient = {
  id?: string;
  item_id: string;
  item_name?: string;
  item_no?: string;
  net_quantity_g: Decimalish;
  is_seasoning: boolean;
  sort_no: number;
  profile?: Record<string, any>;
};

export type Recipe = {
  id: string;
  recipe_name: string;
  meal_type: string;
  slot_type: string;
  target_group: string;
  cooking_method?: string | null;
  formula_source: string;
  is_formula_confirmed: boolean;
  is_active: boolean;
  sort_no: number;
  remark?: string | null;
  ingredients: RecipeIngredient[];
  nutrition_per_serving: Record<string, Decimalish>;
  missing_nutrition_items: string[];
};

export type ProcurementExecutionStatus =
  | "not_started"
  | "purchasing"
  | "partially_received"
  | "voided"
  | "completed"
  | "reversed";

export type PlanSummary = {
  id: string;
  source_plan_id?: string | null;
  plan_no: string;
  plan_name: string;
  start_date: string;
  end_date: string;
  status_code: string;
  procurement_execution_status_code: ProcurementExecutionStatus;
  budget_amount: Decimalish;
  estimated_amount: Decimalish;
  budget_remaining: Decimalish;
  student_count: number;
  staff_count: number;
  nutrition_passed: boolean;
  procurement_line_count: number;
  created_at: string;
};

export type ProcurementLine = {
  item_id: string;
  item_no: string;
  item_name: string;
  food_category: string;
  unit_code: string;
  stock_unit_to_kg: Decimalish;
  is_whole_package_purchase?: boolean;
  unit_price_per_stock_unit?: Decimalish | null;
  net_requirement_kg: Decimalish;
  gross_requirement_kg: Decimalish;
  gross_requirement_jin: Decimalish;
  available_stock_kg: Decimalish;
  in_transit_kg: Decimalish;
  suggested_purchase_kg: Decimalish;
  suggested_purchase_jin: Decimalish;
  planned_purchase_kg: Decimalish;
  planned_purchase_jin: Decimalish;
  actual_purchase_kg?: Decimalish | null;
  actual_purchase_jin?: Decimalish | null;
  inbound_kg: Decimalish;
  inbound_jin: Decimalish;
  unit_price_per_kg: Decimalish;
  price_source: string;
  estimated_amount: Decimalish;
  supplier_id?: string | null;
  remark?: string | null;
};

export type PlanDetail = PlanSummary & {
  daily_plans?: PlanSummary[];
  org_id: string;
  warehouse_id?: string | null;
  standard_code: string;
  standard_age_group: string;
  default_student_male_count: number;
  default_student_female_count: number;
  default_staff_count: number;
  menu_snapshot: any[];
  procurement_snapshot: ProcurementLine[];
  nutrition_snapshot: Record<string, any>;
  generation_config: Record<string, any>;
  inbound_order_ids: string[];
  confirmed_at?: string | null;
  remark?: string | null;
};

export type DailyProcurementForecast = {
  date: string;
  estimated_amount: Decimalish;
  lines: ProcurementLine[];
};

export const getCanteenOptions = (view: "plans" | "recipes" | "ingredients" = "plans") =>
  http.request<ApiResponse<CanteenOptions>>(
    "get",
    view === "recipes" ? "/api/canteen/recipe/options"
      : view === "ingredients" ? "/api/canteen/ingredient/options"
        : "/api/canteen/procurement/options"
  );

export const listIngredientProfiles = (params: Record<string, any>) =>
  http.request<ApiResponse<PageResult<IngredientProfile>>>(
    "get",
    "/api/canteen/ingredient/list",
    { params }
  );

export type IngredientAnalysisEntry = IngredientAnalysisJob | (
  Omit<IngredientAnalysisJob, "id" | "status_code"> & { id: null; status_code: "not_started" }
);

export const listIngredientAnalysisJobs = (params: { page: number; page_size: number }) =>
  http.request<ApiResponse<PageResult<IngredientAnalysisEntry>>>("get", "/api/canteen/ingredient/analysis-jobs", { params });

export const getIngredientAnalysisProgress = (ids: string[]) => {
  const params = new URLSearchParams();
  for (const id of ids) params.append("job_ids", id);
  return http.request<ApiResponse<IngredientAnalysisJob[]>>("get", `/api/canteen/ingredient/analysis-jobs/progress?${params}`);
};

export const getIngredientAnalysis = (itemId: string, profileId?: string) =>
  http.request<ApiResponse<IngredientAnalysisJob | null>>("get", `/api/canteen/ingredient/analysis/${itemId}`, {
    params: { profile_id: profileId }
  });

export const submitIngredientAnalysis = (
  itemId: string, profileId: string | undefined, data: { source_url?: string; label_text?: string; review_all?: boolean }
) =>
  http.request<ApiResponse<IngredientAnalysisJob>>("post", `/api/canteen/ingredient/analysis/${itemId}`, {
    params: { profile_id: profileId }, data
  });

export const saveIngredientProfile = (data: Record<string, any>, id?: string) =>
  http.request<ApiResponse<IngredientProfile>>(
    id ? "put" : "post",
    id ? `/api/canteen/ingredient/${id}` : "/api/canteen/ingredient",
    { data }
  );

export const deleteIngredientProfile = (id: string) =>
  http.request<ApiResponse<{ deleted: boolean }>>("delete", `/api/canteen/ingredient/${id}`);

export const listRecipes = (params: Record<string, any>) =>
  http.request<ApiResponse<PageResult<Recipe>>>(
    "get",
    "/api/canteen/recipe/list",
    { params }
  );

export const saveRecipe = (data: Record<string, any>, id?: string) =>
  http.request<ApiResponse<Recipe>>(
    id ? "put" : "post",
    id ? `/api/canteen/recipe/${id}` : "/api/canteen/recipe",
    { data }
  );

export const batchConfirmRecipes = (recipe_ids: string[]) =>
  http.request<
    ApiResponse<{
      selected_count: number;
      confirmed_count: number;
      already_confirmed_count: number;
    }>
  >("post", "/api/canteen/recipe/batch/confirm", {
    data: { recipe_ids }
  });

export const deleteRecipe = (id: string) =>
  http.request<ApiResponse<{ deleted: boolean }>>(
    "delete",
    `/api/canteen/recipe/${id}`
  );

export const listPlans = (params: Record<string, any>) =>
  http.request<ApiResponse<PageResult<PlanSummary>>>(
    "get",
    "/api/canteen/plan/list",
    { params }
  );

export const getPlan = (id: string) =>
  http.request<ApiResponse<PlanDetail>>("get", `/api/canteen/plan/${id}`);

export type DailyMealHeadcount = {
  date: string;
  meal_type: "breakfast" | "lunch" | "dinner";
  student_male_count: number;
  student_female_count: number;
  staff_count: number;
};

export const generateDailyProcurement = (id: string, data: {
  purchase_date: string;
  budget_amount: number;
  headcounts: DailyMealHeadcount[];
  replace_draft: boolean;
}) => http.request<ApiResponse<PlanDetail>>("post", `/api/canteen/plan/${id}/daily-procurement`, { data });

export const generatePlan = (data: Record<string, any>) =>
  http.request<ApiResponse<PlanDetail>>("post", "/api/canteen/plan/generate", {
    data,
    timeout: 120000
  });

export const updatePlanProcurement = (
  id: string,
  lines: Record<string, any>[]
) =>
  http.request<ApiResponse<PlanDetail>>(
    "put",
    `/api/canteen/plan/${id}/procurement`,
    { data: { lines } }
  );

export type PlanMenuRowWrite = {
  date: string;
  meal_type: string;
  audience: "student" | "staff" | "both";
  slot_type: string;
  recipe_id: string;
  selection_ratio: number;
  portion_factor?: number;
};

export const updatePlanMenu = (id: string, rows: PlanMenuRowWrite[]) =>
  http.request<ApiResponse<PlanDetail>>("put", `/api/canteen/plan/${id}/menu`, {
    data: { rows },
    timeout: 120000
  });

export type NutritionOptimizeResult = {
  preview_token?: string;
  applied: boolean;
  can_apply: boolean;
  message: string;
  summary: {
    target_date_count: number;
    before_passed_count: number;
    after_passed_count: number;
    before_estimated_amount: Decimalish;
    after_estimated_amount: Decimalish;
    budget_remaining: Decimalish;
    algorithm_version?: string;
    move_count?: number;
  };
  changes: Array<{
    date: string;
    meal_type: string;
    slot_type: string;
    before_recipe_name: string;
    after_recipe_name: string;
    before_selection_ratio: Decimalish;
    after_selection_ratio: Decimalish;
    before_portion_factor?: Decimalish;
    after_portion_factor?: Decimalish;
  }>;
  remaining_issues: Array<{
    date: string;
    items: string[];
    status?: "no_alternative" | "best_effort" | "passed";
    reason?: string;
    before_failed_count?: number | null;
    after_failed_count?: number | null;
    alternative_recipe_count?: number | null;
  }>;
  plan?: PlanDetail | null;
};

export const optimizePlanNutrition = (
  id: string,
  dates: string[] = [],
  apply = false,
  preview_token?: string
) =>
  http.request<ApiResponse<NutritionOptimizeResult>>(
    "post",
    `/api/canteen/plan/${id}/nutrition-optimize`,
    { data: { dates, apply, preview_token }, timeout: 120000 }
  );

export type PlanningTask<T> = {
  id: string;
  status_code: "queued" | "running" | "completed" | "failed";
  progress: number;
  message: string;
  result: T | null;
  error_code?: string | null;
  failure_stage?: string | null;
};

export const startGeneratePlan = (data: Record<string, any>, requestId?: string) =>
  http.request<ApiResponse<PlanningTask<PlanDetail>>>("post", "/api/canteen/plan/generate-task", {
    data,
    timeout: 120000,
    headers: requestId ? { "X-Canteen-Task-Id": requestId } : undefined
  });

export const startNutritionOptimization = (id: string, dates: string[], requestId?: string) =>
  http.request<ApiResponse<PlanningTask<NutritionOptimizeResult>>>("post", `/api/canteen/plan/${id}/nutrition-optimize-task`, {
    data: { dates, apply: false },
    timeout: 120000,
    headers: requestId ? { "X-Canteen-Task-Id": requestId } : undefined
  });

export const getPlanningTask = <T>(id: string) =>
  http.request<ApiResponse<PlanningTask<T>>>("get", `/api/canteen/plan/tasks/${id}`, { timeout: 30000 });

export type PlanStatusTransition = "confirmed" | "draft";

export const changePlanStatus = (
  id: string,
  status_code: PlanStatusTransition
) =>
  http.request<ApiResponse<PlanDetail>>(
    "post",
    `/api/canteen/plan/${id}/status`,
    { data: { status_code } }
  );

export const cancelPlan = (id: string) =>
  http.request<ApiResponse<PlanDetail>>(
    "post",
    `/api/canteen/plan/${id}/cancel`
  );

export const deletePlan = (id: string) =>
  http.request<ApiResponse<{ deleted: boolean }>>(
    "delete",
    `/api/canteen/plan/${id}`
  );

export const createPlanInbound = (id: string, data: Record<string, any>) =>
  http.request<ApiResponse<Record<string, any>>>(
    "post",
    `/api/canteen/plan/${id}/inbound`,
    { data }
  );

export const importMenuPreview = (file: File) => {
  const form = new FormData();
  form.append("file", file);
  return http.request<
    ApiResponse<{
      rows: Record<string, any>[];
      errors: Array<{ row: number; message: string }>;
      row_count: number;
      failed_count: number;
    }>
  >("post", "/api/canteen/menu-import/preview", {
    data: form,
    timeout: 120000,
    transformRequest: [
      (data: unknown, headers: Record<string, unknown>) => {
        delete headers["Content-Type"];
        return data;
      }
    ]
  });
};

export const downloadMenuTemplate = () =>
  http.request<Blob>("get", "/api/canteen/menu-import/template", {
    responseType: "blob"
  });

export const exportPlan = (id: string) =>
  http.request<Blob>("get", `/api/canteen/plan/${id}/export`, {
    responseType: "blob"
  });

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function toNumber(value: Decimalish | null | undefined) {
  const number = Number(value ?? 0);
  return Number.isFinite(number) ? number : 0;
}

export function formatMoney(value: Decimalish | null | undefined) {
  return `¥${toNumber(value).toFixed(2)}`;
}

export function formatNumber(value: Decimalish | null | undefined, digits = 2) {
  return toNumber(value)
    .toFixed(digits)
    .replace(/\.0+$|(?<=\.[0-9]*?)0+$/g, "");
}
