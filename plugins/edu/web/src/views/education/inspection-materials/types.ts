export type InspectionType = "opening" | "annual" | "special" | "quality";

export type InspectionTaskStatus =
  | "pending_generate"
  | "generating"
  | "pending_confirm"
  | "confirmed"
  | "archived";

export type MaterialStatus = "existing" | "generated" | "missing" | "confirmed";

export type MaterialSource = "uploaded" | "ai" | "system";

export interface InspectionMaterial {
  id: string;
  indicatorId?: string;
  title: string;
  fileType: "DOCX" | "PDF" | "XLSX" | "IMG";
  source: MaterialSource;
  status: MaterialStatus;
  required: boolean;
  size: string;
  updatedAt: string;
  summary: string;
  content: string;
  /** 后端返回的原始上传文件名（未上传时为空）。 */
  fileName?: string;
}

export interface InspectionIndicator {
  id: string;
  code: string;
  name: string;
  requirement: string;
  responsibleDepartment: string;
  responsiblePerson: string;
  enabled: boolean;
  materials: InspectionMaterial[];
}

export interface InspectionCategory {
  id: string;
  code: string;
  name: string;
  description: string;
  color: string;
  enabled: boolean;
  indicators: InspectionIndicator[];
}

export interface InspectionTemplate {
  id: string;
  name: string;
  inspectionType: InspectionType;
  version: string;
  enabled: boolean;
  updatedAt: string;
  description: string;
  categories: InspectionCategory[];
}

export interface InspectionTask {
  id: string;
  taskNo: string;
  name: string;
  inspectionType: InspectionType;
  academicTerm: string;
  inspectionDate: string;
  issuer: string;
  owner: string;
  departments: string[];
  templateId: string;
  templateName: string;
  status: InspectionTaskStatus;
  progress: number;
  createdAt: string;
  updatedAt: string;
  remark: string;
  categories: InspectionCategory[];
}

export interface InspectionTaskInput {
  name: string;
  inspectionType: InspectionType;
  academicTerm: string;
  inspectionDate: string;
  issuer: string;
  owner: string;
  departments: string[];
  templateId: string;
  remark: string;
}

export interface ExportRecord {
  id: string;
  taskId: string;
  formats: Array<"DOCX" | "PDF" | "XLSX" | "ZIP">;
  fileName: string;
  createdAt: string;
  status: "completed";
}

export interface TaskSummary {
  total: number;
  active: number;
  pendingConfirm: number;
  archived: number;
  missingMaterials: number;
}
