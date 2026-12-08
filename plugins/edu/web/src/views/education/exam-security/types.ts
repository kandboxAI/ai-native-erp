export type QuestionType =
  "single" | "multiple" | "judge" | "fill" | "short" | "comprehensive";

export type QuestionDifficulty = "easy" | "medium" | "hard";

export type QuestionStatus =
  "draft" | "pending" | "approved" | "rejected" | "disabled";

export interface ExamQuestion {
  id: string;
  code: string;
  course: string;
  type: QuestionType;
  stem: string;
  options: string[];
  answer: string[];
  analysis: string;
  score: number;
  difficulty: QuestionDifficulty;
  chapter: string;
  knowledgePoint: string;
  tags: string[];
  authorId: string;
  authorName: string;
  source: string;
  status: QuestionStatus;
  reviewComment: string;
  reviewerName: string;
  reviewedAt: string;
  usedCount: number;
  lastUsedAt: string;
  recentExamRound: number;
  similarityRisk: number;
  createdAt: string;
  updatedAt: string;
}

export interface CourseConfig {
  name: string;
  major: string;
  classes: string[];
  chapters: string[];
}

export interface BlueprintRule {
  type: QuestionType;
  count: number;
  score: number;
}

export interface PaperGenerateConfig {
  name: string;
  course: string;
  examType: string;
  targetMajor: string;
  targetClasses: string[];
  duration: number;
  totalScore: number;
  paperCount: number;
  chapters: string[];
  difficultyRatio: Record<QuestionDifficulty, number>;
  excludeRecentCount: number;
  minAuthorCount: number;
  similarityThreshold: number;
  blueprint: BlueprintRule[];
}

export interface PaperQuestion extends ExamQuestion {
  order: number;
  assignedScore: number;
  sectionOrder: number;
}

export interface PaperVersion {
  id: string;
  version: string;
  code: string;
  title: string;
  questions: PaperQuestion[];
  totalScore: number;
  fingerprint: string;
  generatedAt: string;
}

export interface SecurityCheck {
  key: string;
  name: string;
  passed: boolean;
  value: string;
  detail: string;
}

export type PaperTaskStatus =
  | "configuring"
  | "generating"
  | "pending_confirm"
  | "sealed"
  | "delivered"
  | "voided";

export interface PaperTask {
  id: string;
  code: string;
  name: string;
  config: PaperGenerateConfig;
  status: PaperTaskStatus;
  papers: PaperVersion[];
  securityChecks: SecurityCheck[];
  riskLevel: "low" | "medium" | "high";
  creatorId: string;
  creatorName: string;
  generationRound: number;
  createdAt: string;
  generatedAt: string;
  sealedAt: string;
  deliveredAt: string;
}

export type SecurityAction =
  | "generate"
  | "regenerate"
  | "preview_paper"
  | "preview_answer"
  | "download_paper"
  | "download_answer"
  | "print_paper"
  | "print_answer"
  | "seal"
  | "deliver"
  | "void";

export interface SecurityLog {
  id: string;
  taskId: string;
  taskCode: string;
  paperVersion: string;
  action: SecurityAction;
  operatorId: string;
  operatorName: string;
  roleName: string;
  operatedAt: string;
  ip: string;
  result: "success" | "warning";
  detail: string;
}

export interface OperatorInfo {
  id: string;
  name: string;
  roleName: string;
}

export interface GenerateResult {
  task?: PaperTask;
  errors: string[];
}

export interface ExamSecurityState {
  version: number;
  questions: ExamQuestion[];
  tasks: PaperTask[];
  logs: SecurityLog[];
}
