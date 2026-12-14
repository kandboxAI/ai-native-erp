import { http } from "@/utils/http";

import type {
  CollectionBatch,
  CollectionOptions,
  CollectionReminderRequest,
  CollectionReminderResult,
} from "@plugins/edu/web/src/api/eduFeeCollectionTypes";
export type { CollectionBatch, CollectionOptions };
type Response<T> = { code: number; message: string; data: T };
const base = "/api/education/fee/collections";
export const collectionApi = {
  list: (params: object) =>
    http.request<Response<{ items: CollectionBatch[]; total: number }>>(
      "get",
      base,
      { params },
    ),
  options: (params: object = {}) =>
    http.request<Response<CollectionOptions>>("get", `${base}/options`, {
      params,
    }),
  detail: (id: string) =>
    http.request<Response<CollectionBatch>>("get", `${base}/${id}`),
  remind: (data: CollectionReminderRequest) =>
    http.request<Response<CollectionReminderResult>>("post", `${base}/remind`, { data }),
  submit: (id: string, data: object) =>
    http.request<Response<CollectionBatch>>(
      id ? "put" : "post",
      id ? `${base}/${id}/submit` : `${base}/submit`,
      { data },
    ),
  action: (id: string, action: "return" | "post", data: object) =>
    http.request<Response<unknown>>("post", `${base}/${id}/${action}`, {
      data,
    }),
};
