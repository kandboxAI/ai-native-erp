import { requestApi } from "@/api/client";

export interface PurchaseNoticeStudent {
  target_id: string;
  student_name: string;
  is_declined: boolean;
  can_decline: boolean;
}

const base = "/api/education/insurance-policies/purchase-notices";

export const getFamilyPurchaseNotice = (noticeId: string) =>
  requestApi<{
    notice: { class_name: string; insurance_type_name: string; insurance_year: number; closes_at: string; purchase_instructions: string };
    students: PurchaseNoticeStudent[];
    statement_key: string;
    statement: string;
  }>({ path: base + "/" + encodeURIComponent(noticeId) + "/family" });

export const confirmPurchaseWaiver = (targetId: string, statementKey: string) =>
  requestApi<{ confirmed: boolean }>({
    path: base + "/waivers/" + encodeURIComponent(targetId),
    method: "POST",
    data: { statement_key: statementKey },
  });

