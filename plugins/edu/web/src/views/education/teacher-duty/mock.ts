import { reactive, ref } from "vue";
import { getEduList } from "@plugins/edu/web/src/api/education";
import {
  createAccessEvent,
  deleteAccessEvent,
  downloadAccessImportTemplate,
  getDutyDashboard,
  getDutyOptions,
  handleDutyWarning as handleDutyWarningApi,
  importAccessEvents,
  listAccessEvents,
  exportAccessEvents,
  listDutyTeachers,
  listDutyWarnings,
  recomputeDuty,
  saveDutyEntity,
  setDutyException
} from "@plugins/edu/web/src/api/teacherDuty";
import { saveExcelBlob } from "@plugins/inv/web/src/views/inventory/shared/utils/exportXlsxFromApi";
import type {
  AccessPoint,
  AccessRecord,
  DailyDutyRecord,
  DutyException,
  DutyRule,
  DutyTeacher,
  DutyWarning,
  TeacherDailyStat,
  TeacherDutyState,
  TeacherMonthlyStat
} from "@plugins/edu/web/src/views/education/teacher-duty/types";

const STORAGE_KEY = "education-teacher-duty-mock-v1";
const STATE_VERSION = 1;

const pad = (value: number) => String(value).padStart(2, "0");

export function formatDate(value = new Date()) {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

export function formatMonth(value = new Date()) {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}`;
}

function addDays(date: string, offset: number) {
  const value = new Date(`${date}T00:00:00`);
  value.setDate(value.getDate() + offset);
  return formatDate(value);
}

function stamp(date: string, time: string) {
  return `${date} ${time}`;
}

const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value));

const teachers: DutyTeacher[] = [
  ["T001", "JS2026001", "李明", "信息工程系", "计算机应用基础"],
  ["T002", "JS2026002", "招生教师演示", "信息工程系", "Web 前端开发"],
  ["T003", "JS2026003", "演示人员29", "公共基础部", "语文"],
  ["T004", "JS2026004", "演示人员47", "护理专业部", "基础护理学"],
  ["T005", "JS2026005", "赵海峰", "机电工程系", "电工电子技术"],
  ["T006", "JS2026006", "刘颖", "公共基础部", "职业生涯规划"],
  ["T007", "JS2026007", "孙浩", "机电工程系", "数控加工技术"],
  ["T008", "JS2026008", "郑丽", "护理专业部", "护理礼仪"],
  ["T009", "JS2026009", "高远", "信息工程系", "Java 程序设计"],
  ["T010", "JS2026010", "许文静", "公共基础部", "数学"],
  ["T011", "JS2026011", "蒋建国", "机电工程系", "机械制图"],
  ["T012", "JS2026012", "唐莉", "护理专业部", "健康评估"]
].map(([id, employeeNo, name, department, subject]) => ({
  id,
  employeeNo,
  name,
  department,
  subject,
  active: true
}));

const defaultRule: DutyRule = {
  startTime: "08:00",
  endTime: "12:20",
  lateTime: "08:00",
  absentTime: "08:10",
  earlyLeaveTime: "12:00",
  allowedLeaveMinutes: 10,
  enableLate: true,
  enableAbsent: true,
  enableTemporaryLeave: true,
  enableEarlyLeave: true,
  updatedAt: "2026-09-01 08:30",
  updatedBy: "教务管理员"
};

const defaultPoints: AccessPoint[] = [
  {
    id: "P001",
    pointNo: "MJ0001",
    name: "学校大门门禁",
    type: "校门",
    deviceCode: "GATE-MAIN-01",
    area: "主校门",
    status: "启用",
    remark: "识别教师进出校园"
  },
  {
    id: "P002",
    pointNo: "MJ0002",
    name: "学校西门门禁",
    type: "校门",
    deviceCode: "GATE-WEST-01",
    area: "西门",
    status: "启用",
    remark: "识别教师进出校园"
  },
  {
    id: "P003",
    pointNo: "MJ0003",
    name: "教师宿舍门禁",
    type: "宿舍",
    deviceCode: "DORM-TEACHER-01",
    area: "教师宿舍一层",
    status: "启用",
    remark: "坐班时段进入宿舍视为离岗"
  }
];

function makeAccess(
  id: string,
  teacherId: string,
  pointId: string,
  date: string,
  time: string,
  direction: "进入" | "离开",
  method: "刷脸" | "指纹",
  note = ""
): AccessRecord {
  return {
    id,
    teacherId,
    pointId,
    occurredAt: stamp(date, time),
    direction,
    method,
    result: "成功",
    confidence: method === "刷脸" ? 99 : undefined,
    note
  };
}

function buildSeedState(): TeacherDutyState {
  const today = formatDate();
  const yesterday = addDays(today, -1);
  const beforeYesterday = addDays(today, -2);
  const dailyRecords: DailyDutyRecord[] = [
    [
      "T001",
      "07:48",
      "在岗",
      "校内工作区域",
      "10:32",
      "学校西门门禁·进入",
      12,
      ["刷脸"],
      1
    ],
    [
      "T002",
      "08:06",
      "迟到",
      "校内工作区域",
      "08:06",
      "学校大门门禁·进入",
      0,
      ["指纹"],
      1
    ],
    [
      "T003",
      "07:55",
      "离岗",
      "校外",
      "10:02",
      "学校大门门禁·离开",
      38,
      ["刷脸"],
      1
    ],
    [
      "T004",
      "—",
      "有效例外",
      "护理实训楼",
      "—",
      "课表同步·正常上课",
      0,
      [],
      0,
      "正常上课"
    ],
    ["T005", "—", "未到岗", "未知", "—", "暂无门禁记录", 0, [], 1],
    [
      "T006",
      "07:43",
      "在岗",
      "校内工作区域",
      "07:43",
      "学校西门门禁·进入",
      0,
      ["指纹"],
      0
    ],
    [
      "T007",
      "07:52",
      "早退",
      "校外",
      "11:50",
      "学校西门门禁·离开",
      30,
      ["刷脸"],
      1
    ],
    [
      "T008",
      "—",
      "有效例外",
      "校外公务",
      "—",
      "OA 同步·出差",
      0,
      [],
      0,
      "出差"
    ],
    [
      "T009",
      "07:59",
      "在岗",
      "校内工作区域",
      "07:59",
      "学校大门门禁·进入",
      0,
      ["刷脸"],
      0
    ],
    ["T010", "—", "有效例外", "休假", "—", "请假系统同步", 0, [], 0, "已请假"],
    [
      "T011",
      "07:46",
      "在岗",
      "校内工作区域",
      "09:18",
      "学校大门门禁·进入",
      7,
      ["指纹"],
      0
    ],
    [
      "T012",
      "07:50",
      "离岗",
      "教师宿舍",
      "09:45",
      "教师宿舍门禁·进入",
      55,
      ["刷脸"],
      1
    ]
  ].map((row, index) => ({
    id: `DAY-${today}-${String(index + 1).padStart(3, "0")}`,
    date: today,
    teacherId: row[0] as string,
    schedule: `${defaultRule.startTime}-${defaultRule.endTime}`,
    firstArrival: row[1] as string,
    currentStatus: row[2] as DailyDutyRecord["currentStatus"],
    currentLocation: row[3] as string,
    latestAccessAt: row[4] as string,
    latestAccessLabel: row[5] as string,
    totalLeaveMinutes: row[6] as number,
    punchMethods: row[7] as DailyDutyRecord["punchMethods"],
    alertCount: row[8] as number,
    exceptionType: row[9] as DailyDutyRecord["exceptionType"]
  }));

  const accessRecords: AccessRecord[] = [
    makeAccess("AC001", "T001", "P001", today, "07:48", "进入", "刷脸"),
    makeAccess(
      "AC002",
      "T001",
      "P002",
      today,
      "10:20",
      "离开",
      "刷脸",
      "临时外出"
    ),
    makeAccess("AC003", "T001", "P002", today, "10:32", "进入", "刷脸"),
    makeAccess("AC004", "T002", "P001", today, "08:06", "进入", "指纹"),
    makeAccess("AC005", "T003", "P001", today, "07:55", "进入", "刷脸"),
    makeAccess("AC006", "T003", "P001", today, "10:02", "离开", "刷脸"),
    makeAccess("AC007", "T006", "P002", today, "07:43", "进入", "指纹"),
    makeAccess("AC008", "T007", "P002", today, "07:52", "进入", "刷脸"),
    makeAccess("AC009", "T007", "P002", today, "11:50", "离开", "刷脸"),
    makeAccess("AC010", "T009", "P001", today, "07:59", "进入", "刷脸"),
    makeAccess("AC011", "T011", "P001", today, "07:46", "进入", "指纹"),
    makeAccess("AC012", "T011", "P001", today, "09:11", "离开", "指纹"),
    makeAccess("AC013", "T011", "P001", today, "09:18", "进入", "指纹"),
    makeAccess("AC014", "T012", "P002", today, "07:50", "进入", "刷脸"),
    makeAccess("AC015", "T012", "P003", today, "09:45", "进入", "刷脸")
  ];
  accessRecords.push({
    id: "AC016",
    teacherId: "T005",
    pointId: "P001",
    occurredAt: stamp(today, "08:07"),
    direction: "进入",
    method: "刷脸",
    result: "失败",
    confidence: 62.4,
    note: "人脸相似度不足，未形成有效到岗记录"
  });

  const warnings: DutyWarning[] = [
    [
      "W001",
      "ZB001",
      "T001",
      today,
      "中途离岗",
      "一般",
      "10:31",
      12,
      "西门刷出后 12 分钟返回，超过允许离岗 10 分钟",
      "已处置",
      "公务外出",
      "临时到校门口领取教学材料，已核实",
      "教务管理员",
      "11:02"
    ],
    [
      "W002",
      "ZB002",
      "T002",
      today,
      "迟到",
      "一般",
      "08:06",
      6,
      "首次有效打卡时间为 08:06",
      "待核实",
      "",
      "",
      "",
      ""
    ],
    [
      "W003",
      "ZB003",
      "T003",
      today,
      "中途离岗",
      "重要",
      "10:13",
      38,
      "学校大门刷出后持续未返回",
      "待核实",
      "",
      "",
      "",
      ""
    ],
    [
      "W004",
      "ZB004",
      "T005",
      today,
      "未到岗",
      "重要",
      "08:10",
      0,
      "08:10 前无有效进校记录；08:07 刷脸识别失败",
      "待核实",
      "",
      "",
      "",
      ""
    ],
    [
      "W005",
      "ZB005",
      "T007",
      today,
      "早退",
      "重要",
      "11:50",
      30,
      "12:20 前从西门离校且未返回",
      "已处置",
      "门禁漏打/设备异常",
      "教师反馈从主门返回，值班人员已核实",
      "王老师",
      "12:35"
    ],
    [
      "W006",
      "ZB006",
      "T012",
      today,
      "中途离岗",
      "重要",
      "09:56",
      55,
      "进入教师宿舍后超过 10 分钟未离开",
      "待核实",
      "",
      "",
      "",
      ""
    ],
    [
      "W007",
      "ZB007",
      "T003",
      yesterday,
      "迟到",
      "一般",
      "08:09",
      9,
      "首次有效打卡时间为 08:09",
      "已处置",
      "确认违规",
      "教师已确认迟到",
      "教务管理员",
      "09:20"
    ],
    [
      "W008",
      "ZB008",
      "T011",
      beforeYesterday,
      "中途离岗",
      "一般",
      "09:40",
      18,
      "大门刷出后 18 分钟返回",
      "已处置",
      "正常上课",
      "临时前往实训楼授课，课表补同步",
      "教务管理员",
      "10:05"
    ]
  ].map((row, index) => ({
    id: row[0] as string,
    warningNo: `ZB-${String(new Date().getFullYear())}${String(index + 1).padStart(4, "0")}`,
    teacherId: row[2] as string,
    date: row[3] as string,
    type: row[4] as DutyWarning["type"],
    severity: row[5] as DutyWarning["severity"],
    triggeredAt: stamp(row[3] as string, row[6] as string),
    durationMinutes: row[7] as number,
    evidence: row[8] as string,
    status: row[9] as DutyWarning["status"],
    conclusion: row[10] as string,
    note: row[11] as string,
    handler: row[12] as string,
    handledAt: row[13] ? stamp(row[3] as string, row[13] as string) : ""
  }));

  const exceptions: DutyException[] = [
    {
      id: "EX001",
      teacherId: "T004",
      date: today,
      type: "正常上课",
      startTime: "08:00",
      endTime: "10:00",
      source: "教务课表",
      description: "护理实训 2601 班《基础护理学》"
    },
    {
      id: "EX002",
      teacherId: "T008",
      date: today,
      type: "出差",
      startTime: "08:00",
      endTime: "12:20",
      source: "OA 审批",
      description: "参加省级护理技能竞赛培训"
    },
    {
      id: "EX003",
      teacherId: "T010",
      date: today,
      type: "已请假",
      startTime: "08:00",
      endTime: "12:20",
      source: "请假系统",
      description: "病假半天，审批已通过"
    }
  ];

  return {
    version: STATE_VERSION,
    rule: clone(defaultRule),
    points: clone(defaultPoints),
    teachers: clone(teachers),
    dailyRecords,
    accessRecords,
    warnings,
    exceptions
  };
}

function loadState() {
  if (typeof window === "undefined") return buildSeedState();
  try {
    const cached = window.localStorage.getItem(STORAGE_KEY);
    if (!cached) return buildSeedState();
    const parsed = JSON.parse(cached) as TeacherDutyState;
    if (parsed.version !== STATE_VERSION) return buildSeedState();
    return parsed;
  } catch {
    return buildSeedState();
  }
}

/* ══════════════════════════════════════════════════════════════════════════
 * 真实后端接线（批次 P1-3 · S-4）
 *
 * 说明：
 * - 页面上的「坐班规则 / 门禁点位 / 打卡流水 / 日汇总 / 预警」全部来自后端
 *   `/api/education/duty/*` 与通用 `/api/education/list`（实体 `dutyRule` / `accessPoint`）；
 * - `buildSeedState()` 仍保留，仅作为**接口不可用时的兜底展示**（例如后端未启动），
 *   不再作为数据来源，也不再向 localStorage 写业务数据；
 * - 打卡数据只有「手工录入」与「模板批量导入」两个入口，**不做门禁厂商协议对接**。
 * ══════════════════════════════════════════════════════════════════════════ */

/** 后端字典编码 → 页面中文枚举。 */
const DUTY_STATUS_LABEL: Record<string, DailyDutyRecord["currentStatus"]> = {
  on_duty: "在岗",
  left: "离岗",
  late: "迟到",
  absent: "未到岗",
  early_leave: "早退",
  exempt: "有效例外",
  finished: "已结束"
};
const WARNING_TYPE_LABEL: Record<string, DutyWarning["type"]> = {
  late: "迟到",
  absent: "未到岗",
  temporary_leave: "中途离岗",
  early_leave: "早退"
};
const SEVERITY_LABEL: Record<string, DutyWarning["severity"]> = {
  normal: "一般",
  major: "重要"
};
const WARNING_STATUS_LABEL: Record<string, DutyWarning["status"]> = {
  pending: "待核实",
  handled: "已处置"
};
const DIRECTION_LABEL: Record<string, AccessRecord["direction"]> = {
  enter: "进入",
  leave: "离开"
};
const METHOD_LABEL: Record<string, AccessRecord["method"]> = {
  face: "刷脸",
  fingerprint: "指纹",
  card: "刷卡",
  manual: "手工"
};
const RESULT_LABEL: Record<string, AccessRecord["result"]> = {
  success: "成功",
  fail: "失败"
};
const EXCEPTION_LABEL: Record<string, DutyException["type"]> = {
  normal_teaching: "正常上课",
  leave: "已请假",
  business_trip: "出差",
  official_out: "公务外出"
};
const POINT_TYPE_LABEL: Record<string, AccessPoint["type"]> = {
  gate: "校门",
  dorm: "宿舍",
  teaching: "教学楼",
  other: "其他"
};
const POINT_TYPE_CODE: Record<string, string> = {
  校门: "gate",
  宿舍: "dorm",
  教学楼: "teaching",
  其他: "other"
};
const DIRECTION_CODE: Record<string, string> = { 进入: "enter", 离开: "leave" };
const METHOD_CODE: Record<string, string> = {
  刷脸: "face",
  指纹: "fingerprint",
  刷卡: "card",
  手工: "manual"
};
const RESULT_CODE: Record<string, string> = { 成功: "success", 失败: "fail" };
const EXCEPTION_CODE: Record<string, string> = {
  正常上课: "normal_teaching",
  已请假: "leave",
  出差: "business_trip",
  公务外出: "official_out"
};

/** 打卡时间（后端返回 `YYYY-MM-DD HH:mm`）→ 页面用的 `YYYY-MM-DD HH:mm`。 */
function toPageStamp(value: string | null | undefined) {
  if (!value) return "";
  return value.length >= 16 ? value.slice(0, 16) : value;
}

/** 页面用的 `YYYY-MM-DD HH:mm` → 后端入参。 */
function toApiStamp(value: string) {
  if (!value) return "";
  return value.length === 16 ? `${value}:00` : value;
}

let dutyRuleId: string | null = null;
let dutyPointIds: Record<string, string> = {};

/** 后端 `page_size` 上限为 100（`app/db/pagination.py`），超过会直接 422。
 *  门禁点位数量有限，按上限取即可；**教师不能这么干**（人数会超过 100，见下）。 */
const PAGE_SIZE_MAX = 100;

/** 教师单页条数：教师总数会超过后端单页上限，下拉与列表一律走 `/duty/teachers` 真分页。 */
export const TEACHER_PAGE_SIZE = 20;

/** 教师下拉的目录态：当前页、总数、部门选项与「还有下一页」。 */
export const dutyTeacherDirectory = reactive({
  items: [] as DutyTeacher[],
  departments: [] as string[],
  departmentOptions: [] as Array<{ id: string; name: string }>,
  keyword: "",
  page: 1,
  pageSize: TEACHER_PAGE_SIZE,
  total: 0,
  hasMore: false,
  loading: false
});

/** 预警与打卡流水的分页态（后端真分页，别再用写死的 `page_size: 10` 拉一页了事）。 */
export const dutyWarningPager = reactive({ page: 1, pageSize: 20, total: 0 });
export const dutyAccessPager = reactive({ page: 1, pageSize: 20, total: 0 });

/**
 * 预警计数：徽标与「今日概览」一律用**分页接口的 total**，
 * 不能再数 `teacherDutyState.warnings`——分页后它只有当前页那几条。
 */
export const dutyWarningPending = ref(0); // 全部待核实
export const dutyWarningTodayTotal = ref(0); // 今日预警总数
export const dutyWarningTodayPending = ref(0); // 今日待核实

/**
 * 看板下发的「今天」与「今日应坐班教师数」。
 *
 * 「今天」一律以**后端业务日期**为准：浏览器本地时钟可能与服务器不一致，
 * 用本地日期去过滤日汇总会整页落空。`expectedToday` 由后端按「当天命中生效
 * 坐班规则的教师数」实时算出来，不依赖当天是否已经重算过。
 */
export const dutyToday = ref(formatDate());
export const dutyExpectedToday = ref(0);

/** 三个计数各发一次 `page_size: 1` 的分页查询，只读 `total`（不取明细）。 */
export async function loadWarningCounts() {
  const day = formatDate();
  const [pendingRes, todayRes, todayPendingRes] = await Promise.all([
    listDutyWarnings({ page: 1, page_size: 1, status_code: "pending" }),
    listDutyWarnings({ page: 1, page_size: 1, date_from: day, date_to: day }),
    listDutyWarnings({
      page: 1,
      page_size: 1,
      status_code: "pending",
      date_from: day,
      date_to: day
    })
  ]);
  dutyWarningPending.value = Number(pendingRes?.data?.total || 0);
  dutyWarningTodayTotal.value = Number(todayRes?.data?.total || 0);
  dutyWarningTodayPending.value = Number(todayPendingRes?.data?.total || 0);
}

/** 列表行里自带的教师姓名/工号缓存：教师不在首页时，界面仍要显示得出来。 */
const teacherRefCache = new Map<string, DutyTeacher>();

/** 把列表行自带的教师姓名 / 工号 / 部门补进缓存（列表接口现在直接带回部门）。 */
function cacheTeacherRef(
  teacherId: unknown,
  teacherNo: unknown,
  teacherName: unknown,
  departmentName?: unknown,
  orgId?: unknown
) {
  const id = String(teacherId || "");
  if (!id) return;
  const department = String(departmentName || "");
  const known = teacherRefCache.get(id);
  if (known) {
    if (!known.department && department) known.department = department;
    if (orgId) known.orgId = String(orgId);
    return;
  }
  teacherRefCache.set(id, {
    id,
    orgId: orgId ? String(orgId) : undefined,
    employeeNo: String(teacherNo || ""),
    name: String(teacherName || ""),
    department,
    subject: "",
    active: true
  });
}

/** 目录 + 行内引用 → `teacherDutyState.teachers`（只用于显示，不参与分页）。 */
function syncTeacherCache() {
  const merged = new Map<string, DutyTeacher>();
  for (const item of dutyTeacherDirectory.items)
    merged.set(item.id, { ...item });
  for (const item of teacherRefCache.values()) {
    const known = merged.get(item.id);
    if (!known) {
      merged.set(item.id, { ...item });
      continue;
    }
    if (!known.name) known.name = item.name;
    if (!known.department) known.department = item.department;
    if (!known.orgId) known.orgId = item.orgId;
  }
  teacherDutyState.teachers = Array.from(merged.values());
}

/** 写入一页教师数据（首页整段替换，后续页追加去重）。 */
function applyTeacherPage(page?: {
  items?: any[];
  departments?: Array<{ id: string; name: string }>;
  total?: number;
  page?: number;
  page_size?: number;
}) {
  if (!page) return;
  dutyTeacherDirectory.page = Number(page.page || 1);
  dutyTeacherDirectory.pageSize = Number(page.page_size || TEACHER_PAGE_SIZE);
  dutyTeacherDirectory.total = Number(page.total || 0);
  dutyTeacherDirectory.departmentOptions = page.departments || [];
  dutyTeacherDirectory.departments = (page.departments || [])
    .map(row => String(row?.name || ""))
    .filter(Boolean);
  dutyTeacherDirectory.hasMore =
    dutyTeacherDirectory.page * dutyTeacherDirectory.pageSize <
    dutyTeacherDirectory.total;
  const incoming: DutyTeacher[] = (page.items || []).map(row => ({
    id: String(row.id),
    orgId: String(row.org_id || ""),
    employeeNo: String(row.teacher_no || ""),
    name: String(row.full_name || row.teacher_no || ""),
    department: String(row.department_name || ""),
    subject: "",
    active: true
  }));
  if (dutyTeacherDirectory.page <= 1) dutyTeacherDirectory.items = incoming;
  else {
    const known = new Set(dutyTeacherDirectory.items.map(item => item.id));
    dutyTeacherDirectory.items.push(
      ...incoming.filter(item => !known.has(item.id))
    );
  }
  syncTeacherCache();
}

/** 远程搜索教师：`keyword` 变化时从第一页重取；`append` 为真时追加下一页（下拉滚动加载）。 */
export async function loadDutyTeachers(options?: {
  keyword?: string;
  page?: number;
  pageSize?: number;
}) {
  const keyword = options?.keyword ?? dutyTeacherDirectory.keyword;
  const page = options?.page ?? 1;
  const pageSize = options?.pageSize ?? TEACHER_PAGE_SIZE;
  if (dutyTeacherDirectory.loading) return dutyTeacherDirectory.items;
  dutyTeacherDirectory.loading = true;
  dutyTeacherDirectory.keyword = keyword || "";
  try {
    const res = await listDutyTeachers({
      page,
      page_size: pageSize,
      ...(keyword ? { keyword } : {})
    });
    applyTeacherPage(res?.data);
    return dutyTeacherDirectory.items;
  } finally {
    dutyTeacherDirectory.loading = false;
  }
}

/** 下拉滚动到底时调用：还有下一页就追加一页。 */
export async function loadMoreDutyTeachers() {
  if (!dutyTeacherDirectory.hasMore || dutyTeacherDirectory.loading) return;
  await loadDutyTeachers({
    keyword: dutyTeacherDirectory.keyword,
    page: dutyTeacherDirectory.page + 1,
    pageSize: dutyTeacherDirectory.pageSize
  });
}

/** 从后端拉取坐班全量数据并灌进 `teacherDutyState`（脏数据不做合并，整段替换）。 */
export async function hydrateTeacherDuty(month?: string) {
  const [optionsRes, teacherRes] = await Promise.all([
    getDutyOptions(),
    // 教师走真分页：人数会超过单页上限，部门选项随这一页一起回来（与页数无关）
    listDutyTeachers({ page: 1, page_size: TEACHER_PAGE_SIZE })
  ]);
  applyTeacherPage(teacherRes?.data);
  dutyRuleOrganizations.splice(
    0,
    dutyRuleOrganizations.length,
    ...(optionsRes?.data?.organizations || [])
  );
  const teacherOrgIds = [
    ...new Set((optionsRes?.data?.teachers || []).map(row => row.org_id))
  ];
  if (!dutyRuleId && teacherOrgIds.length === 1)
    teacherDutyState.rule.orgId = teacherOrgIds[0];

  // 坐班规则：取生效中的第一条（同一组织允许有历史规则）
  const ruleRes = await getEduList({
    entity: "dutyRule",
    page: 1,
    pageSize: 50
  });
  const rules: any[] = ruleRes?.data?.list || [];
  const activeRule =
    rules.find(row => row.is_active !== false && !row.effective_to) || rules[0];
  if (activeRule) {
    dutyRuleId = String(activeRule.id);
    Object.assign(teacherDutyState.rule, {
      orgId: String(activeRule.org_id || ""),
      effectiveFrom: String(activeRule.effective_from || ""),
      effectiveTo: String(activeRule.effective_to || ""),
      startTime: String(activeRule.start_time || "").slice(0, 5) || "08:00",
      endTime: String(activeRule.end_time || "").slice(0, 5) || "12:20",
      lateTime: String(activeRule.late_after_time || "").slice(0, 5) || "08:00",
      absentTime:
        String(activeRule.absent_after_time || "").slice(0, 5) || "08:10",
      earlyLeaveTime:
        String(activeRule.early_leave_before_time || "").slice(0, 5) || "12:00",
      ruleNo: activeRule.rule_no ? String(activeRule.rule_no) : "",
      allowedLeaveMinutes: Number(activeRule.allowed_leave_minutes ?? 10),
      enableLate: activeRule.enable_late !== false,
      enableAbsent: activeRule.enable_absent !== false,
      enableTemporaryLeave: activeRule.enable_temporary_leave !== false,
      enableEarlyLeave: activeRule.enable_early_leave !== false,
      updatedAt: toPageStamp(activeRule.updated_at_display || activeRule.updated_at).replace("T", " "),
      updatedBy: String(activeRule.updated_by_name || "暂无更新人")
    } satisfies Partial<DutyRule>);
  }

  // 门禁点位：通用 CRUD 拿全字段（`/duty/options` 只有精简字段）
  const pointRes = await getEduList({
    entity: "accessPoint",
    page: 1,
    pageSize: PAGE_SIZE_MAX
  });
  const pointRows: any[] = pointRes?.data?.list || [];
  dutyPointIds = {};
  teacherDutyState.points = pointRows.map(row => {
    const id = String(row.id);
    dutyPointIds[id] = id;
    return {
      id,
      pointNo: String(row.point_no || ""),
      name: String(row.point_name || ""),
      type: POINT_TYPE_LABEL[String(row.point_type_code)] || "其他",
      deviceCode: String(row.device_code || ""),
      area: String(row.area_name || ""),
      status: row.is_active === false ? "停用" : "启用",
      remark: String(row.remark || "")
    };
  });

  await refreshDailyAndWarnings(month);
  return true;
}

/** 详情抽屉专用：某教师某天的预警（按 teacher_id + 日期查，与列表分页无关）。 */
export const dutyDetailWarnings = ref<DutyWarning[]>([]);

/** 预警行 → 页面结构（列表分页与详情查询共用）。 */
function mapWarning(row: any): DutyWarning {
  cacheTeacherRef(
    row.teacher_id,
    row.teacher_no,
    row.teacher_name,
    row.department_name
  );
  return {
    id: String(row.id),
    warningNo: String(row.warning_no || ""),
    teacherId: String(row.teacher_id),
    date: String(row.duty_date),
    type: WARNING_TYPE_LABEL[String(row.warning_type_code)] || "迟到",
    severity: SEVERITY_LABEL[String(row.severity_code)] || "一般",
    triggeredAt: toPageStamp(row.triggered_at),
    durationMinutes: Number(row.duration_minutes || 0),
    evidence: String(row.evidence || ""),
    status: WARNING_STATUS_LABEL[String(row.status_code)] || "待核实",
    conclusion: String(row.conclusion || ""),
    note: String(row.remark || ""),
    handler: String(row.handler_name || ""),
    handledAt: toPageStamp(row.handled_at)
  };
}

/** 预警列表：后端真分页，总条数回写 `dutyWarningPager`。 */
export const dutyWarningFilters = reactive<Record<string, any>>({});
let warningRequest = 0;
export async function loadDutyWarningsPage(
  page = dutyWarningPager.page,
  pageSize = dutyWarningPager.pageSize,
  filters?: Record<string, any>
) {
  if (filters) {
    for (const key of Object.keys(dutyWarningFilters))
      delete dutyWarningFilters[key];
    Object.assign(dutyWarningFilters, filters);
  }
  const request = ++warningRequest;
  const data = (
    await listDutyWarnings({ ...dutyWarningFilters, page, page_size: pageSize })
  )?.data;
  if (request !== warningRequest) return;
  dutyWarningPager.page = Number(data?.page || page);
  dutyWarningPager.pageSize = Number(data?.page_size || pageSize);
  dutyWarningPager.total = Number(data?.total || 0);
  (data?.items || []).forEach(row =>
    cacheTeacherRef(
      row.teacher_id,
      row.teacher_no,
      row.teacher_name,
      row.department_name
    )
  );
  teacherDutyState.warnings = (data?.items || []).map(mapWarning);
  syncTeacherCache();
}

/**
 * 详情抽屉里的「某教师某天的预警」：按 `teacher_id` + 日期单独查，
 * 不受列表分页影响（分页后 `teacherDutyState.warnings` 只有当前页）。
 */
export async function loadDutyWarningsOf(teacherId: string, dutyDate: string) {
  const data = (
    await listDutyWarnings({
      page: 1,
      page_size: PAGE_SIZE_MAX,
      teacher_id: teacherId,
      date_from: dutyDate,
      date_to: dutyDate
    })
  )?.data;
  (data?.items || []).forEach(row =>
    cacheTeacherRef(
      row.teacher_id,
      row.teacher_no,
      row.teacher_name,
      row.department_name
    )
  );
  dutyDetailWarnings.value = (data?.items || []).map(mapWarning);
  syncTeacherCache();
}

/** 打卡流水：后端真分页，总条数回写 `dutyAccessPager`。 */
export const dutyAccessFilters = reactive<Record<string, any>>({});
let accessRequestVersion = 0;

export async function exportDutyAccessRecords(filters?: Record<string, any>) {
  await saveExcelBlob(
    await exportAccessEvents({ ...(filters || dutyAccessFilters) }),
    "教师打卡流水"
  );
}

export async function loadDutyAccessPage(
  page = dutyAccessPager.page,
  pageSize = dutyAccessPager.pageSize,
  filters?: Record<string, any>
) {
  const version = ++accessRequestVersion;
  if (filters) {
    Object.keys(dutyAccessFilters).forEach(
      key => delete dutyAccessFilters[key]
    );
    Object.assign(dutyAccessFilters, filters);
  }
  const data = (
    await listAccessEvents({ ...dutyAccessFilters, page, page_size: pageSize })
  )?.data;
  if (version !== accessRequestVersion) return;
  dutyAccessPager.page = Number(data?.page || page);
  dutyAccessPager.pageSize = Number(data?.page_size || pageSize);
  dutyAccessPager.total = Number(data?.total || 0);
  (data?.items || []).forEach(row =>
    cacheTeacherRef(
      row.teacher_id,
      row.teacher_no,
      row.teacher_name,
      row.department_name
    )
  );
  teacherDutyState.accessRecords = (data?.items || []).map(row => ({
    id: String(row.id),
    teacherId: String(row.teacher_id),
    pointId: row.point_id ? String(row.point_id) : "",
    occurredAt: toPageStamp(row.occurred_at),
    direction: DIRECTION_LABEL[String(row.direction_code)] || "进入",
    method: METHOD_LABEL[String(row.method_code)] || "手工",
    result: RESULT_LABEL[String(row.result_code)] || "成功",
    confidence: row.confidence ?? undefined,
    note: String(row.note || "")
  }));
  syncTeacherCache();
}

/** 拉取当月日汇总、预警与打卡流水。 */
async function refreshDailyAndWarnings(month?: string) {
  const currentMonth = month || formatMonth();
  const dashboardRes = await getDutyDashboard({
    month_start: `${currentMonth}-01`
  });
  const dashboard = dashboardRes?.data || ({} as any);
  // 业务日期与「今日应坐班」口径都以后端为准（见 `dutyToday` 的注释）
  if (dashboard.today) dutyToday.value = String(dashboard.today);
  dutyExpectedToday.value = Number(dashboard?.summary?.expected_today ?? 0);
  // 月汇总包含全量授权教师引用，补齐教师下拉第一页以外及尚未重算的教师归属。
  (dashboard.monthly || []).forEach(row =>
    cacheTeacherRef(row.teacher_id, row.teacher_no, row.teacher_name, row.department_name, row.org_id)
  );
  (dashboard.daily || []).forEach(row =>
    cacheTeacherRef(
      row.teacher_id,
      row.teacher_no,
      row.teacher_name,
      row.department_name,
      row.org_id
    )
  );

  teacherDutyState.dailyRecords = (dashboard.daily || []).map(row => ({
    id: `DAY-${row.duty_date}-${row.teacher_id}`,
    date: String(row.duty_date),
    teacherId: String(row.teacher_id),
    schedule: `${teacherDutyState.rule.startTime}-${teacherDutyState.rule.endTime}`,
    firstArrival: row.first_in_at
      ? toPageStamp(row.first_in_at).slice(11, 16)
      : "—",
    currentStatus: DUTY_STATUS_LABEL[String(row.status_code)] || "未到岗",
    currentLocation: "—",
    latestAccessAt: row.last_out_at
      ? toPageStamp(row.last_out_at).slice(11, 16)
      : "—",
    latestAccessLabel: "来自坐班汇总",
    totalLeaveMinutes: Number(row.leave_minutes || 0),
    punchMethods: [],
    alertCount: Number(row.warning_count || 0),
    exceptionType: row.exception_type_code
      ? EXCEPTION_LABEL[String(row.exception_type_code)]
      : undefined
  }));

  teacherDutyState.exceptions = teacherDutyState.dailyRecords
    .filter(row => row.exceptionType)
    .map(row => ({
      id: `EXC-${row.date}-${row.teacherId}`,
      teacherId: row.teacherId,
      date: row.date,
      type: row.exceptionType as DutyException["type"],
      startTime: teacherDutyState.rule.startTime,
      endTime: teacherDutyState.rule.endTime,
      source: "坐班汇总",
      description: "来自坐班日汇总的有效例外"
    }));

  syncTeacherCache();
  // 预警与打卡流水各回第一页（总数由两个 pager 记录），计数单独走分页接口的 total
  await Promise.all([
    loadDutyWarningsPage(1),
    loadDutyAccessPage(1),
    loadWarningCounts()
  ]);
}

export const teacherDutyState = reactive<TeacherDutyState>(loadState());
export const dutyRuleOrganizations = reactive<
  Array<{ id: string; org_name: string }>
>([]);

export async function saveDutyRule(rule: DutyRule) {
  const payload: Record<string, any> = {
    org_id: rule.orgId || undefined,
    id: dutyRuleId || undefined,
    // 留空时后端按 ZB#### 自动取号
    ...(rule.ruleNo ? { rule_no: rule.ruleNo } : {}),
    rule_name: `坐班规则 ${rule.startTime}-${rule.endTime}`,
    start_time: `${rule.startTime}:00`,
    end_time: `${rule.endTime}:00`,
    late_after_time: `${rule.lateTime}:00`,
    absent_after_time: `${rule.absentTime}:00`,
    // 后端 DutyRuleCreate 必填，且必须 ≤ 坐班结束时间
    early_leave_before_time: `${rule.earlyLeaveTime || rule.endTime}:00`,
    allowed_leave_minutes: rule.allowedLeaveMinutes,
    enable_late: rule.enableLate,
    enable_absent: rule.enableAbsent,
    enable_temporary_leave: rule.enableTemporaryLeave,
    enable_early_leave: rule.enableEarlyLeave,
    is_active: true
  };
  payload.effective_from = rule.effectiveFrom || formatDate();
  payload.effective_to = rule.effectiveTo || null;
  await saveDutyEntity("dutyRule", payload);
  await hydrateTeacherDuty();
}

export async function saveAccessPoint(point: Partial<AccessPoint>) {
  const payload: Record<string, any> = {
    id: point.id || undefined,
    point_name: point.name,
    point_type_code: POINT_TYPE_CODE[String(point.type)] || "other",
    device_code: point.deviceCode,
    area_name: point.area,
    remark: point.remark,
    is_active: point.status !== "停用"
  };
  await saveDutyEntity("accessPoint", payload);
  await hydrateTeacherDuty();
}

export async function handleDutyWarning(
  id: string,
  values: { conclusion: string; note: string }
) {
  await handleDutyWarningApi(id, {
    conclusion: values.conclusion,
    remark: values.note
  });
  await refreshDailyAndWarnings();
  return true;
}

export async function addAccessRecord(values: Omit<AccessRecord, "id">) {
  await createAccessEvent({
    teacher_id: values.teacherId,
    point_id: values.pointId || null,
    occurred_at: toApiStamp(values.occurredAt),
    direction_code: DIRECTION_CODE[values.direction] || "enter",
    method_code: METHOD_CODE[values.method] || "manual",
    result_code: RESULT_CODE[values.result] || "success",
    // 后端 `confidence` 是 0-100 的整数：入库前取整，别把 98.8 这类小数送过去
    confidence:
      values.confidence == null ? null : Math.round(values.confidence),
    note: values.note || null
  });
  await refreshDailyAndWarnings();
}

/** 作废一条打卡流水（软删）。 */
export async function removeAccessRecord(id: string) {
  await deleteAccessEvent(id);
  await refreshDailyAndWarnings();
}

/**
 * 下载打卡批量导入模板（xlsx）。
 * 模板列由后端 `build_template()` 固定，改列即导入失败——不要自己另做一份表头。
 */
export async function downloadDutyAccessTemplate() {
  const blob = await downloadAccessImportTemplate();
  await saveExcelBlob(blob as unknown as Blob, "坐班打卡导入模板");
}

/**
 * 批量导入门禁打卡（xlsx / csv）。
 * 后端按 `external_no` 幂等，重复行计入 `skipped` 而不是报错。
 */
export async function importDutyAccessFile(
  file: File,
  allowUpdateExisting = false
) {
  const res = await importAccessEvents(file, allowUpdateExisting);
  if (res?.code !== 0 || !res.data) {
    throw new Error(res?.message || "导入失败：服务器未返回导入结果");
  }
  return res.data;
}

/** 重算某段日期的坐班日汇总与预警。 */
export async function recomputeDutyRange(dateFrom: string, dateTo: string) {
  const summary = await recomputeDuty({ date_from: dateFrom, date_to: dateTo });
  await refreshDailyAndWarnings();
  return summary?.data;
}

/** 登记 / 撤销某教师某天的有效例外（立刻重算该天）。 */
export async function setDutyExceptionForDay(
  teacherId: string,
  dutyDate: string,
  exceptionType?: DutyException["type"] | null
) {
  await setDutyException({
    teacher_id: teacherId,
    duty_date: dutyDate,
    exception_type_code: exceptionType ? EXCEPTION_CODE[exceptionType] : null
  });
  await refreshDailyAndWarnings();
}

/** 名字保留：语义已从「重置演示数据」改为「重新从服务端加载」。 */
export async function resetTeacherDutyState() {
  await hydrateTeacherDuty();
}

const weekdayLabels = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

/** 坐班日汇总状态 → 历史明细的「结果」列（在岗/已结束都算正常）。 */
const DAILY_TO_STAT_STATUS: Record<string, TeacherDailyStat["status"]> = {
  在岗: "正常",
  已结束: "正常",
  有效例外: "有效例外",
  迟到: "迟到",
  离岗: "离岗",
  未到岗: "未到岗",
  早退: "早退"
};

export function getTeacherDailyStats(
  teacherId: string,
  month: string
): TeacherDailyStat[] {
  const [year, monthNumber] = month.split("-").map(Number);
  const lastDay = new Date(year, monthNumber, 0).getDate();
  const now = new Date();
  const maxDay =
    year === now.getFullYear() && monthNumber === now.getMonth() + 1
      ? Math.min(lastDay, now.getDate())
      : lastDay;
  const byDate = new Map(
    teacherDutyState.dailyRecords
      .filter(
        item => item.teacherId === teacherId && item.date.startsWith(month)
      )
      .map(item => [item.date, item])
  );
  const warningsByDate = new Map<string, string[]>();
  teacherDutyState.warnings
    .filter(item => item.teacherId === teacherId && item.date.startsWith(month))
    .forEach(item => {
      const list = warningsByDate.get(item.date) || [];
      list.push(item.type);
      warningsByDate.set(item.date, list);
    });
  const rows: TeacherDailyStat[] = [];
  for (let day = 1; day <= maxDay; day += 1) {
    const dateValue = new Date(year, monthNumber - 1, day);
    const weekday = dateValue.getDay();
    if (weekday === 0 || weekday === 6) continue;
    const date = `${month}-${pad(day)}`;
    const record = byDate.get(date);
    if (!record) {
      // 后端没有这一天的坐班汇总（多半是还没重算）——如实显示「未登记」，不再编造数据
      rows.push({
        date,
        weekday: weekdayLabels[weekday],
        status: "未登记",
        firstArrival: "—",
        lastDeparture: "—",
        leaveMinutes: 0,
        warning: "—",
        exception: "—"
      });
      continue;
    }
    rows.push({
      date,
      weekday: weekdayLabels[weekday],
      status: DAILY_TO_STAT_STATUS[record.currentStatus] || "未登记",
      firstArrival: record.firstArrival,
      lastDeparture: record.latestAccessAt,
      leaveMinutes: record.totalLeaveMinutes,
      warning: (warningsByDate.get(date) || []).join("、") || "—",
      exception: record.exceptionType || "—"
    });
  }
  return rows.reverse();
}

export function getMonthlyStats(month: string): TeacherMonthlyStat[] {
  return teacherDutyState.teachers
    .filter(item => item.active)
    .map(teacher => {
      const rows = getTeacherDailyStats(teacher.id, month);
      const registered = rows.filter(item => item.status !== "未登记");
      const count = (value: string) =>
        registered.filter(item => item.status === value).length;
      const exceptionDays = count("有效例外");
      const normalDays = count("正常");
      return {
        teacherId: teacher.id,
        month,
        requiredDays: registered.length,
        normalDays,
        lateCount: count("迟到"),
        absentCount: count("未到岗"),
        temporaryLeaveCount: count("离岗"),
        earlyLeaveCount: count("早退"),
        exceptionDays,
        leaveMinutes: registered.reduce(
          (sum, item) => sum + item.leaveMinutes,
          0
        ),
        attendanceRate: registered.length
          ? Number(
              (
                ((normalDays + exceptionDays) / registered.length) *
                100
              ).toFixed(1)
            )
          : 0
      };
    });
}
