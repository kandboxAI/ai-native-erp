import { requestApi } from "@/api/client";
import type { FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";

export interface Option { label: string; value: string; org_id?: string; academic_year_id?: string; children?: Option[] }

/** 组织使用单列选择；兼容旧接口的树形候选并展开为平面选项。 */
export function flattenOptions(options: Option[] | undefined): Option[] {
  const flat: Option[] = [];
  for (const option of options || []) {
    const { children, ...item } = option;
    flat.push(item);
    if (children?.length) flat.push(...flattenOptions(children));
  }
  return flat;
}
export interface Quota { major_id: string; quota: number; used_count: number; remaining_count: number }
export interface Campaign extends Option {
  id: string; org_id: string; academic_year_id: string; campaign_name: string; start_date: string; end_date: string;
  status_code: string; introduction?: string; quotas: Quota[]; remaining_count: number;
}
export interface ApplicationBody {
  recruitment_source?: string | null;
  guardian_name?: string | null;
  guardian_mobile?: string | null;
  enrollment_progress_code?: keyof typeof enrollmentProgressLabels;
  identity_no?: string | null;
  org_id: string; full_name: string; campaign_id: string; major_id: string;
  teacher_id: string | null; term_id: string | null; // 提交时 term_id 必填；表单初始可为 null
  gender_code: string | null; mobile: string | null;
  email: string | null; cohort: number; applied_at: string;
  residence_type_code: string | null; category_code: string | null;
  requested_tuition_reduction: string;
  selected_fee_item_ids?: string[];
  expected_updated_at?: string;
}
export interface FeePackageItem {
  fee_item_id: string; fee_item_name: string; standard_name: string;
  standard_unit_price: string; unit_price: string; reduction_applied: string;
  selected_by_default: boolean;
}
export interface FeePackage {
  items: FeePackageItem[]; total_amount: string; valid_on: string;
}
export const enrollmentProgressLabels = {
  interested: "有意向",
  awaiting_payment: "待缴费",
  awaiting_enrollment: "待入学",
  enrolled: "已入学",
  cancelled: "已取消",
} as const;
export interface Application extends ApplicationBody {
  can_edit_progress?: boolean;
  identity_no_masked?: string | null;
  payment_problem?: string | null;
  id: string; application_no: string; updated_at: string; status_code: string;
  is_payment_confirmed: boolean; paid_on: string | null;
  enrollment_progress_code: keyof typeof enrollmentProgressLabels;
}
export type AdmissionOptions = Record<string, Option[]> & { campaign: Campaign[] };
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface WorkLog {
  id: string; teacher_id: string; punched_at: string; location: string | null;
  description: string; updated_at: string; photos: FileItem[];
}
export interface WorkLogBody {
  teacher_id: string; punched_at: string; location: string | null; description: string;
  photo_ids: string[]; expected_updated_at?: string;
}
export const applicationOptions = () => requestApi<AdmissionOptions>({ path: "/api/admission_application/options" });
export const getFeePackage = (params: {
  org_id?: string; major_id: string; cohort: number;
  residence_type_code?: string | null; applied_at?: string;
  requested_tuition_reduction?: string;
}) => requestApi<FeePackage>({ path: "/api/admission_application/fee-package", data: params });
export const listApplications = (page: number, filters: {
  keyword?: string; enrollment_progress_code?: string; campaign_id?: string;
}) => requestApi<Page<Application>>({
  path: "/api/admission_application/list",
  data: { page, page_size: 20, ...filters },
});
export const saveApplication = (body: ApplicationBody, id?: string) => requestApi<Application>({
  path: id ? `/api/admission_application/update/${encodeURIComponent(id)}` : "/api/admission_application/create",
  method: id ? "PUT" : "POST", data: body,
});
export const cancelApplication = (row: Application) => requestApi({
  path: `/api/admission_application/delete/${encodeURIComponent(row.id)}?expected_updated_at=${encodeURIComponent(row.updated_at)}`,
  method: "DELETE",
});
export const campaignOptions = () => requestApi<AdmissionOptions>({ path: "/api/admission_campaign/options" });
export const listCampaigns = (page: number, keyword?: string, status_code?: string) => requestApi<Page<Campaign>>({
  path: "/api/admission_campaign/list", data: { page, page_size: 20, keyword, status_code },
});
export const workLogTeachers = () => requestApi<Option[]>({ path: "/api/admission_work_log/teachers" });
export const listWorkLogs = (teacher_id: string, page: number) => requestApi<Page<WorkLog>>({
  path: "/api/admission_work_log/list", data: { teacher_id, page, page_size: 20 },
});
export const saveWorkLog = (body: WorkLogBody, id?: string) => requestApi<WorkLog>({
  path: id ? `/api/admission_work_log/update/${encodeURIComponent(id)}` : "/api/admission_work_log/create",
  method: id ? "PUT" : "POST", data: body,
});
export const deleteWorkLog = (row: WorkLog) => requestApi({
  path: `/api/admission_work_log/delete/${encodeURIComponent(row.id)}?expected_updated_at=${encodeURIComponent(row.updated_at)}`,
  method: "DELETE",
});
