import { dateKey, dateTimeText } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
import { leaveClassNames } from "@plugins/edu/miniprogram/src/pages/attendance/shared/data/classRoster";

export type ScoreBucket = "quant" | "routine";

export type ScoreEntry = {
  id: string;
  month: string;
  class_name: string;
  teacher: string;
  bucket: ScoreBucket;
  item_key: string;
  item_label: string;
  score: number;
  date: string;
  source_module: string;
  source_label: string;
  source_no: string;
  note: string;
  created_at: string;
};

const STORAGE_KEY = "edu_eval_ledger_mp_v2";

export const classOptions = leaveClassNames.map(value => ({
  label: value,
  value
}));

export const bucketOptions = [
  { label: "班级量化", value: "quant" },
  { label: "常规工作", value: "routine" }
];

export const quantFields: Array<{ key: string; label: string }> = [
  { key: "male_dorm", label: "男寝" },
  { key: "female_dorm", label: "女寝" },
  { key: "exercise3", label: "三操" },
  { key: "dining", label: "就餐" },
  { key: "hygiene", label: "卫生" },
  { key: "bans", label: "三禁" },
  { key: "good_deed", label: "好人好事" }
];

export const routineFields: Array<{ key: string; label: string }> = [
  { key: "dorm", label: "查寝出勤" },
  { key: "exercise", label: "两操情况" },
  { key: "material", label: "资料上交、消息推送" },
  { key: "activity", label: "活动组织" },
  { key: "fee", label: "生活费收费" },
  { key: "leave", label: "批假情况" },
  { key: "handbook", label: "班主任工作日志、手册" },
  { key: "inspect", label: "校长巡查" }
];

function fieldLabel(bucket: ScoreBucket, key?: string) {
  const fields = bucket === "quant" ? quantFields : routineFields;
  return fields.find(item => item.key === key)?.label || "";
}

const sourceLabels: Record<string, string> = {
  ledger: "督察记录",
  affair: "班务日志",
  safety: "安全事件"
};

function seed(): ScoreEntry[] {
  return [
    {
      id: "SC-260912-001",
      month: "2026-09",
      class_name: "计应2501",
      teacher: "班主任演示",
      bucket: "quant",
      item_key: "hygiene",
      item_label: "卫生",
      score: -1,
      date: "2026-09-12",
      source_module: "ledger",
      source_label: "督察记录",
      source_no: "",
      note: "课间走廊秩序提醒",
      created_at: "2026-09-12 17:10"
    }
  ];
}

function read(): ScoreEntry[] {
  try {
    const raw = uni.getStorageSync(STORAGE_KEY);
    return Array.isArray(raw) && raw.length ? (raw as ScoreEntry[]) : seed();
  } catch {
    return seed();
  }
}

function write(rows: ScoreEntry[]) {
  uni.setStorageSync(STORAGE_KEY, rows);
}

export function loadLedger(className?: string) {
  const rows = read().sort((a, b) => b.created_at.localeCompare(a.created_at));
  if (!className) return rows;
  return rows.filter(row => row.class_name === className);
}

export function saveScoreEntry(
  input: Omit<ScoreEntry, "id" | "created_at" | "source_label" | "month" | "item_label"> & {
    id?: string;
    month?: string;
    item_label?: string;
  }
) {
  const rows = read();
  const row: ScoreEntry = {
    id: input.id || `SC-${Date.now()}`,
    month: input.month || input.date.slice(0, 7),
    class_name: input.class_name,
    teacher: input.teacher,
    bucket: input.bucket,
    item_key: input.item_key || "",
    item_label:
      input.item_label || fieldLabel(input.bucket, input.item_key) || "未分项",
    score: Number(input.score) || 0,
    date: input.date,
    source_module: input.source_module,
    source_label: sourceLabels[input.source_module] || input.source_module,
    source_no: input.source_no || "",
    note: input.note || "",
    created_at: dateTimeText()
  };
  rows.unshift(row);
  write(rows);
  return row;
}

export function teacherOfClass(className: string) {
  if (className === "机电2501") return "演示人员01";
  if (className === "护理2501") return "演示人员47";
  return "班主任演示";
}

export function today() {
  return dateKey();
}
