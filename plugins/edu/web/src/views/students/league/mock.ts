export type LeagueStage = "申请审批中" | "未申请" | "已交申请书" | "待交志愿书" | "待谈话" | "已交入团志愿书" | "已是团员" | "待入团登记" | "申请已驳回";
export type LeagueDocKind = "application" | "volunteer";

export type LeagueStudent = {
  name: string;
  org_id: string;
  student_no: string;
  student_name: string;
  gender: string;
  student_group: string;
  admissions_teacher: string;
  political_status: string;
  league_stage: LeagueStage;
  league_join_date: string;
  league_certificate_received_date?: string;
  enrollment_status: string;
};

export type LeagueFeeReminder = {
  id: string;
  sent_at: string;
  title: string;
  content: string;
  scope: string;
  recipients: string[];
};

const REMIND_KEY = "edu_league_fee_remind_v1";

export const stageOptions: Array<{ label: string; value: LeagueStage }> = [
  { label: "未申请", value: "未申请" },
  { label: "申请审批中", value: "申请审批中" },
  { label: "已交申请书", value: "已交申请书" },
  { label: "待交志愿书", value: "待交志愿书" },
  { label: "待谈话", value: "待谈话" },
  { label: "已交入团志愿书", value: "已交入团志愿书" },
  { label: "待入团登记", value: "待入团登记" },
  { label: "申请已驳回", value: "申请已驳回" },
  { label: "已是团员", value: "已是团员" }
];

export function deriveLeagueStage(row: Record<string, string>): LeagueStage {
  if (
    row.league_stage === "待入团登记" ||
    row.league_stage === "已交入团志愿书" ||
    row.league_stage === "申请已驳回" ||
    row.league_stage === "未申请" ||
    row.league_stage === "已交申请书" ||
    row.league_stage === "待交志愿书" ||
    row.league_stage === "待谈话" ||
    row.league_stage === "已是团员"
  ) {
    return row.league_stage;
  }
  if (
    row.political_status === "共青团员" ||
    row.political_status === "中共党员"
  ) {
    return "已是团员";
  }
  return "未申请";
}

export function stageTag(stage: LeagueStage) {
  if (stage === "已是团员") return "success";
  if (stage === "待入团登记" || stage === "待交志愿书" || stage === "已交入团志愿书") return "warning";
  if (stage === "已交申请书" || stage === "待谈话") return "info";
  return "";
}

export function pad(n: number) {
  return String(n).padStart(2, "0");
}

export function nowText(d = new Date()) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function readJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function loadFeeReminders() {
  return readJson<LeagueFeeReminder[]>(REMIND_KEY, []);
}

export function saveFeeReminder(
  input: Omit<LeagueFeeReminder, "id" | "sent_at">
) {
  const rows = loadFeeReminders();
  const next: LeagueFeeReminder = {
    id: `LFR-${Date.now()}`,
    sent_at: nowText(),
    ...input
  };
  localStorage.setItem(
    REMIND_KEY,
    JSON.stringify([next, ...rows].slice(0, 50))
  );
  return next;
}

export function defaultFeeReminderText(term: string) {
  return `各位团员同学：本学期${term}团费请按支部通知的时间、地点缴纳。团费由团组织收取，不进入学校财务系统。请相互转告，按时完成。`;
}
