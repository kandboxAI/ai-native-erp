export type DestinationType =
  | "employed"
  | "further_study"
  | "flexible"
  | "entrepreneurship"
  | "unemployed"
  | "not_seeking";

export type MaterialStatus = "none" | "submitted" | "approved" | "rejected";

export function isEmployedDestination(type: DestinationType | "") {
  return type === "employed" || type === "flexible" || type === "entrepreneurship";
}

export type FollowUpStatus =
  "pending_visit" | "rectifying" | "corrected" | "verified";

export interface EvidenceFile {
  id: string;
  name: string;
  sizeLabel: string;
  uploadedAt: string;
  uploadedBy: string;
}

export interface EmploymentStudent {
  id: string;
  studentId?: string;
  /** 是否已登记毕业去向（名单里未登记的学生也会列出） */
  registered?: boolean;
  cohort: string;
  department: string;
  major: string;
  className: string;
  teacherAccount: string;
  studentNo: string;
  studentName: string;
  phone: string;
  /** 未登记时为空字符串（后端不再用 "unregistered" 之类的伪枚举） */
  destinationType: DestinationType | "";
  companySchool: string;
  positionMajor: string;
  industry: string;
  region: string;
  organizationType: string;
  monthlySalary: number | null;
  confirmedAt: string;
  materials: EvidenceFile[];
  materialStatus: MaterialStatus;
  submittedAt: string;
  submittedBy: string;
  reviewedAt: string;
  reviewedBy: string;
  reviewNote: string;
}

export interface FollowUpRecord {
  id: string;
  studentId: string;
  studentNo: string;
  studentName: string;
  major: string;
  className: string;
  type: "superior_check" | "phone_follow_up" | "onsite_follow_up";
  method: string;
  contact: string;
  plannedAt: string;
  completedAt: string;
  result: string;
  issue: string;
  rectification: string;
  returnReason: string;
  deadline: string;
  status: FollowUpStatus;
  owner: string;
  verifiedAt: string;
  verifiedBy: string;
}

export interface ExportRecord {
  id: string;
  fileName: string;
  exportedAt: string;
  exportedBy: string;
  rowCount: number;
  scope: string;
}

export interface EmploymentState {
  students: EmploymentStudent[];
  followUps: FollowUpRecord[];
  exports: ExportRecord[];
}
