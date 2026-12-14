/** 考勤字典的中文名。接口字典优先，缺项时用这份内置名称，避免把 late、morning_reading 直接显示出来。 */

const STATUS_LABELS: Record<string, string> = {
  present: "出勤",
  absent: "缺勤",
  late: "迟到",
  early_leave: "早退",
  on_leave: "请假"
};

const SESSION_TYPE_LABELS: Record<string, string> = {
  class: "课堂",
  morning_reading: "早读",
  evening_study: "晚自习",
  activity: "活动",
  dormitory: "宿舍"
};

export function attendanceLabel(
  options: Array<{ value: string; label: string }> | undefined,
  code: string,
  kind: "status" | "session"
) {
  const fromDict = options?.find(item => item.value === code)?.label;
  if (fromDict) return fromDict;
  const fallback = kind === "status" ? STATUS_LABELS : SESSION_TYPE_LABELS;
  return fallback[code] || code;
}
