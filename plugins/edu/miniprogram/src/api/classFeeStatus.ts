import { requestApi } from "@/api/client";

export type FeeStatus = "paid" | "partial" | "unpaid" | "no_bill";

export type ClassFeeStatusItem = {
  student_id: string;
  student_no: string | null;
  student_name: string | null;
  class_name: string | null;
  status: FeeStatus;
  status_label: string;
};

export type ClassFeeStatus = {
  is_head_teacher: boolean;
  classes: { id: string; name: string }[];
  class_id: string | null;
  class_name: string | null;
  items: ClassFeeStatusItem[];
  summary: {
    student_count: number;
    paid_count: number;
    partial_count: number;
    unpaid_count: number;
    no_bill_count: number;
  };
};

export const getClassFeeStatus = (classId?: string) =>
  requestApi<ClassFeeStatus>({
    path: "/api/education/fee/class-fee-status",
    data: { class_id: classId },
  });
