import { requestApi } from "@/api/client";

interface PolicySummary {
  id: string;
  insurer_name: string;
  policy_no: string;
  effective_at: string;
  expiry_at: string;
}

export interface StudentInsuranceRecord {
  student_id: string;
  student_name: string;
  student_no: string;
  insurance: {
    type_code: string;
    type_name: string;
    is_registered: boolean;
    has_waiver: boolean;
    policies: PolicySummary[];
  }[];
}

export const listInsuranceRecords = (data: { year?: number; keyword?: string; page: number }) =>
  requestApi<{
    items: StudentInsuranceRecord[];
    total: number;
    can_search: boolean;
    year: number;
  }>({
    path: "/api/education/insurance-policies/mobile-records",
    data,
  });

