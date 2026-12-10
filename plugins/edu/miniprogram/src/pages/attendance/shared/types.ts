export type RoleKey =
  | "student"
  | "parent"
  | "teacher"
  | "staff"
  | "principal"
  | "admissions";
export type DepartmentKey =
  "教务科" | "学生科" | "后勤科" | "招生科" | "财务科" | "团委";
export type AttendanceStatus =
  "正常" | "迟到" | "早退" | "缺卡" | "缺勤" | "请假";
export type AttendanceException = "迟到" | "早退" | "缺卡";
export type RequestKind = "leave" | "makeup";

export interface RoleProfile {
  role: RoleKey;
  roleName: string;
  name: string;
  subtitle: string;
  avatarText: string;
  studentId?: string;
  className?: string;
  classCode?: string;
  teacherCode?: string;
  headTeacherClassCode?: string;
  department?: DepartmentKey;
}

export interface AccountSession {
  tenantId?: string;
  userId: string;
  profileId?: string;
  email: string;
  displayName: string;
  avatarUrl?: string;
  roles: string[];
  permissions: string[];
  accessToken: string;
  refreshToken: string;
  expiresAt: number;
  role: RoleKey;
  department: DepartmentKey;
  teacherCode?: string;
  classCode?: string;
  studentId?: string;
}

export type SatisfactionRating =
  | "very_satisfied"
  | "satisfied"
  | "dissatisfied"
  | "very_dissatisfied";

export interface SatisfactionSurveyListItem {
  id: string;
  title: string;
  month: string;
  className: string;
  deadline: string;
  status: "published" | "closed";
  itemCount: number;
  submitted: boolean;
  submittedAt?: string;
}

export interface SatisfactionSurveyDetail {
  id: string;
  title: string;
  month: string;
  className: string;
  deadline: string;
  status: "published" | "closed";
  submitted: boolean;
  items: Array<{
    id: string;
    courseName: string;
    instructorName: string;
  }>;
}

export type TimetableView = "class" | "teacher";

export interface TimetableSlot {
  id: string;
  name: string;
  sortNo: number;
  startTime?: string;
  endTime?: string;
  schedulable: boolean;
  fixedActivity: boolean;
  fixedActivityName?: string;
}

export interface TimetableEntry {
  id: string;
  occurrenceKey?: string;
  classId: string;
  className: string;
  courseName: string;
  weekday: number;
  startSlotId: string;
  occupiedSlotIds: string[];
  consecutivePeriods: number;
  roomName: string;
  leadInstructorName: string;
  assistantInstructorName?: string;
  deliveryMode: "offline" | "online" | "online_joint";
  jointGroupCode?: string;
  remark?: string;
  occurrenceCode?: string;
  changeLabel?: string;
  isTeaching?: boolean;
}

export interface PublishedTimetable {
  available: boolean;
  plan: {
    id: string;
    termName?: string;
    planName: string;
    versionNo: number;
    publishedAt?: string;
  } | null;
  view: TimetableView;
  resource: { value: string; label: string; code?: string } | null;
  timeSlots: TimetableSlot[];
  entries: TimetableEntry[];
  dataSource?: "server" | "demo";
  date?: string;
  calendarNote?: string;
}

export type ScheduleChangeType = "swap" | "substitute" | "self_study";
export type ScheduleChangeStatus =
  | "pending_counterpart"
  | "pending_approval"
  | "approved"
  | "counterpart_rejected"
  | "rejected"
  | "withdrawn";

export interface ScheduleChangeEntry {
  id: string;
  classId: string;
  classCode?: string;
  className: string;
  courseId: string;
  courseName: string;
  weekday: number;
  slotId: string;
  slotName: string;
  consecutivePeriods: number;
  roomName: string;
  leadInstructorId: string;
  leadInstructorName: string;
  assistantInstructorId?: string;
  assistantInstructorName?: string;
  deliveryMode: string;
  jointGroupCode?: string;
}

export interface ScheduleChangeAudit {
  id: string;
  action: string;
  actionLabel: string;
  actorType: string;
  fromStatus?: string;
  toStatus: string;
  toStatusLabel: string;
  note?: string;
  createdAt?: string;
}

export interface ScheduleChangeItem {
  isApplicant?: boolean;
  canConfirm?: boolean;
  canWithdraw?: boolean;
  id: string;
  requestNo: string;
  changeType: ScheduleChangeType;
  changeTypeLabel: string;
  status: ScheduleChangeStatus;
  statusLabel: string;
  applicantInstructorId: string;
  applicantInstructorName: string;
  applicantInstructorCode: string;
  applicantRole: "lead" | "assistant";
  counterpartInstructorId?: string;
  counterpartInstructorName?: string;
  counterpartInstructorCode?: string;
  originalDate: string;
  targetDate?: string;
  originalEntry: ScheduleChangeEntry;
  targetEntry?: ScheduleChangeEntry;
  affectedClasses: { id: string; code?: string; name: string }[];
  reason: string;
  counterpartNote?: string;
  reviewNote?: string;
  submittedAt?: string;
  audits: ScheduleChangeAudit[];
}

export interface ScheduleChangeOptions {
  term: { id: string; name: string; startDate: string; endDate: string };
  plan: { id: string; name: string };
  currentTeacherId: string;
  entries: ScheduleChangeEntry[];
  applicantEntries: ScheduleChangeEntry[];
  coverTeachersByCourse: Record<string, string[]>;
  teachers: { value: string; label: string; code: string }[];
}

export interface Student {
  id: string;
  name: string;
  className: string;
  dorm: string;
  avatarColor: string;
}

export interface AttendanceRecord {
  id: string;
  studentId: string;
  studentName: string;
  className: string;
  date: string;
  session: string;
  checkIn?: string;
  checkOut?: string;
  status: AttendanceStatus;
  exceptions?: AttendanceException[];
  source: string;
  disposition: "无需处理" | "待处理" | "已处理";
  note?: string;
}

export interface TimelineItem {
  title: string;
  time: string;
  description: string;
  tone: "done" | "current" | "muted" | "danger";
}

export interface CampusRequest {
  id: string;
  kind: RequestKind;
  studentId: string;
  studentName: string;
  className: string;
  applicant: string;
  createdAt: string;
  status: string;
  currentHandler: string;
  reason: string;
  note?: string;
  leaveType?: "病假" | "事假" | "其他";
  startDate?: string;
  endDate?: string;
  days?: number;
  attachment?: string;
  makeupDate?: string;
  makeupSession?: string;
  timeline: TimelineItem[];
}

export interface NoticeItem {
  id: string;
  title: string;
  summary: string;
  content: string;
  category: string;
  publisher: string;
  publishedAt: string;
  pinned?: boolean;
}

export interface MessageItem {
  id: string;
  title: string;
  content: string;
  category: "审批" | "考勤" | "公告" | "物资" | "成绩" | "系统";
  time: string;
  read: boolean;
  target?: string;
  audienceRoles?: RoleKey[];
  audienceDepartments?: DepartmentKey[];
  recipientName?: string;
}

export interface GradeResultItem {
  id: string;
  sheetId: string;
  schoolYear: string;
  termName: string;
  examType: string;
  className: string;
  programName?: string;
  courseCode: string;
  courseName: string;
  score: number | null;
  grade: string;
  publishedAt?: string;
}

export interface GradeStudentOption {
  id: string;
  studentNo: string;
  name: string;
  className: string;
  programName?: string;
}

export type CoursewareFileType = "ppt" | "pdf" | "word" | "image" | "video";

export interface CoursewareItem {
  id: string;
  title: string;
  fileName: string;
  fileType: CoursewareFileType;
  extension: string;
  sizeLabel: string;
  courseName: string;
  teacherName: string;
  classNames: string[];
  canShare?: boolean;
  publishedAt: string;
  description: string;
}

export interface MobileGradeResults {
  students: GradeStudentOption[];
  currentStudentId?: string;
  results: GradeResultItem[];
}

export interface MaterialItem {
  id: string;
  name: string;
  category: string;
  warehouse: string;
  stock: number;
  safetyStock: number;
  unit: string;
  expiryDate?: string;
  status: "正常" | "库存不足";
  qrCode: string;
}

export interface MaterialRequestItem {
  materialId: string;
  materialName: string;
  quantity: number;
  issuedQuantity: number;
  unit: string;
}

export interface MaterialAuditItem {
  time: string;
  operator: string;
  role: string;
  action: string;
  fromStatus: string;
  toStatus: string;
  note?: string;
}

export interface MaterialRequest {
  id: string;
  applicant: string;
  applicantRole: string;
  department: string;
  purpose: string;
  expectedDate: string;
  urgency: "普通" | "紧急";
  location?: string;
  attachment?: string;
  status: string;
  currentHandler: string;
  createdAt: string;
  qrCode: string;
  items: MaterialRequestItem[];
  audit: MaterialAuditItem[];
}

export interface MaterialTransaction {
  id: string;
  direction: "入库" | "出库";
  businessType: string;
  materialId: string;
  materialName: string;
  quantity: number;
  balance: number;
  unit: string;
  warehouse: string;
  businessNo: string;
  operator: string;
  createdAt: string;
  recipient?: string;
  department?: string;
  purpose?: string;
  requestId?: string;
  returnedQuantity?: number;
}
