import { useUserStoreHook } from "@/store/modules/user";
import { getEduWarningRules, getEduWarnings } from "@plugins/edu/web/src/api/education";

export type WarningDomain = "education" | "logistics";
export type UnifiedSeverity = "低" | "中" | "高" | "重大";
export type UnifiedStatus = "待研判" | "处置中" | "待验证" | "已关闭";

export interface WarningTask {
  name: string;
  department: string;
  owner: string;
  status: string;
  required: boolean;
}

export interface UnifiedWarning {
  uid: string;
  name: string;
  domain: WarningDomain;
  domainLabel: string;
  title: string;
  category: string;
  severity: UnifiedSeverity;
  sourceLevel: string;
  status: UnifiedStatus;
  sourceStatus: string;
  sourceSystem: string;
  sourceType: string;
  sourceNo: string;
  idempotencyKey: string;
  student: string;
  studentName: string;
  className: string;
  location: string;
  campus: string;
  owner: string;
  deadline: string;
  triggeredAt: string;
  rule: string;
  suggestion: string;
  workOrderNo: string;
  tasks: WarningTask[];
  raw: Record<string, any>;
}

export interface UnifiedRule {
  uid: string;
  name: string;
  domain: WarningDomain;
  domainLabel: string;
  category: string;
  title: string;
  severity: UnifiedSeverity;
  sourceLevel: string;
  description: string;
  enabled: boolean;
  readonly: boolean;
  raw: Record<string, any>;
}

const severityMap: Record<string, UnifiedSeverity> = {
  低: "低",
  一般: "低",
  中: "中",
  较大: "中",
  高: "高",
  重大: "高",
  特别重大: "重大",
};

function normalizeSeverity(value: string): UnifiedSeverity {
  return severityMap[value] || "低";
}

function normalizeEducationStatus(value: string): UnifiedStatus {
  if (["已解除", "已作废"].includes(value)) return "已关闭";
  if (["待复查", "待结案"].includes(value)) return "待验证";
  if (["跟进中", "帮扶中"].includes(value)) return "处置中";
  return "待研判";
}

function educationSourceNo(row: Record<string, any>) {
  if (row.category === "付费") return row.evidence?.fee_name || row.name;
  return row.source_no || `${row.student}-${row.trigger_date}`;
}

function educationTasks(row: Record<string, any>): WarningTask[] {
  return [
    {
      name: "学生核实与跟进",
      department: "教务/班主任",
      owner: row.ai?.owner || "待分派",
      status: row.status,
      required: true,
    },
  ];
}

function toEducationWarning(row: Record<string, any>): UnifiedWarning {
  const sourceNo = educationSourceNo(row);
  return {
    uid: `education:${row.name}`,
    name: row.name,
    domain: "education",
    domainLabel: "学业预警与帮扶",
    title: `${row.student_name} · ${row.rule_title}`,
    category: row.category,
    severity: normalizeSeverity(row.level),
    sourceLevel: row.level,
    status: normalizeEducationStatus(row.status),
    sourceStatus: row.status,
    sourceSystem: "教务管理",
    sourceType: row.category,
    sourceNo,
    idempotencyKey: `education|${row.category}|${sourceNo}|${row.rule}`,
    student: row.student || "",
    studentName: row.student_name || "",
    className: row.student_group || "",
    location: row.student_group || "",
    campus: row.campus || "主校区",
    owner: row.ai?.owner || "待分派",
    deadline: row.deadline || "待设定",
    triggeredAt: row.trigger_date || "",
    rule: row.rule_title || row.rule || "",
    suggestion: (row.ai?.suggestions || []).join("；"),
    workOrderNo: "",
    tasks: educationTasks(row),
    raw: row,
  };
}

export async function getUnifiedWarnings() {
  // 当前只接入已注册的学业预警；旧 /logistics/list 没有后端实现。
  const educationResult = canReadStudentWarnings()
    ? await getEduWarnings({ page_size: 500 })
    : { data: { list: [] } };
  const warnings = (educationResult.data?.list || []).map(toEducationWarning);
  const unique = new Map<string, UnifiedWarning>();
  warnings.forEach((row) => {
    const existing = unique.get(row.idempotencyKey);
    if (!existing || existing.triggeredAt < row.triggeredAt)
      unique.set(row.idempotencyKey, row);
  });
  return [...unique.values()].sort((a, b) =>
    b.triggeredAt.localeCompare(a.triggeredAt),
  );
}

export async function getUnifiedRules(): Promise<UnifiedRule[]> {
  const educationResult = canReadStudentWarnings()
    ? await getEduWarningRules()
    : { data: { list: [] } };
  const educationRules: UnifiedRule[] = (educationResult.data?.list || []).map(
    (row: Record<string, any>) => ({
      uid: `education:${row.name}`,
      name: row.name,
      domain: "education",
      domainLabel: "学业预警与帮扶",
      category: row.category,
      title: row.title,
      severity: normalizeSeverity(row.level),
      sourceLevel: row.level,
      description: row.description || "",
      enabled: row.enabled !== false,
      readonly: false,
      raw: row,
    }),
  );
  return educationRules;
}

function canReadStudentWarnings() {
  const permissions = useUserStoreHook().permissions;
  return (
    permissions.includes("student_warning:list") ||
    permissions.includes("*:*:*")
  );
}
