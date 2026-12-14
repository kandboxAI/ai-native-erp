import { requestApi } from "@/api/client";

export type CanteenSurveyListItem = {
  id: string; title: string; service_date: string; meal_type_label: string; meal_standard: number;
  status_code: string; status_label: string; dish_count: number; submitted: boolean; submitted_at?: string;
};
export type DishRating = { overall_rating: number; saltiness_code?: "light"|"suitable"|"salty"|null; oiliness_code?: "light"|"suitable"|"oily"|null; temperature_rating?: number|null; portion_rating?: number|null; appearance_rating?: number|null; wish_repeat?: boolean|null; comment?: string };
export type CanteenSurveyDetail = CanteenSurveyListItem & { start_at: string; end_at: string; overall_rating?: number|null; comment?: string; dishes: Array<{ id:string; dish_id:string; dish_no:string; dish_name:string; category_code:string; rating?:DishRating }> };

export const getTasteSurveys = () => requestApi<{list:CanteenSurveyListItem[]}>({ path:"/api/canteen/mobile/list" });
export const getTasteSurvey = (ref:string) => requestApi<CanteenSurveyDetail>({ path:`/api/canteen/mobile/${encodeURIComponent(ref)}` });
export const submitTasteSurvey = (ref:string, data:{overall_rating?:number|null;comment?:string;ratings:Array<DishRating & {survey_dish_id:string}>}) => requestApi<{survey_id:string;submitted_at:string;updated:boolean}>({ path:`/api/canteen/mobile/${encodeURIComponent(ref)}/submit`, method:"POST", data });
