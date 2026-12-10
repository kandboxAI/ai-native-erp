import { http } from "@/utils/http";

/**
 * multipart 上传配置：请求头里不能带 `Content-Type: application/json`。
 * 否则 axios 会把 FormData 序列化成 JSON（axios 1.x `defaults/index.js`），
 * 后端只会报「请填写必填字段：file」。
 */
const multipartConfig = {
  timeout: 0,
  transformRequest: [
    (data: unknown, headers: Record<string, unknown>) => {
      if (typeof FormData !== "undefined" && data instanceof FormData) {
        delete headers["Content-Type"];
      }
      return data;
    }
  ]
};

/**
 * 教师坐班（需求 10 / 批次 P1-3 · S-2/S-3）真实后端接口。
 *
 * - 后端：`backend/app/modules/education/duty_api.py`（`/api/education/duty/*`）；
 * - 坐班规则、门禁点位的 CRUD 走通用 `/api/education/list|save|delete`，
 *   实体已登记在 `realEducationEntities`（`dutyRule` / `accessPoint`）；
 * - 权限口径：
 *   - 读取（选项 / 看板 / 日汇总 / 预警 / 打卡流水）→ `education:duty:list`
 *   - 手工录入与批量导入（含作废打卡流水）→ `education:duty:import`
 *   - 重算日汇总 → `education:duty:recompute`
 *   - 预警处置与有效例外 → `education:duty:handle`
 * - **不做门禁厂商协议对接**：打卡数据只有「手工录入」与「模板批量导入」两个入口。
 */

export type DutyResult<T = any> = {
  success?: boolean;
  code?: number;
  message?: string;
  data: T;
};

/** 选项：教师 / 门禁点位 / 各类字典（方向、识别方式、结果、来源、状态、例外、预警类型等）。 */
export type DutyOptions = {
  organizations: Array<{ id: string; org_name: string }>;
  teachers: Array<{
    id: string;
    teacher_no: string;
    full_name: string;
    org_id: string;
  }>;
  points: Array<{
    id: string;
    point_no: string;
    point_name: string;
    point_type_code: string;
    area_name: string | null;
    is_active: boolean;
  }>;
  directions: Array<{ value: string; label: string }>;
  methods: Array<{ value: string; label: string }>;
  results: Array<{ value: string; label: string }>;
  sources: Array<{ value: string; label: string }>;
  duty_statuses: Array<{ value: string; label: string }>;
  exception_types: Array<{ value: string; label: string }>;
  warning_types: Array<{ value: string; label: string }>;
  warning_severities: Array<{ value: string; label: string }>;
  warning_statuses: Array<{ value: string; label: string }>;
};

/** 打卡流水行。 */
export type AccessEventRow = {
  id: string;
  teacher_id: string;
  teacher_no: string | null;
  teacher_name: string | null;
  department_name: string | null;
  point_id: string | null;
  point_name: string | null;
  occurred_at: string | null;
  direction_code: string;
  method_code: string;
  result_code: string;
  source_code: string;
  external_no: string | null;
  confidence: number | null;
  note: string | null;
};

/** 日汇总行。 */
export type DutyDailyRow = {
  id: string;
  teacher_id: string;
  org_id?: string;
  teacher_no: string | null;
  teacher_name: string | null;
  department_name: string | null;
  duty_date: string;
  status_code: string;
  first_in_at: string | null;
  last_out_at: string | null;
  leave_minutes: number;
  late_minutes: number;
  warning_count: number;
  exception_type_code: string | null;
};

/** 预警行。 */
export type DutyWarningRow = {
  id: string;
  warning_no: string;
  teacher_id: string;
  teacher_no: string | null;
  teacher_name: string | null;
  department_name: string | null;
  duty_date: string;
  warning_type_code: string;
  severity_code: string;
  triggered_at: string | null;
  duration_minutes: number;
  evidence: string | null;
  status_code: string;
  conclusion: string | null;
  handler_id: string | null;
  handler_name: string | null;
  handled_at: string | null;
  remark: string | null;
};

/** 月度统计行（看板）。 */
export type DutyMonthlyRow = {
  teacher_id: string;
  org_id?: string;
  teacher_no: string | null;
  teacher_name: string | null;
  department_name: string | null;
  month: string;
  required_days: number;
  normal_days: number;
  late_count: number;
  absent_count: number;
  temporary_leave_count: number;
  early_leave_count: number;
  exception_days: number;
  leave_minutes: number;
  attendance_rate: number;
  abnormal_count?: number;
};

/** 坐班看板：日汇总 + 月度统计 + 概览。 */
export type DutyDashboard = {
  is_teacher: boolean;
  month: string;
  daily: DutyDailyRow[];
  monthly: DutyMonthlyRow[];
  summary: {
    teachers: number;
    daily_records: number;
    warning_total: number;
    pending_warnings: number;
    absent_total: number;
    late_total: number;
    temporary_leave_total: number;
    early_leave_total: number;
  };
};

/** 分页列表通用返回。 */
export type DutyPage<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

/** 坐班教师行（分页接口返回）。 */
export type DutyTeacherRow = {
  id: string;
  teacher_no: string;
  full_name: string;
  org_id: string;
  department_id: string | null;
  department_name: string | null;
};

/** 教师分页返回：除分页数据外还带回**全部**部门选项（供部门筛选下拉用）。 */
export type DutyTeacherPage = DutyPage<DutyTeacherRow> & {
  departments: Array<{ id: string; name: string }>;
};

/** 选项：教师 / 点位 / 字典。 */
export const getDutyOptions = () =>
  http.request<DutyResult<DutyOptions>>("get", "/api/education/duty/options");

/**
 * 坐班教师**分页**清单。
 * 教师人数会超过后端单页上限 100，下拉与列表都走这里 + `keyword` 远程搜索，
 * 不要再用 `getEduList({ entity: "teacher" })` 一次拉全。
 */
export const listDutyTeachers = (params?: {
  keyword?: string;
  department_id?: string;
  page?: number;
  page_size?: number;
}) =>
  http.request<DutyResult<DutyTeacherPage>>(
    "get",
    "/api/education/duty/teachers",
    { params }
  );

/** 坐班看板（日汇总 + 月度统计 + 概览）。 */
export const getDutyDashboard = (params?: {
  month_start?: string;
  month_end?: string;
  teacher_id?: string;
  mine?: boolean;
}) =>
  http.request<DutyResult<DutyDashboard>>(
    "get",
    "/api/education/duty/dashboard",
    {
      params
    }
  );

/** 打卡流水（分页）。 */
export const listAccessEvents = (params?: Record<string, any>) =>
  http.request<DutyResult<DutyPage<AccessEventRow>>>(
    "get",
    "/api/education/duty/access-events",
    { params }
  );

export const exportAccessEvents = (params?: Record<string, any>) =>
  http.request<Blob>("get", "/api/education/duty/access-export", {
    params,
    responseType: "blob"
  });

/** 手工录入单条打卡。 */
export const createAccessEvent = (data: {
  teacher_id: string;
  point_id?: string | null;
  occurred_at: string;
  direction_code: string;
  method_code: string;
  result_code: string;
  external_no?: string | null;
  confidence?: number | null;
  note?: string | null;
}) =>
  http.request<
    DutyResult<{ created: number; skipped: number; source: string }>
  >("post", "/api/education/duty/access-events", { data });

/** 手工录入批量打卡。 */
export const createAccessEvents = (data: {
  items: Array<Record<string, any>>;
  source_code?: string;
}) =>
  http.request<
    DutyResult<{ created: number; skipped: number; source: string }>
  >("post", "/api/education/duty/access-events/batch", { data });

/** 作废（软删）一条打卡流水。 */
export const deleteAccessEvent = (eventId: string) =>
  http.request<DutyResult<{ id: string; deleted: boolean }>>(
    "delete",
    `/api/education/duty/access-events/${eventId}`
  );

/** 下载打卡批量导入模板（xlsx）。 */
export const downloadAccessImportTemplate = () =>
  http.request<Blob>("get", "/api/education/duty/access-import/template", {
    responseType: "blob"
  });

/** 上传打卡数据文件（xlsx / csv），按外部流水号幂等。 */
export const importAccessEvents = (file: File, allowUpdateExisting = false) => {
  const form = new FormData();
  form.append("file", file);
  form.append("allow_update_existing", String(allowUpdateExisting));
  return http.request<
    DutyResult<{
      total_rows: number;
      created: number;
      updated: number;
      skipped: number;
      duplicate_details?: Array<{
        external_no: string;
        existing_time: string;
        incoming_time: string;
        changed: boolean;
      }>;
    }>
  >("post", "/api/education/duty/access-import", {
    data: form,
    ...multipartConfig
  });
};

/** 日汇总（分页）。 */
export const listDutyDaily = (params?: Record<string, any>) =>
  http.request<DutyResult<DutyPage<DutyDailyRow>>>(
    "get",
    "/api/education/duty/daily",
    { params }
  );

/** 预警（分页）。 */
export const listDutyWarnings = (params?: Record<string, any>) =>
  http.request<DutyResult<DutyPage<DutyWarningRow>>>(
    "get",
    "/api/education/duty/warnings",
    { params }
  );

/** 处置预警（填写结论与核实说明）。 */
export const handleDutyWarning = (
  warningId: string,
  data: { conclusion: string; remark?: string | null }
) =>
  http.request<
    DutyResult<{
      id: string;
      status_code: string;
      handler_id: string;
      handled_at: string | null;
    }>
  >("post", `/api/education/duty/warnings/${warningId}/handle`, { data });

/** 重算日汇总与预警（可限定日期区间与教师）。 */
export const recomputeDuty = (data: {
  date_from: string;
  date_to: string;
  teacher_id?: string | null;
}) =>
  http.request<
    DutyResult<{
      date_from: string;
      date_to: string;
      teachers: number;
      days: number;
      daily_written: number;
      warnings_written: number;
      skipped_days: number;
      skipped_no_rule: number;
      skipped_weekend: number;
      computed_at: string | null;
    }>
  >("post", "/api/education/duty/recompute", { data });

/** 登记 / 撤销某教师某天的有效例外，并立刻重算该天。 */
export const setDutyException = (data: {
  teacher_id: string;
  duty_date: string;
  exception_type_code?: string | null;
  remark?: string | null;
}) =>
  http.request<DutyResult<Record<string, any>>>(
    "post",
    "/api/education/duty/daily/exception",
    { data }
  );

/** 坐班规则 / 门禁点位的通用 CRUD（写入口是 `/api/education/save`）。 */
export const saveDutyEntity = (
  entity: "dutyRule" | "accessPoint",
  data: Record<string, any>
) =>
  http.request<DutyResult<Record<string, any>>>("post", "/api/education/save", {
    data: { entity, ...data }
  });

/** 删除坐班规则 / 门禁点位（软删）。 */
export const deleteDutyEntity = (
  entity: "dutyRule" | "accessPoint",
  id: string
) =>
  http.request<DutyResult<Record<string, any>>>(
    "post",
    "/api/education/delete",
    {
      data: { entity, id }
    }
  );
