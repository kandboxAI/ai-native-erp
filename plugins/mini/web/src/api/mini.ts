import type { FileItem } from "@/api/systemFile";
import { http } from "@/utils/http";
import { useBusinessContext, type MiniViewer } from "./miniContext";
export type OrganizationRow = { org_id?: string; org_name?: string };
export type PayrollBatch = {
  id: string;
  org_id: string;
  org_name: string;
  status_code: string;
};
type Envelope<T> = { code: number; message: string; data: T };
export type PagedResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
};

export type FlexValueType = "string" | "number" | "date" | "boolean";
export type FlexField = {
  id: string;
  form_key: string;
  field_key: string;
  field_name: string;
  value_type_code: FlexValueType;
  is_required: boolean;
  sort_no: number;
  is_active: boolean;
};
export type FlexValues = Record<string, string | number | boolean | null>;

export type ProjectKnowledgeRole = "owner" | "member" | "reader" | "none";
export type ProjectTeamOptions = {
  project?: ProjectRow & ProjectProfile;
  can_edit?: boolean;
  linked?: boolean;
  accounts?: string[];
  own_employee_id?: string | null;
  roles?: Record<string, ProjectKnowledgeRole>;
  member_employee_ids?: string[];
  member_names?: string[];
  manager_employee_id?: string | null;
  extra?: { id: string; name: string; role_key: ProjectKnowledgeRole }[];
};
export type TeamPermissions = { roles: Record<string, ProjectKnowledgeRole>; remove_accounts: string[] };

export type ProjectSessionSummary = {
  id: string;
  title: string;
  updated_at: string;
  created_at?: string;
  message_count?: number;
  created_by_name?: string | null;
};

export type ProjectCollaboration = {
  enabled: boolean;
  can_enable?: boolean;
  library_message?: string;
  can_manage: boolean;
  can_write: boolean;
  base_id: string;
  sessions: ProjectSessionSummary[];
  usage: Array<{ name: string; provider: string; model: string; calls: number; input: number | null; output: number | null; cache_read: number | null; cache_write: number | null }>;
};
export type ProjectMessage = {
  id: string;
  event_no: number;
  author_snapshot: string;
  avatar_url?: string | null;
  created_at: string;
  role: "assistant" | "user";
  content: string;
};

export type ProjectTaskInput = {
  task_name: string;
  description: string | null;
  status_code: string;
  priority_code: string;
  assignee_employee_id: string | null;
  planned_start_at: string | null;
  planned_end_at: string | null;
  estimated_hours: number;
  actual_hours: number;
  progress_rate?: number;
  tags: string[];
  participant_employee_ids: string[];
};
export type ProjectTaskRow = ProjectTaskInput & {
  has_children?: boolean;
  can_update_status?: boolean;
  id: string;
  project_id: string;
  org_id: string;
  assignee_name: string | null;
  completed_at: string | null;
  project_name: string;
  org_name?: string;
  participants: Array<{ employee_id: string; full_name: string | null }>;
};
export type TaskNode = { progress_rate: number } & Pick<ProjectTaskRow, "id" | "task_name" | "assignee_employee_id" | "estimated_hours" | "actual_hours"> & {
  parent_task_id: string | null;
  number: string;
  status_code: string | null;
  done: number;
  total: number;
  children: TaskNode[];
};
export type GanttData = {
  items: TaskNode[];
  can_manage: boolean;
  schedule: Record<string, Pick<ProjectTaskRow, "planned_start_at" | "planned_end_at"> & { updated_at: string }>;
  dependencies: { from_id: string; to_id: string }[];
  milestones: Pick<Milestone, "id" | "title" | "due_date" | "status_code">[];
};
export type TaskOutline = {
  items: TaskNode[];
  revision: string;
  max_depth: number;
  can_manage: boolean;
};
export type TaskCollaboration = {
  requirements?: Pick<RequirementRow, "requirement_no" | "title" | "description" | "acceptance_criteria">[];
  predecessors?: Pick<ProjectTaskRow, "id" | "task_name" | "status_code">[];
  successors?: Pick<ProjectTaskRow, "id" | "task_name" | "status_code">[];
  subtasks?: Array<{ id: string; title: string; is_done: boolean }>;
  activities: Array<{
    id: string;
    event_key: string;
    actor_name: string | null;
    created_at: string;
    content: string;
  }>;
  has_more: boolean;
};
export type ProjectTaskPatch = Partial<Pick<ProjectTaskInput,
  "status_code" | "priority_code" | "assignee_employee_id" | "tags" |
  "planned_start_at" | "planned_end_at" | "estimated_hours" | "actual_hours" | "participant_employee_ids"
>>;
export type MemberProject = {
  id: string;
  project_name: string;
  project_no: string;
  status_code: string;
  planned_end_date: string | null;
  is_manager: boolean;
};

export type ProjectTaskOptions = {
  projects: Array<{
    id: string;
    project_name: string;
    org_id: string;
    org_name: string;
    member_employee_ids?: string[];
    can_manage?: boolean;
  }>;
  assignees: Array<{
    id: string;
    employee_no: string;
    full_name: string;
    employment_status_code: string;
    org_id: string;
    org_name: string;
  }>;
  tags: string[];
  statuses: Array<{ value: string; label: string }>;
  priorities: Array<{ value: string; label: string }>;
};
export type ProjectTaskPage = PagedResult<ProjectTaskRow> & ProjectTaskOptions & {
  summary: {
    total: number;
    done: number;
    estimated_hours: number;
    actual_hours: number;
    progress_rate?: number;
    status_counts?: Record<string, number>;
  };
};
export type ProjectTaskQuery = {
  work_view?: "all" | "mine" | "today";
  project_id?: string;
  page: number;
  page_size: number;
  keyword?: string;
  status_code?: string;
  priority_code?: string;
  assignee_employee_id?: string;
  tag?: string;
};

export function flexDisplay(value: unknown, valueType: FlexValueType) {
  if (value === null || value === undefined || value === "") return "—";
  if (valueType === "boolean") return value ? "是" : "否";
  return String(value);
}

export type EmployeeOption = {
  employment_end_on?: string | null;
  personnel_type_code: "internal" | "outsourced";
  project_id: string | null;
  id: string;
  employee_no: string;
  full_name: string;
  employment_status_code: string;
  hire_date: string | null;
  bank_name?: string;
  account_no_masked?: string;
  flex_form?: FlexValues;
} & OrganizationRow;

export type EmployeeAccountBinding = {
  employee_id: string;
  employee_name: string;
  user_id: string;
  account_name: string;
  is_active: boolean;
  org_id: string;
};

export type EmployeeAccountOption = {
  id: string;
  name: string;
  org_name: string;
};

export type PaySetting = {
  daily_wage_mode_code: string;
  standard_days: number;
  overtime_multiplier: number;
  tax_threshold: number;
} & OrganizationRow;

export type SocialPlan = {
  id: string;
  plan_name: string;
  pension_employer_rate: number;
  pension_employee_rate: number;
  unemployment_employer_rate: number;
  unemployment_employee_rate: number;
  injury_employer_rate: number;
  medical_employer_rate: number;
  medical_employee_rate: number;
  housing_employer_rate: number;
  housing_employee_rate: number;
} & OrganizationRow;

export type TaxBracket = {
  sort_no: number;
  min_amount: number;
  max_amount: number | null;
  rate: number;
  quick_deduction: number;
} & OrganizationRow;

export type AttendanceRow = {
  id?: string | null;
  employee_id: string;
  employee_no: string;
  full_name: string;
  expected_days: number;
  actual_days: number;
  overtime_days: number;
  warning: boolean;
} & OrganizationRow;

export type SalaryRow = {
  id: string;
  employee_id: string;
  employee_no?: string;
  full_name?: string;
  social_plan_id: string | null;
  social_base: number;
  base_amount: number;
  performance_amount: number;
  valid_from: string;
  valid_to: string | null;
} & OrganizationRow;

export type PayslipRow = {
  contribution_reason?: string | null;
  payroll_status_code?: string;
  id: string;
  project_id?: string | null;
  employee_no: string;
  full_name: string;
  task_name: string | null;
  base_amount: number;
  performance_amount: number;
  bonus_amount: number;
  overtime_amount: number;
  software_amount: number;
  travel_amount: number;
  other_amount: number;
  adjust_amount: number;
  absence_amount: number;
  gross_amount: number;
  tax_amount: number;
  pension_employee_amount: number;
  unemployment_employee_amount: number;
  medical_employee_amount: number;
  housing_employee_amount: number;
  pension_employer_amount: number;
  unemployment_employer_amount: number;
  injury_employer_amount: number;
  medical_employer_amount: number;
  housing_employer_amount: number;
  other_deduction_amount: number;
  net_amount: number;
  employer_cost_amount: number;
  bank_name: string;
  account_no_masked: string;
} & OrganizationRow;

export type ImportSourceRow = {
  id: string;
  source_name: string;
  sheet_name: string;
  row_no: number;
  source_cells: Record<string, string | number | null>;
  handling_key: string;
  handling_note: string;
} & OrganizationRow;

export const projectPriorities = [
  { value: "low", label: "低" },
  { value: "normal", label: "普通" },
  { value: "high", label: "高" },
  { value: "urgent", label: "紧急" },
];

export type MilestoneInput = {
  title: string;
  due_date: string;
  acceptance_criteria: string;
  task_ids: string[];
  updated_at?: string;
};
export type Milestone = Omit<MilestoneInput, "task_ids"> & {
  id: string;
  updated_at: string;
  status_code: "active" | "submitted" | "accepted";
  tasks: Pick<ProjectTaskRow, "id" | "task_name" | "status_code">[];
  submitted_at: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  done: number;
  late_days: number;
};
export type MilestoneAction = "submit" | "accept" | "reject";

export type MaterialVersion = {
  id: string;
  version_no: number;
  change_note: string | null;
  created_at: string;
  file_id: string | null;
  file_name: string | null;
  file_size: number | null;
};
export type ProjectMaterial = {
  id: string;
  title: string;
  kind_code: string;
  is_shared: boolean;
  versions: MaterialVersion[];
};
export type KnowledgeSource = {
  id: string;
  document_name: string;
  document_type: string;
  version_id: string;
  version_no: number;
  current_version_id: string;
  current_version_no: number;
};
export type RequirementInput = {
  knowledge_version_id?: string | null;
  title: string;
  description: string | null;
  acceptance_criteria: string | null;
  source_version_id: string | null;
  source_location: string | null;
  milestone_id: string | null;
  is_shared: boolean;
  task_ids: string[];
  updated_at?: string;
};
export type RequirementRow = Omit<RequirementInput, "task_ids"> & {
  updated_at: string;
  id: string;
  requirement_no: string;
  source_restricted: boolean;
  knowledge_source?: KnowledgeSource | null;
  suggested_source?: KnowledgeSource | null;
  tasks: Milestone["tasks"];
};
export type Specification = {
  library_message?: string;
  knowledge_base?: { id: string; name: string; can_read: boolean } | null;
  can_manage: boolean;
  materials: ProjectMaterial[];
  requirements: RequirementRow[];
  milestones: Pick<Milestone, "id" | "title" | "status_code">[];
};
export type TemplateSummary = {
  id: string;
  org_id: string;
  template_name: string;
  is_active: boolean;
  updated_at: string;
  task_count: number;
  milestone_count: number;
};
export type TemplateTask = {
  number: string;
  task_name: string;
  priority_code: string;
  estimated_hours: number | string;
  start_day: number | null;
  start_time: string | null;
  end_day: number | null;
  end_time: string | null;
  predecessors: string[];
};
export type ProjectTemplate = Pick<TemplateSummary, "org_id" | "template_name" | "is_active"> & {
  id?: string;
  updated_at?: string;
  plan_config: {
    version: 1;
    tasks: TemplateTask[];
    milestones: {
      title: string;
      due_day: number;
      acceptance_criteria: string;
      task_numbers: string[];
    }[];
  };
};
export type ProjectPlan = {
  manager_employee_id: string | null;
  phase_name: string | null;
  priority_code: string;
  planned_start_date: string | null;
  planned_end_date: string | null;
  actual_start_date: string | null;
  actual_end_date: string | null;
};

export type ProgressPeriod = "recent" | "this_week" | "last_week";
export type ProgressBrief = {
  summary_text: string;
  generated_at: string;
  warning: string;
  task_count: number;
  report_count: number;
  since: string;
  until: string;
  facts: { total: number; done: number; completed: number; overdue: number; blocked: number; report_days: number; reports: number };
  risks: Array<{ task_id: string; task_name: string; status: string; planned_end_on: string | null; overdue: boolean }>;
  sources: Array<{ report_date: string; work_tasks: string[]; blocked_tasks: string[] }>;
};

export type ProjectProfile = ProjectPlan & {
  can_analyze?: boolean;
  project_no: string;
  status_code: string;
  description: string | null;
  goal: string | null;
};

export type ProjectRow = ProjectPlan & {
  project_no: string;
  task_count?: number;
  completed_task_count?: number;
  knowledge_base_name?: string | null;
  id: string;
  project_name: string;
  remark?: string | null;
  flex_form?: FlexValues;
  customer_name: string | null;
  status_code: string;
  member_employee_ids?: string[];
  member_names?: string[];
  can_view_financial: boolean;
  pipeline_amount?: number;
  labor_cost?: number;
  direct_cost?: number;
  bank_direct_cost?: string;
  bank_received_cny?: string;
  received_cny?: number;
  receivable_cny?: number;
  receivable_usd?: number;
  gross_profit_cny?: number;
} & OrganizationRow;

export type ProjectContract = {
  id: string;
  contract_no: string;
  currency_code: string;
  total_amount: number;
  received_amount: number;
  receivable_amount: number;
  plans: Array<{ id: string; plan_month: string; amount: number }>;
  receipts: Array<{
    is_bank_matched?: boolean;
    id: string;
    received_on: string | null;
    amount: number;
    remark: string | null;
  }>;
} & OrganizationRow;

export type ProjectCashTarget = {
  id: string;
  project_id: string;
  project_name: string;
  contract_no: string | null;
  remaining: string | null;
  can_create: boolean;
  candidates: { id: string; date: string; name?: string; same_day: boolean }[];
};
export type ProjectCashOptions = {
  targets: ProjectCashTarget[];
  link_id?: string;
  is_generated?: boolean;
  record_name?: string;
};
export type BankEvidence = {
  has_archive?: boolean; archive_row_no?: number | null;
  row_no: number; occurred_at: string; balance: string; counterparty: string;
  voucher_no: string | null; counterparty_bank_no: string | null;
  bank_summary: string | null; bank_purpose: string | null; bank_extra_masked: string | null;
};
export type BankRow = BankEvidence & {
  amount: string; supplement: boolean;
  hint: string; category_code: string; duplicate: boolean; purpose?: string | null;
  candidates: Array<{id: string; category_code: string; purpose?: string | null; summary: string}>;
};
export type BankPreview = {
  id: string; revision: number; org_id: string; account: string; bound: boolean;
  account_id: string | null; accounts: Array<{id: string; name: string}>;
  income: string; expense: string; opening: string; closing: string; preview: string; warnings: string[]; items: BankRow[];
};
export type BankReceipt = { id: string; revision: number; count: number };
export type BankPending = { id: string; account: string; created_at: string };
export type BankChange = { row_no: number; category_code: string; purpose?: string | null };
export type CashAccount = {
  id: string;
  account_name: string;
  account_type_code: string;
  opening_balance: number;
  opening_on: string;
  month_income: number;
  month_expense: number;
  book_balance: number;
} & OrganizationRow;

export type CashEntry = {
  can_match_project?: boolean;
  linked_project_name?: string | null;
  bank?: BankEvidence;
  purpose?: string | null;
  needs_purpose: boolean;
  purpose_label: string;
  purpose_locked: boolean;
  source_type_code?: string | null;
  source_id?: string | null;
  account_id: string;
  id: string;
  account_name: string;
  occurred_on: string;
  direction_code: string;
  category_code: string;
  amount: number;
  summary: string | null;
} & OrganizationRow;

export type CashCheckpoint = {
  id: string;
  account_name: string;
  balance_on: string;
  balance_kind_code: string;
  amount: number;
  calculated_balance: number;
  difference: number;
} & OrganizationRow;

export type LoanRow = {
  id: string;
  employee_id: string;
  employee_no?: string;
  full_name?: string;
  account_id: string | null;
  debt_type_code: "employee_loan" | "company_payable";
  repayment_status_code: "unpaid" | "partial" | "settled";
  amount: number;
  borrowed_on: string;
  repaid_amount: number;
  outstanding_amount: number;
  remark: string | null;
} & OrganizationRow;

export type SoftwareClaimItem = {
  occurred_on: string | null;
  billing_month: string;
  amount: number | string;
  merchant_name: string;
  source_code: "wechat" | "alipay" | "bank_card" | "invoice" | string;
  note?: string | null;
};

export type SoftwareClaimRow = {
  id: string;
  employee_id: string;
  employee_no: string;
  full_name: string;
  org_id: string;
  org_name?: string;
  period_month: string;
  status_code: "preparing" | "ready" | "approved" | "applied" | string;
  claimed_amount: number;
  applied_amount: number;
  item_count: number;
  items: SoftwareClaimItem[];
  declared_file_count: number;
  attachments: FileItem[];
  approved: boolean;
  payslip_id: string | null;
};

export type ClaimSummary = { pending: number; unpaid: number; unmatched: number; paid: number };
export type ClaimEntry = {
  id: string; amount: string; account_id: string; account_name: string;
  date: string; hint?: string; counterparty?: string;
};
export type ClaimMatch = {
  linked?: ClaimEntry; account?: string;
  entries?: ClaimEntry[];
  claims?: { id: string; subject: string; amount: string; paid_on?: string; account_id?: string; occurred_on: string }[];
};
export type ReimbursementRow = {
  unmatched_days?: number;
  paid_on?: string;
  payment_note?: string;
  cash_entry_id?: string;
  account_id?: string;
  attachments: FileItem[];
  id: string;
  employee_no?: string;
  full_name?: string;
  subject: string;
  amount: number;
  status_code: string;
  occurred_on: string;
} & OrganizationRow;

export type FixedCostRow = {
  id: string;
  cost_name: string;
  category_code: string;
  monthly_amount: number;
  account_id: string;
  is_active: boolean;
} & OrganizationRow;

export type LoanRepayment = {
  id: string;
  account_id: string;
  account_name: string;
  amount: number;
  repaid_on: string;
} & OrganizationRow;

export const socialAmountLabels = {
  pension_employer_amount: "单位养老",
  pension_employee_amount: "个人养老",
  unemployment_employer_amount: "单位失业",
  unemployment_employee_amount: "个人失业",
  injury_employer_amount: "单位工伤",
  medical_employer_amount: "单位医疗",
  medical_employee_amount: "个人医疗",
  housing_employer_amount: "单位公积金",
  housing_employee_amount: "个人公积金",
} as const;
export type SocialAmountKey = keyof typeof socialAmountLabels;
export type SocialBasis = OrganizationRow & {
  id: string;
  employee_id: string;
  employee_no?: string;
  full_name?: string;
  social_plan_id: string;
  social_base: number;
  housing_base: number;
  valid_from: string;
  valid_to: string | null;
};
export type SocialLine = Record<SocialAmountKey, number> & {
  id: string;
  employee_id: string;
  full_name: string;
  employee_no: string;
  social_base_snapshot: number;
  housing_base_snapshot: number;
};
export type SocialBill = OrganizationRow & {
  id: string;
  bill_id: string | null;
  period_month: string;
  status_code: string;
  employer_amount: number;
  employee_amount: number;
  total_amount: number;
  paid_amount: number;
  recovered_amount: number;
  pending_recovery_amount: number;
  gross_amount: number;
  labor_cost_amount: number;
  payroll_net_amount: number;
  has_payroll: boolean;
  payroll_status_code: string;
  payroll_paid: boolean;
  is_paid: boolean;
};
export type SocialDetail = OrganizationRow & {
  id: string;
  status_code: string;
  period_month: string;
  lines: SocialLine[];
};
export type PayTarget = {
  label: string;
  kind_key: "salary" | "social" | "housing" | "tax";
  payslip_id?: string;
  account?: string;
  expected: number;
  actual: number;
  remaining: number;
  legacy: boolean;
};
export type PayEntry = {
  account_name: string;
  cash_entry_id: string;
  hint: string;
  date: string;
  counterparty: string;
  available: number;
  amount: number;
};
export type Settlement = {
  status: string;
  gross: number;
  cost: number;
  rows: PayTarget[];
  people: PayTarget[];
  entries: PayEntry[];
  history: { id: string; label: string; amount: number; entry?: PayEntry }[];
};

export type DraftSummary = {
  id: string;
  org_id: string;
  project_name: string;
  project_id: string | null;
  updated_at: string;
  revision: number;
};
export type DraftTask = {
  ref: string;
  task_name: string;
  parent_ref: string | null;
  assignee_ref: string | null;
  priority_code: string;
  estimated_hours: string;
  planned_start_at: string | null;
  planned_end_at: string | null;
  requirement_refs: string[];
  predecessor_refs: string[];
};
export type DraftPreview = Omit<DraftSummary, "project_name"> & {
  can_create_library: boolean;
  sources: { id: string; source_no: string; name: string; kind_code: string; submitted: boolean }[];
  member_labels: Record<string, string>;
  plan: {
    project: {
      project_name: string;
      goal: string | null;
      planned_start_date: string | null;
      planned_end_date: string | null;
      manager_ref: string | null;
      priority_code: string;
      flex_form: Record<string, unknown>;
    };
    questions: string[];
    requirements: { ref: string; source_no?: string | null; title: string; description: string | null; acceptance_criteria: string | null; milestone_ref: string | null }[];
    tasks: DraftTask[];
    milestones: { ref: string; title: string; due_date: string; acceptance_criteria: string; task_refs: string[] }[];
  };
  validation?: {
    errors: string[];
    warnings: string[];
    task_count: number;
    estimated_hours: number;
    requirement_count: number;
    milestone_count: number;
  };
};

export function createSampleApi(filterOrganization: () => string = () => "") {
  const get = <T>(url: string, params?: object) =>
    http.request<Envelope<T>>("get", url, {
      params: {
        ...params,
        ...((url === "/api/mini/pay-setting" ||
          url.endsWith("/export")) &&
        filterOrganization()
          ? { org_id: filterOrganization() }
          : {}),
      },
    });
  const send = <T>(method: "post" | "put" | "patch" | "delete", url: string, data?: object) => {
    const organizationAction = [
      "/api/mini/attendance",
      "/api/mini/pay-setting",
      "/api/mini/payrolls/calculate",
      "/api/mini/payrolls/close",
    ].includes(url);
    const selected =
      (data as OrganizationRow)?.org_id ||
      (organizationAction ? filterOrganization() : "");
    const clean = data ? ({ ...data } as Record<string, unknown>) : undefined;
    if (clean && !clean.org_id) delete clean.org_id;
    return http.request<Envelope<T>>(method, url, {
      data: clean,
      params: selected ? { org_id: selected } : {},
    });
  };
  const listOrganizations = () =>
    http.request<Envelope<Array<{ id: string; org_name: string }>>>(
      "get",
      "/api/mini/organizations",
    );

  const listImportHistory = () =>
    get<ImportSourceRow[]>("/api/mini/import-history");

  const getPluginStatus = () =>
    get<{ plugin_key: string; status: string }>("/api/mini/status");

  const listFlexFields = (form_key: string) =>
    get<FlexField[]>("/api/mini/flex-fields", { form_key });
  const createFlexField = (data: {
    form_key: string;
    field_key: string;
    field_name: string;
    value_type_code: FlexValueType;
    is_required: boolean;
  }) => send<FlexField>("post", "/api/mini/flex-fields", data);
  const updateFlexField = (
    id: string,
    data: { field_name: string; is_required: boolean; is_active: boolean },
  ) => send<FlexField>("put", `/api/mini/flex-fields/${id}`, data);

  const listEmployees = (
    personnel_type_code: "internal" | "outsourced" = "internal",
  ) =>
    get<EmployeeOption[]>("/api/mini/employees", { personnel_type_code });

  const listEmployeeAccountBindings = () =>
    get<EmployeeAccountBinding[]>("/api/mini/employee-account-bindings");
  const listEmployeeAccountOptions = (keyword = "") =>
    get<EmployeeAccountOption[]>("/api/mini/employee-account-options", {
      keyword,
    });
  const bindEmployeeAccount = (data: {
    user_id: string;
    employee_id: string;
    previous_user_id?: string;
  }) => send("put", "/api/mini/employee-account-bindings", data);
  const unbindEmployeeAccount = (user_id: string, employee_id: string) =>
    http.request<Envelope<{ unbound: boolean }>>(
      "delete",
      `/api/mini/employee-account-bindings/${user_id}`,
      { params: { employee_id } },
    );

  const saveEmployee = (data: {
    personnel_type_code?: "internal" | "outsourced";
    project_id?: string | null;
    id?: string;
    employee_no: string;
    full_name: string;
    employment_status_code: string;
    hire_date: string | null;
    bank_name?: string | null;
    account_no_masked?: string | null;
    flex_form?: FlexValues;
  }) =>
    data.id
      ? send<EmployeeOption>(
          "put",
          `/api/mini/employees/${data.id}`,
          data,
        )
      : send<EmployeeOption>("post", "/api/mini/employees", data);

  const listSocialPlans = () =>
    get<SocialPlan[]>("/api/mini/social-plans");
  const getPaySetting = () =>
    get<{ setting: PaySetting; plans: SocialPlan[]; brackets: TaxBracket[] }>(
      "/api/mini/pay-setting",
    );

  const savePaySetting = (data: PaySetting) =>
    send<PaySetting>("put", "/api/mini/pay-setting", data);

  const saveSocialPlan = (data: Omit<SocialPlan, "id"> & { id?: string }) =>
    data.id
      ? send<SocialPlan>("put", `/api/mini/social-plans/${data.id}`, data)
      : send<SocialPlan>("post", "/api/mini/social-plans", data);

  const listAttendance = (period_month: string) =>
    get<AttendanceRow[]>("/api/mini/attendance", { period_month });

  const saveAttendance = (
    period_month: string,
    rows: Array<
      Pick<
        AttendanceRow,
        | "employee_id"
        | "employee_no"
        | "expected_days"
        | "actual_days"
        | "overtime_days"
      >
    >,
  ) =>
    send<{ saved: number; warnings: string[] }>(
      "put",
      "/api/mini/attendance",
      { period_month, rows },
    );

  const listSalaries = () => get<SalaryRow[]>("/api/mini/salaries");

  const createSalary = (
    data: Omit<SalaryRow, "id" | "employee_no" | "full_name">,
  ) => send<SalaryRow>("post", "/api/mini/salaries", data);

  const calculatePayroll = (period_month: string) =>
    send<{ count: number; warnings: string[] }>(
      "post",
      "/api/mini/payrolls/calculate",
      { period_month },
    );

  const getPayroll = (period_month: string) =>
    get<{ status_code: string; lines: PayslipRow[]; batches: PayrollBatch[] }>(
      "/api/mini/payrolls",
      { period_month },
    );

  const updatePayslip = (
    id: string,
    data: Partial<
      Pick<
        PayslipRow,
        | "project_id"
        | "task_name"
        | "bonus_amount"
        | "software_amount"
        | "travel_amount"
        | "other_amount"
        | "adjust_amount"
        | "tax_amount"
        | "other_deduction_amount"
      >
    > & { contributions?: Record<string, string | number> },
  ) => send<PayslipRow>("put", `/api/mini/payslips/${id}`, data);

  const closePayroll = (period_month: string) =>
    send<{ status_code: string }>("post", "/api/mini/payrolls/close", {
      period_month,
    });

  const exportPayroll = (period_month: string) =>
    get<{ filename: string; content: string }>(
      "/api/mini/payrolls/export",
      { period_month },
    );

  const memberProjects = () => get<MemberProject[]>("/api/mini/project-memberships");
  const listProjects = () => get<ProjectRow[]>("/api/mini/projects");
  const projectProgress = (id: string, question: string, period: ProgressPeriod = "recent") =>
    send<ProgressBrief>("post", `/api/mini/projects/${id}/progress-brief`, { question, period });

  const listProjectTasks = (projectId: string, query: ProjectTaskQuery) =>
    get<ProjectTaskPage>(`/api/mini/projects/${projectId}/tasks`, query);
  const listTasks = (query: ProjectTaskQuery) => get<ProjectTaskPage>("/api/mini/tasks", query);
  const getTaskOptions = (projectId?: string) => get<ProjectTaskOptions>(
    "/api/mini/tasks/options", projectId ? { project_id: projectId } : {},
  );
  const taskCollaboration = (projectId: string, taskId: string) => {
    const path = `/api/mini/projects/${projectId}/tasks/${taskId}`;
    return {
      load: (before?: string) => get<TaskCollaboration>(`${path}/collaboration`, { before }),
      addPredecessor: (id: string) => send<null>("post", `${path}/predecessors/${id}`),
      unlink: (id: string, successor: boolean) => send<null>("delete", successor
        ? `/api/mini/projects/${projectId}/tasks/${id}/predecessors/${taskId}`
        : `${path}/predecessors/${id}`),
      comment: (content: string) => send<null>("post", `${path}/comments`, { content }),
      add: (title: string) => send<null>("post", `${path}/subtasks`, { title }),
      complete: (id: string, is_done: boolean) => send<null>("patch", `${path}/subtasks/${id}`, { is_done }),
      remove: (id: string) => send<null>("delete", `${path}/subtasks/${id}`),
    };
  };
  const getProjectTask = (projectId: string, taskId: string) =>
    get<ProjectTaskRow>(`/api/mini/projects/${projectId}/tasks/${taskId}`);
  const getTaskOutline = (projectId: string) =>
    get<TaskOutline>(`/api/mini/projects/${projectId}/wbs`);
  const getGantt = (projectId: string) =>
    get<GanttData>(`/api/mini/projects/${projectId}/gantt`);
  const shiftSchedule = (projectId: string, taskId: string, days: number, updated_at: string) =>
    send<null>("patch", `/api/mini/projects/${projectId}/gantt/${taskId}`, { days, updated_at });
  const moveProjectTask = (projectId: string, taskId: string, body: {
    parent_task_id: string | null;
    before_task_id: string | null;
    revision: string;
  }) => send<{ id: string }>("patch", `/api/mini/projects/${projectId}/wbs/${taskId}`, body);
  const saveProjectTask = (
    projectId: string,
    data: ProjectTaskInput,
    taskId?: string,
    parentId?: string,
    requirement?: Pick<RequirementRow, "id" | "updated_at">,
  ) =>
    send<ProjectTaskRow>(
      taskId ? "put" : "post",
      requirement ? `/api/mini/projects/${projectId}/requirements/${requirement.id}/tasks?updated_at=${encodeURIComponent(requirement.updated_at)}`
        : parentId ? `/api/mini/projects/${projectId}/wbs/${parentId}/children`
        : `/api/mini/projects/${projectId}/tasks${taskId ? `/${taskId}` : ""}`,
      data,
    );
  const deleteProjectTask = (projectId: string, taskId: string) =>
    send<{ id: string }>(
      "delete",
      `/api/mini/projects/${projectId}/tasks/${taskId}`,
    );
  const patchProjectTask = (projectId: string, taskId: string, changes: ProjectTaskPatch) =>
    send<ProjectTaskRow>("patch", `/api/mini/projects/${projectId}/tasks/${taskId}`, changes);

  const draftsPath = "/api/mini/project-plan-drafts";
  const projectDrafts = {
    list: (page: number, page_size: number) =>
      get<{ items: DraftSummary[]; total: number }>(draftsPath, { page, page_size }),
    detail: (id: string) => get<DraftPreview>(`${draftsPath}/${id}`),
    version: (id: string) => get<{ revision: number; is_applied: boolean }>(`${draftsPath}/${id}/version`),
    apply: (id: string, revision: number, create_knowledge_base: boolean, archive_ids: string[], is_knowledge_review_exempt: boolean) =>
      send<{ project_id: string; archive_failed?: number }>("post", `${draftsPath}/${id}/apply`,
        { revision, confirmed: true, create_knowledge_base, archive_ids, is_knowledge_review_exempt }),
    retry: (id: string, sourceId: string) =>
      send<{ submitted: boolean }>("post", `${draftsPath}/${id}/sources/${sourceId}/retry`, {}),
    discard: (id: string, revision: number) =>
      send<{ id: string }>("delete", `${draftsPath}/${id}?revision=${revision}`),
  };
  const projectSpec = (projectId: string) => {
    const path = `/api/mini/projects/${projectId}`;
    return {
      load: () => get<Specification>(path + "/specification"),
      save: (input: RequirementInput, id?: string) =>
        send<{ id: string; requirement_no: string }>(id ? "put" : "post",
          path + "/requirements" + (id ? "/" + id : ""), input),
      remove: (row: RequirementRow) => send("delete",
        `${path}/requirements/${row.id}?updated_at=${encodeURIComponent(row.updated_at)}`),
    };
  };
  const milestones = (projectId: string) => {
    const path = `/api/mini/projects/${projectId}/milestones`;
    return {
      list: () => get<Milestone[]>(path),
      save: (input: MilestoneInput, id?: string) =>
        send<{ id: string }>(id ? "put" : "post", id ? `${path}/${id}` : path, input),
      review: (row: Milestone, action: MilestoneAction, note?: string) =>
        send<null>("post", `${path}/${row.id}/review`, { action, note, updated_at: row.updated_at }),
      remove: (row: Milestone) =>
        send<null>("delete", `${path}/${row.id}?updated_at=${encodeURIComponent(row.updated_at)}`),
    };
  };
  const getProjectProfile = (id: string) =>
    get<ProjectProfile>(`/api/mini/projects/${id}/profile`);
  const templates = {
    list: () => get<TemplateSummary[]>("/api/mini/project-templates"),
    draft: (projectId: string) => get<ProjectTemplate>(`/api/mini/projects/${projectId}/template-draft`),
    detail: (row: TemplateSummary) => get<ProjectTemplate>(`/api/mini/project-templates/${row.id}`, { org_id: row.org_id }),
    save: ({ id, ...body }: ProjectTemplate) => send<{ id: string }>(
      id ? "put" : "post", id ? `/api/mini/project-templates/${id}` : "/api/mini/project-templates", body),
  };
  const saveProject = (data: Partial<Omit<ProjectProfile, "project_no">> & {
    id?: string;
    project_name: string;
    member_employee_ids?: string[];
    customer_name?: string | null;
    status_code: string;
    pipeline_amount?: number;
    flex_form?: FlexValues;
    knowledge_permissions?: TeamPermissions;
    create_knowledge_base?: boolean;
    knowledge_base_id?: string | null;
    is_knowledge_review_exempt?: boolean;
  }, template?: TemplateSummary) => {
    if (data.id) return send<ProjectRow>("put", `/api/mini/projects/${data.id}`, data);
    if (template) return send<ProjectRow>("post", `/api/mini/project-templates/${template.id}/projects`, {
      ...data, template_updated_at: template.updated_at,
    });
    return send<ProjectRow>("post", "/api/mini/projects", data);
  };

  const getProject = (id: string) =>
    get<
      ProjectRow & {
        contracts: ProjectContract[];
        costs: Array<{
          is_bank_matched?: boolean;
          id: string;
          cost_name: string;
          amount: number;
          occurred_on: string;
        }>;
      }
    >(`/api/mini/projects/${id}`);

  const createContract = (
    projectId: string,
    data: { contract_no: string; currency_code: string; total_amount: number },
  ) =>
    send<ProjectContract>(
      "post",
      `/api/mini/projects/${projectId}/contracts`,
      data,
    );

  const createReceiptPlan = (
    contractId: string,
    data: { plan_month: string; amount: number },
  ) => send("post", `/api/mini/contracts/${contractId}/plans`, data);

  const createReceipt = (
    contractId: string,
    data: { received_on: string; amount: number; remark?: string },
  ) => send("post", `/api/mini/contracts/${contractId}/receipts`, data);

  const createProjectCost = (
    projectId: string,
    data: { cost_name: string; amount: number; occurred_on: string },
  ) => send("post", `/api/mini/projects/${projectId}/costs`, data);

  const getCashLedger = (period_month?: string | null) =>
    get<{
      month_income: number;
      month_expense: number;
      month_net: number;
      accounts: CashAccount[];
      entries: CashEntry[];
      purpose_options: { org_id: string; purpose: string }[];
      checkpoints: CashCheckpoint[];
    }>("/api/mini/cash-ledger", period_month ? { period_month } : {});

  const createCashAccount = (data: {
    account_name: string;
    account_type_code: string;
    opening_balance: number;
    opening_on: string;
  }) => send("post", "/api/mini/cash-accounts", data);

  const createCashEntry = (data: {
    purpose?: string;
    account_id: string;
    occurred_on: string;
    direction_code: string;
    category_code: string;
    amount: number;
    summary?: string;
  }) => send("post", "/api/mini/cash-entries", data);

  const importCashEntries = (
    rows: Array<{
      purpose?: string;
      account_name: string;
      occurred_on: string;
      direction_code: string;
      category_code: string;
      amount: number;
      summary?: string;
    }>,
    org_id?: string,
  ) =>
    send<{ saved: number }>("post", "/api/mini/cash-entries/import", {
      rows,
      org_id,
    });

  const createCashBalance = (data: {
    account_id: string;
    balance_on: string;
    balance_kind_code: string;
    amount: number;
  }) => send("post", "/api/mini/cash-balances", data);

  const listLoans = () => get<LoanRow[]>("/api/mini/loans");

  const createLoan = (data: {
    employee_id: string;
    account_id?: string | null;
    debt_type_code: "employee_loan" | "company_payable";
    amount: number;
    borrowed_on: string;
    remark?: string;
  }) => send("post", "/api/mini/loans", data);

  const repayLoan = (
    id: string,
    data: {
      account_id: string;
      amount: number;
      repaid_on: string;
      request_key?: string;
    },
  ) => send("post", `/api/mini/loans/${id}/repayments`, data);

  const listLoanRepayments = (id: string) =>
    get<LoanRepayment[]>(`/api/mini/loans/${id}/repayments`);

  const listSoftwareClaims = (
    period_month: string,
    params: { page?: number; page_size?: number; org_id?: string } = {},
  ) =>
    get<PagedResult<SoftwareClaimRow>>("/api/mini/software-claims", {
      period_month,
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
      ...(params.org_id ? { org_id: params.org_id } : {}),
    });

  const listReimbursements = (
    params: {
      page?: number;
      page_size?: number;
      keyword?: string;
      status_code?: string;
      occurred_month?: string;
      is_unmatched?: boolean;
      org_id?: string;
    } = {},
  ) =>
    get<PagedResult<ReimbursementRow> & { summary?: ClaimSummary }>("/api/mini/reimbursements", {
      page: params.page ?? 1,
      page_size: params.page_size ?? 20,
      ...(params.keyword ? { keyword: params.keyword } : {}),
      ...(params.status_code ? { status_code: params.status_code } : {}),
      ...(params.is_unmatched ? {is_unmatched:true} : {}),
      ...(params.occurred_month ? { occurred_month: params.occurred_month } : {}),
      ...(params.org_id ? { org_id: params.org_id } : {}),
    });

  const createReimbursement = (data: {
    file_ids?: string[];
    employee_id: string;
    amount: number;
    subject: string;
    occurred_on: string;
  }) => send("post", "/api/mini/reimbursements", data);

  const addReimbursementFiles = (id: string, file_ids: string[]) =>
    send("post", `/api/mini/reimbursements/${id}/attachments`, {
      file_ids,
    });

  const actReimbursement = (
    id: string,
    data: { action: string; account_id?: string; paid_on?: string; payment_note?: string },
  ) => send("post", `/api/mini/reimbursements/${id}/actions`, data);

  const claimMatch = {
    read: (id: string) => get<ClaimMatch>(`/api/mini/reimbursements/${id}/settlement`),
    confirm: (id: string, cash_entry_id: string, other_ids: string[]) =>
      send("post", `/api/mini/reimbursements/${id}/settlement`, { cash_entry_id, other_ids, confirmed: true }),
  };
  const listFixedCosts = () =>
    get<FixedCostRow[]>("/api/mini/fixed-costs");

  const createFixedCost = (data: {
    account_id: string;
    cost_name: string;
    category_code: string;
    monthly_amount: number;
  }) => send("post", "/api/mini/fixed-costs", data);

  const chargeFixedCost = (id: string, period_month: string) =>
    send("post", `/api/mini/fixed-costs/${id}/charges`, { period_month });
  const listSocialBases = () =>
    get<SocialBasis[]>("/api/mini/social-bases");
  const saveSocialBasis = (data: Omit<SocialBasis, "id" | "valid_to">) =>
    send<SocialBasis>("post", "/api/mini/social-bases", data);
  const listSocialBills = () =>
    get<SocialBill[]>("/api/mini/social-bills");
  const getSocialBill = (id: string) =>
    get<SocialDetail>(`/api/mini/social-bills/${id}`);
  const settlementPath = (id: string) => `/api/mini/payrolls/${id}/settlement`;
  const settlement = {
    read: (id: string) => get<Settlement>(settlementPath(id)),
    allocate: (id: string, target: PayTarget, entry: PayEntry, amount: number) =>
      send("post", settlementPath(id), {
        kind_key: target.kind_key, payslip_id: target.payslip_id,
        cash_entry_id: entry.cash_entry_id, amount, available: entry.available,
        remaining: target.remaining, confirmed: true,
      }),
    undo: (id: string, link: string) => send("delete", `${settlementPath(id)}/${link}`),
  };
  return {
    patchProjectTask,
    getTaskOutline,
    projectSpec,
    projectDrafts,
    getGantt,
    shiftSchedule,
    moveProjectTask,
    listTasks,
    getTaskOptions,
    getProjectTask,
    taskCollaboration,
    listProjectTasks,
    saveProjectTask,
    deleteProjectTask,
    listEmployeeAccountBindings,
    listEmployeeAccountOptions,
    bindEmployeeAccount,
    unbindEmployeeAccount,
    listSocialBases,
    saveSocialBasis,
    listSocialBills,
    settlement,
    getSocialBill,
    listSocialPlans,
    listOrganizations,
    listImportHistory,
    getPluginStatus,
    listEmployees,
    saveEmployee,
    listFlexFields,
    createFlexField,
    updateFlexField,
    getPaySetting,
    savePaySetting,
    saveSocialPlan,
    listAttendance,
    saveAttendance,
    listSalaries,
    createSalary,
    calculatePayroll,
    getPayroll,
    updatePayslip,
    closePayroll,
    exportPayroll,
    memberProjects,
    listProjects,
    projectKnowledgeOptions: (project_id?: string) =>
      get<{ reason?: string; org_id: string | null; knowledge_base_id: string | null;
        bases: Array<{ id: string; name: string; is_review_exempt: boolean }> }>(
        "/api/mini/project-knowledge-options", { project_id },
      ),
    projectCollaboration: (id: string) => get<ProjectCollaboration>(`/api/mini/projects/${id}/collaboration`),
    teamOptions: (project_id?: string) =>
      get<ProjectTeamOptions>("/api/mini/project-team-options", { project_id }),
    saveTeamPermissions: (id: string, body: TeamPermissions) =>
      send("put", `/api/mini/projects/${id}/knowledge-permissions`, body),
    projectMessages: (session_id: string, before?: number) =>
      send<ProjectMessage[]>("post", "/api/knowledge/material-library/collaboration-events", { session_id, before }),
    saveProjectAnswer: (baseId: string, document_name: string, content: string) =>
      send("post", `/api/knowledge/bases/${baseId}/documents/manual`, { document_name, content }),
    projectProgress,
    saveProject,
    templates,
    getProjectProfile,
    milestones,
    getProject,
    createContract,
    createReceiptPlan,
    createReceipt,
    createProjectCost,
    getCashLedger,
    setEntryPurpose: (entry_ids: string[], purpose: string | null) =>
      send<{ count: number }>("patch", "/api/mini/cash-entries/purpose", {entry_ids, purpose}),
    createCashAccount,
    createCashEntry,
    importCashEntries,
    projectCash: {
      options: (id: string) => get<ProjectCashOptions>(`/api/mini/cash-entries/${id}/project`),
      match: (id: string, body: { target_id: string; existing_id?: string; cost_name?: string; confirmed: true }) =>
        send<{link_id: string}>("post", `/api/mini/cash-entries/${id}/project`, body),
      undo: (id: string, link: string) =>
        send("delete", `/api/mini/cash-entries/${id}/project/${link}`),
    },
    bank: {
      pending: (org_id: string) => get<BankPending[]>("/api/mini/bank-drafts", { org_id }),
      upload: (org_id: string, content_base64: string, file_name: string) =>
        send<BankReceipt>("post", "/api/mini/bank-drafts", { org_id, content_base64, file_name }),
      download: async (entryId: string) => {
        let name = "银行流水原件.xlsx";
        const blob = await http.request<Blob>("get", "/api/mini/bank-archives/" + entryId + "/download", {}, {
          responseType: "blob",
          beforeResponseCallback(response) {
            const header = String(response.headers["content-disposition"] || "");
            const encoded = /filename\*=UTF-8''([^;]+)/i.exec(header)?.[1];
            if (encoded) name = decodeURIComponent(encoded).replace(/[\\/:*?"<>|]/g, "_");
          }
        });
        if (!blob.type.includes("spreadsheetml.sheet")) throw new Error("下载银行原件失败");
        return { blob, name };
      },
      preview: (id: string, account_id?: string) =>
        get<BankPreview>("/api/mini/bank-drafts/" + id, account_id ? { account_id } : {}),
      revise: (id: string, revision: number, changes: BankChange[]) =>
        send<BankReceipt>("patch", "/api/mini/bank-drafts/" + id + "/revise", { revision, changes }),
      discard: (id: string, revision: number) =>
        send<null>("delete", "/api/mini/bank-drafts/" + id + "?revision=" + revision),
      apply: (id: string, body: { revision: number; preview: string; confirmed: true;
        account_id: string | null; account_name?: string; choices: (BankChange & { match: string })[] }) =>
        send<{ created: number; matched: number; supplemented: number; skipped: number; checkpoint_conflict: boolean }>(
          "post", "/api/mini/bank-drafts/" + id + "/apply", body),
    },
    createCashBalance,
    listLoans,
    createLoan,
    repayLoan,
    listLoanRepayments,
    listReimbursements,
    listSoftwareClaims,
    createReimbursement,
    addReimbursementFiles,
    actReimbursement,
    claimMatch,
    listFixedCosts,
    createFixedCost,
    chargeFixedCost,
  };
}
export function getMiniViewer() {
  return http.request<Envelope<MiniViewer>>("get", "/api/mini/viewer");
}

export function useSampleApi() {
  const context = useBusinessContext();
  return createSampleApi(() => context?.operationOrg.value || "");
}

export function transferSampleEmployee(
  id: string,
  data: {
    target_org_id: string;
    effective_on: string;
    social_plan_id: string;
    preview: boolean;
    preview_key?: string;
  },
) {
  return http.request<
    Envelope<{
      effective_on: string;
      plan_name: string;
      preview_key: string;
      base_amount: string;
      performance_amount: string;
      social_base: string;
      housing_base: string;
    }>
  >("post", `/api/mini/employees/${id}/transfer`, { data });
}

export const deleteSampleRecord = (resource: string, id: string) =>
  http.request<Envelope<{ id: string }>>(
    "delete",
    `/api/mini/records/${resource}/${id}`,
  );

/** 员工自助（本人报销）：不走经营组织上下文。 */
export type SelfInvoiceFile = {
  file_name: string;
  content_type: string;
  file_size: number;
  content_md5: string;
};

export type SelfAttachment = {
  id: string;
  file_name: string;
  file_size: number;
  content_type?: string;
  content_md5?: string;
};

export type SelfExpenseRecord = {
  request_id?: string | null;
  reimbursement_id?: string | null;
  subject: string;
  amount: string | number;
  occurred_on: string;
  status: string;
  request_status?: string;
  source?: string;
  approved?: boolean;
  expires_at?: string;
  employee_name?: string;
  org_name?: string;
  attachments?: SelfAttachment[];
};

export type SelfExpenseList = {
  items: SelfExpenseRecord[];
  total: number;
  page: number;
  page_size: number;
  employee_name: string;
  org_name: string;
};

export type SelfSoftwareClaim = {
  claim_id?: string;
  id?: string;
  period_month: string;
  status: string;
  claimed_amount: string | number;
  applied_amount: string | number;
  expires_at?: string;
  employee_name?: string;
  org_name?: string;
  items?: SoftwareClaimItem[];
  attachments?: SelfAttachment[];
};

export type SelfSoftwareList = {
  items: SelfSoftwareClaim[];
  total: number;
  page: number;
  page_size: number;
};

export type SelfConnectionInfo = {
  name: string;
  transport: string;
  mcp_url: string;
  auth_type: string;
  header_name: string;
};

export type SelfMcpToken = {
  access_token: string;
  token_type: string;
  expires_in: number;
  expires_at: number;
  mcp_url: string;
};

const selfGet = <T>(url: string, params?: object) =>
  http.request<Envelope<T>>("get", url, { params }).then((r) => r.data);

const selfSend = <T>(method: "post" | "put", url: string, data?: object) =>
  http.request<Envelope<T>>(method, url, { data }).then((r) => r.data);

export const selfEmployeeApi = {
  connection: () => selfGet<SelfConnectionInfo>("/api/mini/employee/connection"),
  issueToken: () => selfSend<SelfMcpToken>("post", "/api/mini/employee/token", {}),
  listRequests: (page = 1, page_size = 20) =>
    selfGet<SelfExpenseList>("/api/mini/employee/requests", { page, page_size }),
  getRequest: (id: string) =>
    selfGet<SelfExpenseRecord>(`/api/mini/employee/requests/${id}`),
  getReimbursement: (id: string) =>
    selfGet<SelfExpenseRecord>(`/api/mini/employee/reimbursements/${id}`),
  prepare: (data: {
    request_key: string;
    subject: string;
    amount: string | number;
    occurred_on: string;
    files: SelfInvoiceFile[];
    previous_request_id?: string | null;
  }) => selfSend<SelfExpenseRecord & { question?: string }>("post", "/api/mini/employee/prepare", data),
  revise: (request_id: string) =>
    selfSend("post", "/api/mini/employee/revise", { request_id }),
  uploadTickets: (request_id: string, files: SelfInvoiceFile[]) =>
    selfSend<{ tickets: { id: string; upload: { method: string; url: string; headers: Record<string, string> } }[] }>(
      "post",
      "/api/mini/employee/upload-tickets",
      { request_id, files },
    ),
  completeUpload: (request_id: string, file_id: string) =>
    selfSend("post", "/api/mini/employee/complete-upload", { request_id, file_id }),
  approve: (request_id: string) =>
    selfSend("post", "/api/mini/employee/approve", { request_id }),
  submit: (request_id: string) =>
    selfSend("post", "/api/mini/employee/submit", { request_id }),
  listSoftwareClaims: (page = 1, page_size = 20) =>
    selfGet<SelfSoftwareList>("/api/mini/employee/software-claims", { page, page_size }),
  getSoftwareClaim: (id: string) =>
    selfGet<SelfSoftwareClaim>(`/api/mini/employee/software-claims/${id}`),
  approveSoftwareClaim: (request_id: string) =>
    selfSend("post", "/api/mini/employee/software-claims/approve", { request_id }),
  prepareSoftwareClaim: (data: {
    request_key: string;
    period_month: string;
    items: Array<{
      occurred_on?: string | null;
      billing_month?: string | null;
      amount: string | number;
      merchant_name: string;
      source_code: string;
      note?: string | null;
    }>;
    files: SelfInvoiceFile[];
  }) =>
    selfSend<{ request_id?: string; claim_id?: string; status: string; question?: string }>(
      "post",
      "/api/mini/employee/software-claims/prepare",
      data,
    ),
  uploadSoftwareTickets: (request_id: string, files: SelfInvoiceFile[]) =>
    selfSend<{
      tickets: Array<{
        id: string;
        upload: { method: string; url: string; headers: Record<string, string> };
      }>;
    }>("post", "/api/mini/employee/software-claims/upload-tickets", {
      request_id,
      files,
    }),
  completeSoftwareUpload: (request_id: string, file_id: string) =>
    selfSend<{ status: string }>(
      "post",
      "/api/mini/employee/software-claims/complete-upload",
      { request_id, file_id },
    ),
  changePassword: (data: {
    current_password: string;
    new_password: string;
    confirm_password: string;
  }) => selfSend<{ message?: string }>("post", "/api/mini/employee/change-password", data),
  pair: (browser_code: string) =>
    selfSend<{ authorized: boolean }>("post", "/api/mini/employee/pair", { browser_code }),
};
