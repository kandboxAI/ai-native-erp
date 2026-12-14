export type DutyStatus =
  "在岗" | "离岗" | "迟到" | "未到岗" | "早退" | "有效例外" | "已结束";

export type WarningType = "迟到" | "未到岗" | "中途离岗" | "早退";
export type WarningStatus = "待核实" | "已处置";
export type AccessDirection = "进入" | "离开";
export type AccessMethod = "刷脸" | "指纹" | "刷卡" | "手工";
export type ExceptionType = "正常上课" | "已请假" | "出差" | "公务外出";

export interface DutyRule {
  orgId?: string;
  effectiveFrom?: string;
  effectiveTo?: string;
  startTime: string;
  endTime: string;
  lateTime: string;
  absentTime: string;
  /** 早退判定时间：早于此时间离校且未返回记为早退（后端必填）。 */
  earlyLeaveTime: string;
  /** 规则编号：留空时后端自动生成（ZB####）。 */
  ruleNo?: string;
  allowedLeaveMinutes: number;
  enableLate: boolean;
  enableAbsent: boolean;
  enableTemporaryLeave: boolean;
  enableEarlyLeave: boolean;
  updatedAt: string;
  updatedBy: string;
}

export interface AccessPoint {
  id: string;
  /** 点位编号（`point_no`）。导入打卡模板的「点位编号」列要填这个值，不是设备编码。 */
  pointNo: string;
  name: string;
  type: "校门" | "宿舍" | "教学楼" | "其他";
  deviceCode: string;
  area: string;
  status: "启用" | "停用";
  remark: string;
}

export interface DutyTeacher {
  id: string;
  orgId?: string;
  employeeNo: string;
  name: string;
  department: string;
  subject: string;
  active: boolean;
}

export interface DutyException {
  id: string;
  teacherId: string;
  date: string;
  type: ExceptionType;
  startTime: string;
  endTime: string;
  source: string;
  description: string;
}

export interface DailyDutyRecord {
  id: string;
  date: string;
  teacherId: string;
  schedule: string;
  firstArrival: string;
  currentStatus: DutyStatus;
  currentLocation: string;
  latestAccessAt: string;
  latestAccessLabel: string;
  totalLeaveMinutes: number;
  punchMethods: AccessMethod[];
  alertCount: number;
  exceptionType?: ExceptionType;
}

export interface AccessRecord {
  id: string;
  teacherId: string;
  pointId: string;
  occurredAt: string;
  direction: AccessDirection;
  method: AccessMethod;
  result: "成功" | "失败";
  confidence?: number;
  note: string;
}

export interface DutyWarning {
  id: string;
  warningNo: string;
  teacherId: string;
  date: string;
  type: WarningType;
  severity: "一般" | "重要";
  triggeredAt: string;
  durationMinutes: number;
  evidence: string;
  status: WarningStatus;
  conclusion: string;
  note: string;
  handler: string;
  handledAt: string;
}

export interface TeacherMonthlyStat {
  teacherId: string;
  month: string;
  requiredDays: number;
  normalDays: number;
  lateCount: number;
  absentCount: number;
  temporaryLeaveCount: number;
  earlyLeaveCount: number;
  exceptionDays: number;
  leaveMinutes: number;
  attendanceRate: number;
}

export interface TeacherDailyStat {
  date: string;
  weekday: string;
  status: DutyStatus | "正常" | "未登记";
  firstArrival: string;
  lastDeparture: string;
  leaveMinutes: number;
  warning: string;
  exception: string;
}

export interface TeacherDutyState {
  version: number;
  rule: DutyRule;
  points: AccessPoint[];
  teachers: DutyTeacher[];
  dailyRecords: DailyDutyRecord[];
  accessRecords: AccessRecord[];
  warnings: DutyWarning[];
  exceptions: DutyException[];
}
