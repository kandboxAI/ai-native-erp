import { http } from "@/utils/http";
import type { AssetHandover } from "@plugins/inv/web/src/api/invAssetHandover";

type DataResult<T> = { code: number; message: string; data: T };

const url = "/api/education/teacher-offboardings";

// ───────── 前端契约（与旧 mock.ts 同名同形；状态用中文，接口层负责 ↔ 编码互转） ─────────
export type OffboardingStatus = "待交接" | "交接中" | "待接收" | "已完成";
export type ProcedureStatus = "待办理" | "已完成";
export type HandoverDataStatus = "待移交" | "待接收" | "已接收";
export type AssetStatus = "待处理" | "待接收" | "已拒收" | "已接收" | "已归还";
export type AssetDisposition = "移交接任教师" | "归还学校" | "退回后勤";

export type ProcedureItem = {
  id: string;
  name: string;
  owner: string;
  status: ProcedureStatus;
  remark: string;
  account_state?: "active" | "disabled" | "missing";
};

export type HandoverDataItem = {
  id: string;
  type: string;
  name: string;
  count: number;
  unit: string;
  receiver: string;
  status: HandoverDataStatus;
};

export type AssetItem = {
  asset_handover_id: string;
  asset_handover_status_code: string;
  org_id: string;
  org_name: string;
  id: string;
  assetNo: string;
  name: string;
  type: string;
  model: string;
  quantity: number;
  disposition: AssetDisposition;
  receiver: string;
  status: AssetStatus;
  remark: string;
  dispositionCode?: "transfer_teacher" | "return_logistics";
  statusCode?: "pending" | "rejected" | "received";
  canReceive?: boolean;
};

export type OffboardingRecord = {
  id: string;
  offboardingNo: string;
  teacherId: string;
  teacherUuid?: string;
  teacherName: string;
  department: string;
  leaveDate: string;
  receiverId: string;
  receiverUuid: string;
  receiverName: string;
  canManage: boolean;
  canReceive: boolean;
  can_delete: boolean;
  delete_block_reason: string;
  status: OffboardingStatus;
  createdAt: string;
  updatedAt: string;
  submittedAt: string;
  completedAt: string;
  reason: string;
  procedures: ProcedureItem[];
  dataItems: HandoverDataItem[];
  assetHandover: AssetHandover | null;
  asset_handovers: AssetHandover[];
  assets: AssetItem[];
  application_assets?: OffboardingApplicationAsset[];
  application_asset_checked_at?: string;
  no_assets_confirmed_at: string;
  can_confirm_no_assets: boolean;
  asset_ready_to_submit: boolean;
  asset_check_hint: string;
  legacy_assets: {
    id: string;
    asset_no: string;
    name: string;
    quantity: number;
    status: string;
    status_code: string;
    asset_handover_line_id: string | null;
    excluded_at: string;
    exclusion_reason: string;
  }[];
};

export type TeacherOption = {
  id: string;
  name: string;
  department: string;
  is_active?: boolean;
  has_account?: boolean;
};

export type OffboardingOptions = {
  teachers: (TeacherOption & { teacherCode: string })[];
  departments: string[];
  canManage: boolean;
  canApply: boolean;
};

export type OffboardingPage = {
  list: OffboardingRecord[];
  total: number;
  page: number;
  pageSize: number;
  summary: {
    total: number;
    pending: number;
    processing: number;
    receiving: number;
    completed: number;
  };
};

// ───────── 状态编码映射 ─────────
const STATUS_TO_CODE: Record<OffboardingStatus, string> = {
  待交接: "pending",
  交接中: "handing_over",
  待接收: "awaiting_receipt",
  已完成: "completed"
};
const PROCEDURE_TO_CODE: Record<ProcedureStatus, string> = {
  待办理: "pending",
  已完成: "done"
};
const DATA_TO_CODE: Record<HandoverDataStatus, string> = {
  待移交: "pending",
  待接收: "awaiting",
  已接收: "received"
};
async function unwrap<T>(promise: Promise<DataResult<T>>): Promise<T> {
  const res = await promise;
  if (res?.code !== 0) throw new Error(res?.message || "请求失败");
  return res.data;
}

// ───────── 选项 ─────────
export const getOffboardingOptions = () =>
  unwrap(http.request<DataResult<OffboardingOptions>>("get", `${url}/options`));

// ───────── 列表 / 详情 ─────────
export async function loadOffboardings(): Promise<OffboardingRecord[]> {
  const data = await unwrap<OffboardingPage>(
    http.request<DataResult<OffboardingPage>>("get", url, {
      params: { page: 1, page_size: 10 }
    })
  );
  return data.list;
}

export async function loadOffboardingPage(params: {
  keyword?: string;
  status?: string;
  page?: number;
  pageSize?: number;
}): Promise<OffboardingPage> {
  return unwrap<OffboardingPage>(
    http.request<DataResult<OffboardingPage>>("get", url, {
      params: {
        page: params.page ?? 1,
        page_size: params.pageSize ?? 10,
        keyword: params.keyword || undefined,
        status: params.status
          ? STATUS_TO_CODE[params.status as OffboardingStatus]
          : undefined
      }
    })
  );
}

export async function findOffboarding(
  id: string
): Promise<OffboardingRecord | null> {
  try {
    return await unwrap<OffboardingRecord>(
      http.request<DataResult<OffboardingRecord>>("get", `${url}/${id}`)
    );
  } catch {
    return null;
  }
}

// ───────── 建档 ─────────
export async function createOffboarding(input: {
  teacherId: string;
  leaveDate: string;
  receiverId: string;
}): Promise<OffboardingRecord> {
  return unwrap<OffboardingRecord>(
    http.request<DataResult<OffboardingRecord>>("post", url, {
      data: {
        teacher_id: input.teacherId,
        receiver_id: input.receiverId,
        leave_date: input.leaveDate
      }
    })
  );
}

// ───────── 保存（整单） ─────────
export async function saveOffboarding(
  record: OffboardingRecord,
  accountProcedureStatus?: "pending" | "done"
): Promise<OffboardingRecord> {
  return unwrap<OffboardingRecord>(
    http.request<DataResult<OffboardingRecord>>("put", `${url}/${record.id}`, {
      data: {
        leave_date: record.leaveDate || undefined,
        reason: record.reason || undefined,
        account_procedure_status: accountProcedureStatus,
        procedures: record.procedures.map(item => ({
          item_name: item.name,
          owner_dept: item.owner,
          status_code: PROCEDURE_TO_CODE[item.status],
          remark: item.remark
        })),
        data_items: record.dataItems.map(item => ({
          id: item.id,
          type_label: item.type,
          name: item.name,
          quantity: item.count,
          unit: item.unit,
          receiver: item.receiver,
          status_code: DATA_TO_CODE[item.status]
        }))
      }
    })
  );
}

export async function deleteOffboarding(id: string): Promise<void> {
  await unwrap(
    http.request<DataResult<{ deleted: boolean }>>("delete", `${url}/${id}`)
  );
}

// ───────── 提交 / 撤回（显式进入"待接收"） ─────────
/** 三类交接办理完毕后提交，交接单进入"待接收"。 */
export async function submitOffboarding(
  id: string
): Promise<OffboardingRecord> {
  return unwrap<OffboardingRecord>(
    http.request<DataResult<OffboardingRecord>>("post", `${url}/${id}/submit`)
  );
}

/** 撤回提交，交接单恢复为"交接中"可继续编辑。 */
export async function withdrawOffboarding(
  id: string
): Promise<OffboardingRecord> {
  return unwrap<OffboardingRecord>(
    http.request<DataResult<OffboardingRecord>>("post", `${url}/${id}/withdraw`)
  );
}

/** 指定接任教师确认业务数据接收；真实固定资产仍需逐项接收。 */
export async function receiveOffboarding(
  id: string
): Promise<OffboardingRecord> {
  return unwrap<OffboardingRecord>(
    http.request<DataResult<OffboardingRecord>>("post", `${url}/${id}/receive`)
  );
}

// ───────── 交接进度与提交条件 ─────────
export function progressOf(record: OffboardingRecord) {
  const assetTotal = record.assets.length;
  const assetProcessed = record.assets.filter(item =>
    ["已接收", "已归还"].includes(item.status)
  ).length;
  return {
    procedures: record.procedures.filter(item => item.status === "已完成")
      .length,
    procedureTotal: record.procedures.length,
    data: record.dataItems.filter(item => item.status !== "待移交").length,
    dataTotal: record.dataItems.length,
    assets: assetProcessed,
    assetTotal
  };
}

/** 后端保存时同样会重算状态；此函数用于保存前的即时反馈。
 *
 * 注意：进入"待接收"必须由用户显式提交（`submitOffboarding`）触发，这里不推导"待接收"——
 * 否则三类交接项存在"空列表"（例如尚未登记任何资产）时，`every` 恒为真会提前锁单。
 */
export function syncOffboardingStatus(record: OffboardingRecord) {
  const proceduresDone = record.procedures.every(
    item => item.status === "已完成"
  );
  const dataReceived = record.dataItems.every(item => item.status === "已接收");
  const assetsReceived = record.assets.every(item =>
    ["已接收", "已归还"].includes(item.status)
  );
  const hasStarted =
    record.procedures.some(item => item.status === "已完成") ||
    record.dataItems.some(item => item.status !== "待移交") ||
    record.assets.some(item => item.status !== "待处理");

  if (
    record.submittedAt &&
    proceduresDone &&
    dataReceived &&
    assetsReceived &&
    record.asset_ready_to_submit
  )
    record.status = "已完成";
  else if (hasStarted) record.status = "交接中";
  else record.status = "待交接";
  return record.status;
}

/** 三类交接是否都办理完毕（用于判断能否"提交交接"）。 */
export function offboardingReadyToSubmit(record: OffboardingRecord) {
  return (
    Boolean(record.receiverUuid) && record.procedures
      .filter(item => item.name !== "资产处理")
      .every(item => item.status === "已完成") &&
    record.dataItems.every(item => item.status !== "待移交") &&
    record.asset_ready_to_submit
  );
}

export type OffboardingAssetOption = {
  asset_id: string;
  asset_no: string | null;
  name: string;
  quantity: string;
  registration_status_code: string;
};

export type OffboardingApplicationAsset = OffboardingAssetOption & { specification?: string | null; remark?: string };
export type OffboardingApplicationSummary = { id: string; offboarding_no: string; leave_date: string; status_label: string; receiver_name: string; assets_checked: boolean; reason: string };
export type OffboardingApplicationOptions = {
  teacher_name: string;
  teacher_no: string;
  department_name: string;
  org_name: string;
  assets: OffboardingApplicationAsset[];
  asset_snapshot: string;
  application: OffboardingApplicationSummary | null;
  application_assets: OffboardingApplicationAsset[];
};
export const getMyOffboardingApplication = () => unwrap(
  http.request<DataResult<OffboardingApplicationOptions>>("get", `${url}/my-application`)
);
export const submitMyOffboardingApplication = (data: {
  leave_date: string; reason?: string; asset_snapshot: string; assets: { asset_id: string; remark: string }[];
}) => unwrap(http.request<DataResult<OffboardingApplicationSummary>>("post", `${url}/my-application`, { data }));

export const getOffboardingAssetOptions = (id: string) =>
  unwrap(
    http.request<DataResult<OffboardingAssetOption[]>>(
      "get",
      `${url}/${id}/assets/options`
    )
  );

export const reconcileOffboardingAssets = (
  id: string,
  legacy_matches: { legacy_item_id: string; asset_id: string }[] = []
) =>
  unwrap(
    http.request<DataResult<OffboardingRecord>>(
      "post",
      `${url}/${id}/assets/reconcile`,
      { data: { legacy_matches } }
    )
  );

export const confirmOffboardingNoAssets = (id: string) =>
  unwrap(
    http.request<DataResult<OffboardingRecord>>(
      "post",
      `${url}/${id}/assets/confirm-none`
    )
  );

export const changeOffboardingReceiver = (id: string, receiver_id: string) =>
  unwrap(
    http.request<DataResult<OffboardingRecord>>("put", `${url}/${id}`, {
      data: { receiver_id }
    })
  );

export const excludeOffboardingLegacyAsset = (
  id: string,
  item_id: string,
  reason: string
) =>
  unwrap(
    http.request<DataResult<OffboardingRecord>>(
      "post",
      `${url}/${id}/assets/legacy/${item_id}/exclude`,
      { data: { reason } }
    )
  );
