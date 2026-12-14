import { requestApi } from "@/api/client";
import type {
  CollectionBatch,
  CollectionOptions,
  CollectionReminderRequest,
  CollectionReminderResult,
} from "@plugins/edu/web/src/api/eduFeeCollectionTypes";
export type { CollectionBatch, CollectionOptions };
const base = "/api/education/fee/collections";
export const collections = {
  list: (page = 1, status_code?: string) =>
    requestApi<{ items: CollectionBatch[]; total: number }>({
      path: base,
      data: { page, page_size: 20, status_code },
    }),
  options: (
    data: {
      class_id?: string;
      write?: boolean;
      fee_item_id?: string;
      period_key?: string;
      issue_key?: string;
    } = {},
  ) => requestApi<CollectionOptions>({ path: `${base}/options`, data }),
  detail: (id: string) =>
    requestApi<CollectionBatch>({ path: `${base}/${id}` }),
  remind: (data: CollectionReminderRequest) =>
    requestApi<CollectionReminderResult>({ path: `${base}/remind`, method: "POST", data }),
  submit: (id: string, data: Record<string, unknown>) =>
    requestApi<CollectionBatch>({
      path: id ? `${base}/${id}/submit` : `${base}/submit`,
      method: id ? "PUT" : "POST",
      data,
    }),
  action: (id: string, action: "return" | "post", data: Record<string, unknown>) =>
    requestApi({ path: `${base}/${id}/${action}`, method: "POST", data }),
};
