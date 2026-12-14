import type { DailyEntity } from "@plugins/edu/web/src/api/eduDailyManagement";

export type DailyFieldType = "text" | "textarea" | "select" | "number" | "date";

export type DailyField = {
  prop: string;
  label: string;
  type?: DailyFieldType;
  required?: boolean;
  search?: boolean;
  hideInTable?: boolean;
  minWidth?: number;
  options?: Array<{ label: string; value: string; [key: string]: any }>;
  optionsKey?: string;
  dependsOn?: string;
  optionParentKey?: string;
  managePath?: string;
  manageLabel?: string;
  manageReturnLabel?: string;
};

export type DailySchema = {
  title: string;
  description: string;
  entity: DailyEntity;
  fields: DailyField[];
};

export const statusTagType = (value: string) => {
  if (
    [
      "启用",
      "出勤",
      "已批准",
      "已发布",
      "已完成",
      "已关闭",
      "已销假",
      "生效",
      "正常",
      "已确认",
      "已处置"
    ].includes(value)
  )
    return "success";
  if (
    [
      "迟到",
      "早退",
      "请假",
      "待审批",
      "待补充材料",
      "待返校",
      "待确认",
      "处理中",
      "处置中",
      "待验收",
      "已上报",
      "草稿"
    ].includes(value)
  )
    return "warning";
  if (
    [
      "停用",
      "缺勤",
      "已驳回",
      "未归",
      "晚归",
      "违纪",
      "已逾期",
      "逾期未返校",
      "已过期"
    ].includes(value)
  )
    return "danger";
  return "info";
};
