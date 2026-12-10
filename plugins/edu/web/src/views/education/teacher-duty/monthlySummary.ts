import type { TeacherMonthlyStat } from "./types";

export type MonthlySummaryFilters = {
  status: string;
  rate: string;
};

export function matchesMonthlySummary(
  row: TeacherMonthlyStat,
  filters: MonthlySummaryFilters
) {
  const abnormal = row.lateCount + row.absentCount + row.temporaryLeaveCount + row.earlyLeaveCount;
  const statuses: Record<string, boolean> = {
    normal: row.requiredDays > 0 && abnormal === 0,
    abnormal: abnormal > 0,
    late: row.lateCount > 0,
    absent: row.absentCount > 0,
    temporary_leave: row.temporaryLeaveCount > 0,
    early_leave: row.earlyLeaveCount > 0,
    exception: row.exceptionDays > 0,
    unregistered: row.requiredDays === 0
  };
  if (filters.status && !statuses[filters.status]) return false;
  if (!filters.rate) return true;
  // 没有汇总记录时的 0% 不代表实际在岗率，单独用“未登记”筛选。
  if (!row.requiredDays) return false;
  if (filters.rate === "low") return row.attendanceRate < 80;
  if (filters.rate === "partial") return row.attendanceRate >= 80 && row.attendanceRate < 100;
  if (filters.rate === "full") return row.attendanceRate === 100;
  return false;
}

export function attendanceDistribution(rows: TeacherMonthlyStat[]) {
  const buckets = [
    { name: "100%", value: 0 },
    { name: "80%至不足100%", value: 0 },
    { name: "60%至不足80%", value: 0 },
    { name: "低于60%", value: 0 },
    { name: "未登记", value: 0 }
  ];
  for (const row of rows) {
    const index = !row.requiredDays ? 4 : row.attendanceRate === 100 ? 0 :
      row.attendanceRate >= 80 ? 1 : row.attendanceRate >= 60 ? 2 : 3;
    buckets[index].value++;
  }
  return buckets;
}
