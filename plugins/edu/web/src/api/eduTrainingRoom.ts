import type { RepairProgress, RepairImage } from "./eduRepairOrder";
import { http } from "@/utils/http/index";

/**
 * 实训室管理（需求 18 / 批次 P2-3）真实后端接口。
 *
 * - 后端：`backend/app/modules/education/lab_api.py`（`/api/education/lab/*`）；
 * - 权限口径：
 *   - 读取（快照 / 下拉）→ `education:lab:view`
 *   - 实训室档案与设备台账 → `education:lab:manage`
 *   - 课程安排统一通过排课维护，历史手工使用记录只读
 *   - 故障上报 → `education:lab:fault`；故障处置 → `education:lab:repair`
 *   - 导出 → `education:lab:export`
 * - **本文件是「中文标签 ↔ 字典取值」的唯一转换点**：后端只认字典取值（`open` / `available` / `fixed` …），
 *   两个页面（教务端 `usage`、后勤端 `logistics`）沿用中文文案，靠这里互转，页面代码不必改动。
 */

export type MachineStatus =
  "可用" | "故障待处理" | "维修中" | "待配件" | "停用" | "报废";

export interface TrainingLab {
  id: string;
  orgId?: string;
  orgName?: string;
  code: string;
  name: string;
  campus: string;
  building: string;
  roomNo: string;
  roomId?: string;
  roomTypeCode?: "training_room" | "computer_lab";
  manager: string;
  capacity: number;
  plannedMachines: number;
  occupiedMachines?: number;
  remainingMachineSlots?: number;
  machineCapacityExceeded?: boolean;
  status: string;
  remark: string;
  totalMachines?: number;
  availableMachines?: number;
  unavailableMachines?: number;
  availableRate?: number;
  openFaultCount?: number;
  activeUsageCount?: number;
}

export interface LabMachine {
  id: string;
  assetNo: string;
  machineNo: string;
  deviceTypeCode?: string;
  labId: string;
  position: string;
  brandModel: string;
  configuration: string;
  purchaseDate: string;
  inboundDate: string;
  status: MachineStatus;
  allocationStatus: "已分配" | "待分配";
  sourceOrderId: string;
  currentFaultId?: string;
}

export interface LabSchedule {
  id: string;
  type: "固定教学" | "临时使用";
  term: string;
  labId: string;
  classId?: string;
  className: string;
  course: string;
  teacherId?: string;
  teacher: string;
  startDate: string;
  endDate: string;
  weekday: string;
  sessions: string;
  useDate: string;
  startTime: string;
  endTime: string;
  status: string;
  remark: string;
  impactNote?: string;
}

export const LAB_REPAIR_STATUS_LABELS: Record<string, string> = {
  pending: "待受理",
  processing: "维修中",
  outsourced: "外派维修中",
  pending_acceptance: "待验收",
  completed: "已完成",
  cancelled: "已撤销",
  rejected: "已驳回",
  scrapped: "已转报废"
};

export interface FaultOrder {
  id: string;
  ticketNo: string;
  labId: string;
  deviceId: string;
  /** 公共设备报障时后端必填（`LabFaultReportPayload.device_name`）。 */
  deviceName: string;
  targetType: "单台机器" | "公共设备";
  faultType: string;
  description: string;
  urgency: string;
  reporter: string;
  reportedAt: string;
  imageName: string;
  handler: string;
  acceptedAt: string;
  repairStartedAt: string;
  completedAt: string;
  status: string;
  repairNote: string;
  repairImages?: string[];
  responseHours?: number | null;
  repairHours?: number | null;
  repairOrderNo?: string;
  repairOrderId?: string;
  repairStatusCode?: string;
  expectedCompletedAt?: string;
  canSupplement?: boolean;
  contact_name?: string;
  contact_phone?: string;
  image_file_ids?: string[];
}

export interface PurchaseOrder {
  id: string;
  orderNo: string;
  equipmentName: string;
  brandModel: string;
  configuration: string;
  quantity: number;
  unitPrice: number;
  totalAmount: number;
  supplier: string;
  purchaseDate: string;
  expectedDate: string;
  buyer: string;
  status: string;
  receivedQuantity: number;
  allocatedQuantity: number;
  remark: string;
}

export interface TrainingRoomSnapshot {
  labs: TrainingLab[];
  machines: LabMachine[];
  schedules: LabSchedule[];
  faults: FaultOrder[];
  purchases: PurchaseOrder[];
  summary: {
    labCount: number;
    machineCount: number;
    availableCount: number;
    unavailableCount: number;
    openFaultCount: number;
    todayUsageCount: number;
    purchaseCount: number;
    pendingInboundCount: number;
    unallocatedCount: number;
    averageRepairHours: number;
  };
}

export type TrainingRoomResult<T = any> = {
  success: boolean;
  code?: number;
  data: T;
  message?: string;
};

/** 覆盖式字典：`code → 中文` 与 `中文 → code` 双向都要有，避免编辑时回填丢失。 */
function invert(map: Record<string, string>): Record<string, string> {
  return Object.fromEntries(Object.entries(map).map(([k, v]) => [v, k]));
}

const LAB_STATUS: Record<string, string> = {
  open: "开放使用",
  maintenance: "维护中",
  closed: "暂停使用"
};
const LAB_STATUS_TO: Record<string, string> = {
  ...invert(LAB_STATUS),
  停止开放: "closed"
};

const MACHINE_STATUS: Record<string, string> = {
  available: "可用",
  fault_pending: "故障待处理",
  repairing: "维修中",
  waiting_parts: "待配件",
  disabled: "停用",
  scrapped: "报废"
};
const MACHINE_STATUS_TO = invert(MACHINE_STATUS);

const ALLOCATION: Record<string, string> = {
  assigned: "已分配",
  unassigned: "待分配"
};
const ALLOCATION_TO = invert(ALLOCATION);

const USAGE_TYPE: Record<string, string> = {
  fixed: "固定教学",
  temporary: "临时使用"
};

/** 后端状态 → 页面文案（固定教学用「进行中」、临时使用用「待使用」，两页口径本就不同，这里统一给一套）。 */
const USAGE_STATUS: Record<string, string> = {
  planned: "待使用",
  active: "进行中",
  finished: "已结束",
  cancelled: "已取消"
};
const FAULT_STATUS: Record<string, string> = {
  pending_acceptance: "待验收",
  rejected: "已驳回",
  scrapped: "已转报废",
  reported: "待受理",
  accepted: "已受理",
  repairing: "维修中",
  waiting_parts: "待配件",
  completed: "已修复",
  cancelled: "已取消"
};
const FAULT_TARGET: Record<string, string> = {
  device: "单台机器",
  facility: "公共设备"
};
const FAULT_TARGET_TO = invert(FAULT_TARGET);

/** 故障类型与紧急程度前后端同为中文（后端字典标签即页面选项文案），直接透传。 */
const FAULT_TYPE_TO: Record<string, string> = {
  无法开机: "hardware",
  系统异常: "software",
  网络故障: "network",
  显示异常: "hardware",
  键鼠故障: "hardware",
  投影设备: "hardware",
  空调故障: "facility",
  硬件故障: "hardware",
  软件故障: "software",
  供电故障: "power",
  场地设施: "facility",
  其他: "other"
};
const FAULT_URGENCY_TO: Record<string, string> = {
  一般: "low",
  普通: "normal",
  较急: "normal",
  紧急: "urgent"
};

const WEEKDAY: Record<string, string> = {
  "1": "星期一",
  "2": "星期二",
  "3": "星期三",
  "4": "星期四",
  "5": "星期五",
  "6": "星期六",
  "7": "星期日"
};

function label(map: Record<string, string>, value: any, fallback = ""): string {
  const key = String(value ?? "");
  return map[key] ?? fallback;
}

/** 统一把后端 `{code, message, data}` 归一成页面期待的 `{success, data}` 信封。 */
async function call<T>(
  request: () => Promise<any>
): Promise<TrainingRoomResult<T>> {
  try {
    const body = await request();
    return {
      success: true,
      code: body?.code ?? 0,
      message: body?.message,
      data: body?.data as T
    };
  } catch (error: any) {
    const body = error?.response?.data ?? {};
    return {
      success: false,
      code: body?.code ?? error?.response?.status ?? -1,
      message: body?.message || error?.message || "请求失败",
      data: {} as T
    };
  }
}

// ───────── 读：快照 ─────────

function toLab(raw: any): TrainingLab {
  return {
    id: raw.id,
    orgId: raw.org_id,
    orgName: raw.org_name || "",
    code: raw.lab_no,
    name: raw.room_name,
    campus: raw.campus || "",
    building: raw.building_name || "",
    roomNo: raw.room_no,
    roomId: raw.room_id,
    roomTypeCode: raw.room_type_code || "training_room",
    manager: raw.manager_name || "",
    capacity: Number(raw.capacity ?? 0),
    plannedMachines: Number(raw.planned_machine_count ?? 0),
    occupiedMachines:
      raw.occupied_machine_count == null
        ? undefined
        : Number(raw.occupied_machine_count),
    remainingMachineSlots:
      raw.remaining_machine_count == null
        ? undefined
        : Number(raw.remaining_machine_count),
    machineCapacityExceeded: Boolean(raw.is_machine_capacity_exceeded),
    status: label(
      LAB_STATUS,
      raw.open_status_code,
      raw.open_status_label || ""
    ),
    remark: raw.remark || "",
    totalMachines: Number(raw.total_machines ?? 0),
    availableMachines: Number(raw.available_machines ?? 0),
    unavailableMachines: Number(raw.unavailable_machines ?? 0),
    availableRate: Number(raw.available_rate ?? 0),
    openFaultCount: Number(raw.open_fault_count ?? 0),
    activeUsageCount: Number(raw.active_usage_count ?? 0)
  };
}

function toMachine(raw: any): LabMachine {
  return {
    id: raw.id,
    assetNo: raw.asset_no,
    machineNo: raw.machine_no || "",
    deviceTypeCode: raw.device_type_code || "computer",
    labId: raw.lab_id || "",
    position: raw.position || "",
    brandModel: raw.brand_model || "",
    configuration: raw.configuration || "",
    purchaseDate: raw.purchase_date || "",
    inboundDate: raw.inbound_date || "",
    status: label(MACHINE_STATUS, raw.status_code, "可用") as MachineStatus,
    allocationStatus: label(
      ALLOCATION,
      raw.allocation_status_code,
      "已分配"
    ) as "已分配" | "待分配",
    sourceOrderId: "",
    currentFaultId: raw.current_fault_id || ""
  };
}

function toSchedule(raw: any): LabSchedule {
  return {
    id: raw.id,
    type: label(USAGE_TYPE, raw.usage_type_code, "固定教学") as
      "固定教学" | "临时使用",
    term: raw.term_label || "",
    labId: raw.lab_id || "",
    classId: raw.class_id || "",
    className: raw.class_name || "",
    course: raw.course_name || "",
    teacherId: raw.teacher_id || "",
    teacher: raw.teacher_name || "",
    startDate: raw.start_date || "",
    endDate: raw.end_date || "",
    weekday: raw.weekday ? WEEKDAY[String(raw.weekday)] || "" : "",
    sessions: raw.session_range ? `${raw.session_range}节` : "",
    useDate: raw.use_date || "",
    startTime: raw.start_time || "",
    endTime: raw.end_time || "",
    impactNote: raw.impact_note || "",
    status: label(USAGE_STATUS, raw.status_code, raw.status_label || ""),
    remark: raw.remark || ""
  };
}

function toFault(raw: any): FaultOrder {
  const images: string[] = raw.image_file_ids || [];
  return {
    id: raw.id,
    ticketNo: raw.fault_no,
    labId: raw.lab_id || "",
    deviceId: raw.device_id || "",
    deviceName: raw.device_name || "",
    targetType: label(FAULT_TARGET, raw.target_type_code, "单台机器") as
      "单台机器" | "公共设备",
    faultType: raw.fault_type_label || raw.fault_type_code || "",
    description: raw.description || "",
    urgency: raw.urgency_label || "",
    reporter: raw.reporter_name || "",
    reportedAt: raw.reported_at || "",
    imageName: images.length ? `${images.length} 张现场图片` : "",
    handler: raw.handler_name || "",
    acceptedAt: raw.accepted_at || "",
    repairStartedAt: raw.repair_started_at || "",
    completedAt: raw.completed_at || "",
    status: label(FAULT_STATUS, raw.status_code, raw.status_label || ""),
    repairNote: raw.repair_note || "",
    repairImages: [],
    responseHours: raw.response_hours ?? null,
    repairHours: raw.repair_hours ?? null,
    repairOrderId: raw.repair_order_id || "",
    canSupplement: Boolean(raw.can_supplement),
    repairOrderNo: raw.repair_order_no || "",
    repairStatusCode: raw.repair_order_status_code || "",
    expectedCompletedAt: raw.expected_completed_at || ""
  };
}

/** 下拉选项（含真实班级/教师主数据，供排班表单使用）。 */
export const getTrainingRoomOptions = () =>
  call<Record<string, any>>(() =>
    http.request<any>("get", "/api/education/lab/options")
  );

export const getTrainingRoomSnapshot = () =>
  call<TrainingRoomSnapshot>(() =>
    http.request<any>("get", "/api/education/lab/snapshot")
  ).then(result => {
    if (!result.success) return result;
    const raw = result.data as any;
    return {
      ...result,
      data: {
        labs: (raw.labs || []).map(toLab),
        machines: (raw.machines || []).map(toMachine),
        schedules: (raw.schedules || []).map(toSchedule),
        faults: (raw.faults || []).map(toFault),
        // 实训室设备采购单由后勤物资采购维护，教务端接口固定返回空列表
        purchases: (raw.purchases || []) as PurchaseOrder[],
        summary: {
          labCount: Number(raw.summary?.lab_count ?? 0),
          machineCount: Number(raw.summary?.machine_count ?? 0),
          availableCount: Number(raw.summary?.available_count ?? 0),
          unavailableCount: Number(raw.summary?.unavailable_count ?? 0),
          openFaultCount: Number(raw.summary?.open_fault_count ?? 0),
          todayUsageCount: Number(raw.summary?.today_usage_count ?? 0),
          purchaseCount: Number(raw.summary?.purchase_count ?? 0),
          pendingInboundCount: Number(raw.summary?.pending_inbound_count ?? 0),
          unallocatedCount: Number(raw.summary?.unallocated_count ?? 0),
          averageRepairHours: Number(raw.summary?.average_repair_hours ?? 0)
        }
      } as TrainingRoomSnapshot
    };
  });

// ───────── 写：实训室档案 ─────────

export const saveTrainingLab = (data: Partial<TrainingLab>) =>
  call<{ id: string; lab_no: string; room_no: string; room_name: string }>(() =>
    http.request<any>("post", "/api/education/lab/save", {
      data: {
        id: data.id || undefined,
        org_id: data.orgId || undefined,
        room_id: data.roomId || undefined,
        lab_no: data.code,
        room_name: data.name,
        room_no: data.roomNo,
        room_type_code: data.roomTypeCode || "training_room",
        campus: data.campus,
        building_name: data.building,
        manager_name: data.manager,
        capacity: data.capacity,
        planned_machine_count: data.plannedMachines,
        open_status_code: LAB_STATUS_TO[data.status || ""] || "open",
        remark: data.remark
      }
    })
  );

// ───────── 写：设备台账（新增 / 批量登记 / 停用 / 删除） ─────────

export type LabDevicePayload = {
  id?: string;
  labId?: string;
  assetNo?: string;
  machineNo?: string;
  deviceTypeCode?: string;
  position?: string;
  brandModel?: string;
  configuration?: string;
  purchaseDate?: string;
  inboundDate?: string;
  status?: string;
  allocationStatus?: string;
  remark?: string;
  /** 批量登记台数：>1 时由系统连续出 `SB####`，此时不能手工指定资产编号。 */
  quantity?: number;
};

/**
 * 登记设备：`quantity=1` 是单台新增，>1 是「批量登记」（一次连号登记 n 台）。
 * 后端一次最多 200 台；资产编号留空才会由系统连续编号。
 */
export const saveLabDevice = (data: LabDevicePayload) =>
  call<{ id: string; asset_no: string; created: number }>(() =>
    http.request<any>("post", "/api/education/lab/device/save", {
      data: {
        id: data.id || undefined,
        lab_id: data.labId,
        asset_no: data.assetNo || undefined,
        machine_no: data.machineNo || undefined,
        device_type_code: data.deviceTypeCode || undefined,
        position: data.position || undefined,
        brand_model: data.brandModel || undefined,
        configuration: data.configuration || undefined,
        purchase_date: data.purchaseDate || undefined,
        inbound_date: data.inboundDate || undefined,
        status_code: MACHINE_STATUS_TO[data.status || ""] || "available",
        allocation_status_code:
          ALLOCATION_TO[data.allocationStatus || ""] || "assigned",
        remark: data.remark || undefined,
        quantity: Number(data.quantity) > 1 ? Number(data.quantity) : undefined
      }
    })
  );

/** 删除设备（仍被故障引用的设备后端会 409 拒绝，不是静默失败）。 */
export const deleteLabDevice = (id: string) =>
  call<{ id: string; deleted: boolean }>(() =>
    http.request<any>("delete", `/api/education/lab/device/${id}`)
  );

// ───────── 写：故障 ─────────

export const reportLabFault = (
  data: Partial<FaultOrder>,
  existingFaultId?: string
) =>
  call<FaultOrder>(() =>
    http.request<any>(
      "post",
      existingFaultId
        ? `/api/education/lab/fault/${existingFaultId}/submit`
        : "/api/education/lab/fault/report",
      {
        data: {
          lab_id: data.labId,
          device_id: data.deviceId || undefined,
          device_name: data.deviceName || undefined,
          target_type_code: FAULT_TARGET_TO[data.targetType || ""] || "device",
          fault_type_code: FAULT_TYPE_TO[data.faultType || ""] || "hardware",
          description: data.description,
          urgency_code: FAULT_URGENCY_TO[data.urgency || ""] || "normal",
          contact_name: data.contact_name,
          contact_phone: data.contact_phone,
          image_file_ids: data.image_file_ids || []
        }
      }
    )
  ).then(result => {
    if (!result.success) return result;
    const raw = result.data as any;
    return {
      ...result,
      // 页面用 `result.data.ticketNo` 提示单号
      data: {
        ...toFault({ ...raw, description: data.description }),
        ticketNo: raw.fault_no,
        repairOrderNo: raw.repair_order_no || ""
      } as FaultOrder
    };
  });

export const executeRepairAction = (data: {
  id: string;
  action: string;
  handlerName?: string;
  repairNote?: string;
  deviceStatusCode?: string;
}) =>
  call<{ id: string; status_code: string; device_status_code: string }>(() =>
    http.request<any>("post", "/api/education/lab/fault/action", {
      data: {
        id: data.id,
        action: data.action,
        handler_name: data.handlerName,
        repair_note: data.repairNote,
        device_status_code: data.deviceStatusCode
      }
    })
  );

// ───────── 采购单：本期不由教务端维护 ─────────

const PURCHASE_UNSUPPORTED: TrainingRoomResult<any> = {
  success: false,
  code: 400,
  message: "实训室设备采购单由后勤物资采购维护，教务端暂不提供登记入口",
  data: {}
};

export const savePurchaseOrder = (_data: Partial<PurchaseOrder>) =>
  Promise.resolve(PURCHASE_UNSUPPORTED);

export const executePurchaseAction = (_data: Record<string, any>) =>
  Promise.resolve(PURCHASE_UNSUPPORTED);

// ───────── 导出（可选：后勤端「导出」按钮） ─────────

export const exportTrainingRoom = (kind: "lab" | "device" | "fault") =>
  http.request<Blob>("get", `/api/education/lab/export?kind=${kind}`, {
    responseType: "blob"
  });

export type LabRepairProgress = {
  id: string;
  order_no: string;
  status_code: string;
  version_no: number;
  can_accept: boolean;
  handler_name: string | null;
  expected_completed_at: string | null;
  completion_note: string | null;
  report_images: RepairImage[];
  completion_images: RepairImage[];
  progress: RepairProgress[];
};

export const getLabFaultProgress = (faultId: string) =>
  call<LabRepairProgress>(() =>
    http.request("get", `/api/education/lab/fault/${faultId}/progress`)
  );

export const decideLabFault = (
  faultId: string,
  approved: boolean,
  version_no: number,
  note: string
) =>
  call(() =>
    http.request(
      "post",
      `/api/education/lab/fault/${faultId}/${approved ? "accept" : "reject"}`,
      {
        data: { version_no, note }
      }
    )
  );
