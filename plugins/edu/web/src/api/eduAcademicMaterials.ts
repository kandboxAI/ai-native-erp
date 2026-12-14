import { http } from "@/utils/http";

export type ApiResponse<T> = {
  code: number;
  message: string;
  data: T;
};

export type PageResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type MaterialStatus = "enabled" | "disabled";

/**
 * 共享 L2 inv 领用单状态，兼容后勤签收闭环的新状态：
 * 审核通过只改状态、**发放才出库**，所以「待发放 / 已发放」必须分开显示，
 * 否则页面会误以为审核通过就已经扣了库存。
 */
export type MaterialRequestStatus =
  "submitted" | "approved" | "rejected" | "issued" | "withdrawn" | "pending_receipt" | "receipt_exception" | "received";

export type MaterialMovementType = "inbound" | "outbound";

export type MaterialItem = {
  id: string;
  code: string;
  name: string;
  category: string;
  specification: string;
  /** ISBN / 物品条码 */
  identifier: string;
  unit: string;
  unit_code?: string;
  /** 存放位置（教材书目登记的文本提示，缺省时后端回退为实际库位名） */
  location: string;
  library_location?: string;
  status: MaterialStatus;
  // 教材专属属性（非教材物品为空）
  publisher?: string;
  edition?: string;
  pub_year?: number | null;
  cohort?: string;
  major_id?: string;
  major_name?: string;
  is_textbook?: boolean;
  remark?: string;
  created_at: string;
  updated_at: string;
};

export type AvailableMaterial = Pick<
  MaterialItem,
  "id" | "name" | "category" | "specification" | "unit"
> & {
  code?: string;
  stock?: number;
  available: boolean;
};

export type MaterialInbound = {
  id: string;
  inbound_no: string;
  material_id: string;
  material_code: string;
  material_name: string;
  quantity: number;
  unit?: string;
  source: string;
  operator_id?: string;
  operator_name: string;
  inbound_at: string;
  remark: string;
};

export type MaterialRequestLine = {
  id: string;
  item_id: string;
  item_no: string;
  item_name: string;
  specification: string;
  unit: string;
  quantity: number;
};

export type MaterialRequest = {
  id: string;
  request_no: string;
  applicant_id: string;
  applicant_name: string;
  department_name: string;
  material_id: string;
  material_name: string;
  material_specification: string;
  unit: string;
  quantity: number;
  line_count?: number;
  purpose: string;
  status: MaterialRequestStatus;
  status_label?: string;
  applied_at: string;
  reviewer_id: string | null;
  reviewer_name: string;
  reviewed_at: string;
  review_opinion: string;
  issued_at?: string;
  issued_by_name?: string;
  stock_order_id?: string | null;
  version_no?: number;
  /** 领用去向：班级 / 课程 / 学期归属 */
  class_id?: string;
  class_name?: string;
  course_id?: string;
  course_name?: string;
  term_id?: string;
  student_count?: number | null;
  receiver_name?: string;
  lines?: MaterialRequestLine[];
};

export type MaterialMovement = {
  id: string;
  occurred_at: string;
  material_id: string;
  material_code: string;
  material_name: string;
  type: MaterialMovementType;
  quantity_change: number;
  stock_before: number;
  stock_after: number;
  source_no: string;
  operator_id?: string;
  operator_name: string;
};

export type MaterialSummary = {
  material_count: number;
  total_stock: number;
  low_stock_count: number;
  pending_request_count: number;
};

export type MaterialOption = { value: string; label: string };

export type MaterialOptions = {
  categories: MaterialOption[];
  units: MaterialOption[];
  classes: MaterialOption[];
  courses: MaterialOption[];
  terms: MaterialOption[];
  majors: MaterialOption[];
  statuses: MaterialOption[];
};

export type MaterialListParams = {
  page?: number;
  page_size?: number;
  keyword?: string;
  category?: string;
  status?: string;
};

export type RecordListParams = {
  page?: number;
  page_size?: number;
  keyword?: string;
  status?: string;
  type?: string;
  material_id?: string;
  date_from?: string;
  date_to?: string;
};

export type SaveMaterialPayload = Omit<
  MaterialItem,
  "id" | "created_at" | "updated_at"
> & {
  id?: string;
};

const baseUrl = "/api/education/materials";

const MATERIAL_STATUS_LABELS: Record<MaterialRequestStatus, string> = {
  submitted: "待审核",
  approved: "待发放",
  rejected: "已驳回",
  issued: "已发放",
  pending_receipt: "待签收",
  receipt_exception: "收货异常",
  received: "已签收",
  withdrawn: "已撤回"
};

/** 领用单状态中文名（页面 tag 文案的统一来源）。 */
export const materialStatusLabel = (status: MaterialRequestStatus) =>
  MATERIAL_STATUS_LABELS[status] || status;

/**
 * 统一信封：后端成功体是 `{code:0, message, data}`，失败体是 HTTP 非 2xx + `{code, message}`。
 * 页面判的是 `result.code !== 0`，所以这里把异常也归一成同一形状，不向页面抛。
 */
async function call<T>(request: () => Promise<any>): Promise<ApiResponse<T>> {
  try {
    const body = await request();
    return {
      code: body?.code ?? 0,
      message: body?.message ?? "success",
      data: body?.data as T
    };
  } catch (error: any) {
    const body = error?.response?.data ?? {};
    return {
      code: body?.code ?? error?.response?.status ?? -1,
      message: body?.message || error?.message || "请求失败",
      data: undefined as T
    };
  }
}

/** 日期时间：后端返回 `YYYY-MM-DD HH:MM:SS`；只保留到分钟，与列表宽度匹配。 */
const shortTime = (value?: string | null) =>
  value ? String(value).slice(0, 16) : "";

const toItem = (row: any): MaterialItem => ({
  ...row,
  specification: row?.specification || "",
  identifier: row?.identifier || "",
  location: row?.location || "",
  publisher: row?.publisher || "",
  edition: row?.edition || "",
  cohort: row?.cohort || "",
  major_name: row?.major_name || "",
  remark: row?.remark || "",
  created_at: shortTime(row?.created_at),
  updated_at: shortTime(row?.updated_at)
});

const toRequest = (row: any): MaterialRequest => ({
  ...row,
  department_name: row?.department_name || "",
  material_specification: row?.material_specification || "",
  reviewer_name: row?.reviewer_name || "",
  review_opinion: row?.review_opinion || "",
  reviewed_at: shortTime(row?.reviewed_at),
  issued_at: shortTime(row?.issued_at),
  applied_at: shortTime(row?.applied_at),
  class_name: row?.class_name || "",
  course_name: row?.course_name || "",
  receiver_name: row?.receiver_name || ""
});

// ───────────────────────── 选项 / 汇总 ─────────────────────────

export const getMaterialOptions = () =>
  call<MaterialOptions>(() => http.request<any>("get", `${baseUrl}/options`));

export const getMaterialSummary = () =>
  call<MaterialSummary>(() => http.request<any>("get", `${baseUrl}/summary`));

// ───────────────────────── 教材台账 ─────────────────────────

export const listMaterialItems = (params: MaterialListParams) =>
  call<PageResult<MaterialItem>>(() =>
    http.request<any>("get", `${baseUrl}/items`, { params })
  ).then(result =>
    result.code === 0
      ? {
          ...result,
          data: { ...result.data, items: result.data.items.map(toItem) }
        }
      : result
  );

export const saveMaterialItem = (data: SaveMaterialPayload) =>
  call<{ id: string; code: string; name: string }>(() =>
    http.request<any>("post", `${baseUrl}/items/save`, { data: { ...data, applicable_major_id: data.major_id || null } })
  );

export const toggleMaterialItem = (data: {
  id: string;
  status: MaterialStatus;
}) =>
  call<{ id: string; status: MaterialStatus }>(() =>
    http.request<any>("post", `${baseUrl}/items/toggle`, { data })
  );

export const listAvailableMaterials = (keyword?: string) =>
  call<AvailableMaterial[]>(() =>
    http.request<any>("get", `${baseUrl}/available`, { params: { keyword } })
  );

// ───────────────────────── 入库 ─────────────────────────

export const listMaterialInbounds = (params: RecordListParams) =>
  call<PageResult<MaterialInbound>>(() =>
    http.request<any>("get", `${baseUrl}/inbounds`, { params })
  ).then(result =>
    result.code === 0
      ? {
          ...result,
          data: {
            ...result.data,
            items: result.data.items.map(row => ({
              ...row,
              inbound_at: shortTime(row?.inbound_at)
            }))
          }
        }
      : result
  );

export const createMaterialInbound = (data: {
  material_id: string;
  quantity: number;
  source: string;
  remark?: string;
}) =>
  call<MaterialInbound>(() =>
    http.request<any>("post", `${baseUrl}/inbounds/create`, { data })
  );

// ───────────────────────── 领用 ─────────────────────────

export const listMyMaterialRequests = (params: RecordListParams) =>
  call<PageResult<MaterialRequest>>(() =>
    http.request<any>("get", `${baseUrl}/requests/mine`, { params })
  ).then(result =>
    result.code === 0
      ? {
          ...result,
          data: {
            ...result.data,
            items: result.data.items.map(toRequest)
          }
        }
      : result
  );

export const listMaterialRequests = (params: RecordListParams) =>
  call<PageResult<MaterialRequest>>(() =>
    http.request<any>("get", `${baseUrl}/requests`, { params })
  ).then(result =>
    result.code === 0
      ? {
          ...result,
          data: {
            ...result.data,
            items: result.data.items.map(toRequest)
          }
        }
      : result
  );

export const createMaterialRequest = (data: {
  material_id: string;
  quantity: number;
  purpose: string;
  class_id?: string;
  course_id?: string;
  term_id?: string;
  student_count?: number;
  receiver_name?: string;
}) =>
  call<MaterialRequest>(() =>
    http.request<any>("post", `${baseUrl}/requests/create`, { data })
  );

/**
 * 审核与发放：
 * - `approve` / `reject` 只改状态，**不动库存**；
 * - `issue` 才真正出库扣减（后端建库存出库单并记账）。
 * 页面按后端状态机把这两个动作拆开，不再出现「审核即扣库存」。
 */
export const reviewMaterialRequest = (data: {
  id: string;
  action: "approve" | "reject" | "issue";
  opinion?: string;
}) =>
  call<MaterialRequest>(() =>
    http.request<any>("post", `${baseUrl}/requests/review`, { data })
  );

// ───────────────────────── 流水 / 导出 ─────────────────────────

export const listMaterialMovements = (params: RecordListParams) =>
  call<PageResult<MaterialMovement>>(() =>
    http.request<any>("get", `${baseUrl}/movements`, { params })
  ).then(result =>
    result.code === 0
      ? {
          ...result,
          data: {
            ...result.data,
            items: result.data.items.map(row => ({
              ...row,
              occurred_at: shortTime(row?.occurred_at)
            }))
          }
        }
      : result
  );

export const exportMaterials = (
  kind: "items" | "requests" | "movements" | "inbounds"
) =>
  http.request<Blob>("get", `${baseUrl}/export`, {
    params: { kind },
    responseType: "blob"
  });
