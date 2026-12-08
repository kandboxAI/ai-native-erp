import { http } from "@/utils/http/index";

export type DailyEntity =
  | "orgUnit"
  | "department"
  | "major"
  | "schoolClass"
  | "account"
  | "role"
  | "attendance"
  | "leaveRequest"
  | "dormRoom"
  | "dormResident"
  | "dormInspection"
  | "notice"
  | "classAffair"
  | "studentProfile";

export type DailyPageResult<T = Record<string, any>> = {
  success: boolean;
  data: {
    list: T[];
    total: number;
    page: number;
    pageSize: number;
  };
};

export type DailyDataResult<T = any> = {
  success: boolean;
  code?: number;
  data: T;
  message?: string;
};

async function withRetry<T>(request: () => Promise<T>, retries = 2) {
  let lastError: unknown;

  for (let attempt = 0; attempt <= retries; attempt += 1) {
    try {
      return await request();
    } catch (error) {
      lastError = error;
      if (attempt < retries) {
        await new Promise(resolve => setTimeout(resolve, 250 * (attempt + 1)));
      }
    }
  }

  throw lastError;
}

export const getDailyList = (data: Record<string, any>) =>
  withRetry(() =>
    http.request<DailyPageResult>("post", "/daily/list", { data })
  );

export const saveDailyRow = (data: Record<string, any>) =>
  http.request<DailyDataResult>("post", "/daily/save", { data });

export const deleteDailyRow = (data: { entity: DailyEntity; name: string }) =>
  http.request<DailyDataResult>("post", "/daily/delete", { data });

export const getDailyOptions = () =>
  withRetry(() =>
    http.request<DailyDataResult<Record<string, any[]>>>(
      "get",
      "/daily/options"
    )
  );

export const executeDailyAction = (data: Record<string, any>) =>
  http.request<DailyDataResult>("post", "/daily/action", { data });

export const batchApproveDailyLeave = (data: {
  names: string[];
  note?: string;
  operator?: string;
  operator_role?: string;
}) =>
  http.request<
    DailyDataResult<{
      batch_id: string;
      total: number;
      approved: number;
      failed: number;
      failures: { name: string; message: string }[];
    }>
  >("post", "/daily/leave/batch-approve", { data });

export const getDailyDashboard = () =>
  withRetry(() =>
    http.request<DailyDataResult>("get", "/daily/dashboard-data")
  );

export const getDailyReport = (params: Record<string, any> = {}) =>
  withRetry(() =>
    http.request<DailyDataResult>("get", "/daily/report", { params })
  );
