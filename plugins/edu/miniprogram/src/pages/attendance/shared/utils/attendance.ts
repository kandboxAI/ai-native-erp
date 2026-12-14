import type {
  AttendanceException,
  AttendanceRecord,
  CampusRequest
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

export const ATTENDANCE_RULES = {
  checkInStart: "06:30",
  checkInEnd: "08:10",
  checkOutStart: "16:00",
  checkOutEnd: "20:30",
  campusRadius: 500
} as const;

export type PunchAction = "in" | "out";

export interface PunchContext {
  action: PunchAction | null;
  available: boolean;
  title: string;
  description: string;
  attendanceDay: boolean;
  onLeave: boolean;
}

export function minuteOfDay(date: Date) {
  return date.getHours() * 60 + date.getMinutes();
}

export function isScheduledAttendanceDay(date: Date) {
  const day = date.getDay();
  return day >= 1 && day <= 5;
}

export function isApprovedLeaveForDate(
  requests: CampusRequest[],
  studentId: string,
  day: string
) {
  return requests.some(
    request =>
      request.kind === "leave" &&
      request.studentId === studentId &&
      ["已批准", "待销假确认"].includes(request.status) &&
      Boolean(request.startDate && request.endDate) &&
      day >= request.startDate! &&
      day <= request.endDate!
  );
}

export function dateKeysInRange(start: string, end: string) {
  const result: string[] = [];
  const current = new Date(`${start}T00:00:00`);
  const last = new Date(`${end}T00:00:00`);
  if (
    Number.isNaN(current.getTime()) ||
    Number.isNaN(last.getTime()) ||
    current > last
  )
    return result;
  while (current <= last) {
    const year = current.getFullYear();
    const month = String(current.getMonth() + 1).padStart(2, "0");
    const day = String(current.getDate()).padStart(2, "0");
    result.push(`${year}-${month}-${day}`);
    current.setDate(current.getDate() + 1);
  }
  return result;
}

export function resolveAttendanceStatus(exceptions: AttendanceException[]) {
  if (exceptions.includes("缺卡")) return "缺卡" as const;
  if (exceptions.includes("早退")) return "早退" as const;
  if (exceptions.includes("迟到")) return "迟到" as const;
  return "正常" as const;
}

export function getPunchContext(options: {
  now: Date;
  record?: AttendanceRecord;
  attendanceDay: boolean;
  onLeave: boolean;
  isStudent: boolean;
}): PunchContext {
  const { now, record, attendanceDay, onLeave, isStudent } = options;
  if (!isStudent) {
    return {
      action: null,
      available: false,
      title: "仅学生本人可以打卡",
      description: "考勤由教师登记，家长可查看记录或代为请假",
      attendanceDay,
      onLeave
    };
  }
  if (!attendanceDay) {
    return {
      action: null,
      available: false,
      title: "今天不是考勤日",
      description: "周末、节假日或停课日无需打卡",
      attendanceDay,
      onLeave
    };
  }
  if (onLeave) {
    return {
      action: null,
      available: false,
      title: "今日处于已批准请假期",
      description: "系统已自动同步为请假，不产生缺卡异常",
      attendanceDay,
      onLeave
    };
  }
  if (record?.checkOut) {
    return {
      action: null,
      available: false,
      title: "今日打卡已完成",
      description: `放学打卡时间 ${record.checkOut}`,
      attendanceDay,
      onLeave
    };
  }

  const minutes = minuteOfDay(now);
  const checkInStart = 6 * 60 + 30;
  const checkInEnd = 8 * 60 + 10;
  const checkOutStart = 16 * 60;
  const checkOutEnd = 20 * 60 + 30;

  if (!record?.checkIn && minutes < checkInStart) {
    return {
      action: "in",
      available: false,
      title: "尚未到上学打卡时间",
      description: `${ATTENDANCE_RULES.checkInStart} 开始上学打卡`,
      attendanceDay,
      onLeave
    };
  }

  if (record?.checkIn) {
    const early = minutes < checkOutStart;
    return {
      action: "out",
      available: true,
      title: early ? "当前打卡将记为早退" : "可以进行放学打卡",
      description: early
        ? `${ATTENDANCE_RULES.checkOutStart} 前离校将产生早退异常`
        : minutes > checkOutEnd
          ? "已超过常规放学时段，仍可完成离校打卡"
          : "请确认已离开校园",
      attendanceDay,
      onLeave
    };
  }

  if (minutes >= checkOutStart) {
    return {
      action: "out",
      available: true,
      title: "可以进行放学打卡",
      description: "未检测到上学卡，放学打卡后上学状态将记为缺卡",
      attendanceDay,
      onLeave
    };
  }

  return {
    action: "in",
    available: true,
    title: minutes > checkInEnd ? "当前打卡将记为迟到" : "可以进行上学打卡",
    description:
      minutes > checkInEnd
        ? `${ATTENDANCE_RULES.checkInEnd} 后到校将产生迟到异常`
        : `正常时段 ${ATTENDANCE_RULES.checkInStart}—${ATTENDANCE_RULES.checkInEnd}`,
    attendanceDay,
    onLeave
  };
}
