export type FeeMoney = number | string;
export interface CollectionReminderRequest {
  class_id: string;
  fee_item_id: string;
  period_key: string;
  student_ids: string[];
}
export interface CollectionReminderResult {
  reminded_count: number;
  missing_account_count: number;
  ineligible_count: number;
}
export interface BillDetail {
  bill_no: string;
  bill_line_id: string;
  receivable_amount: FeeMoney;
  paid_amount: FeeMoney;
  balance_amount: FeeMoney;
  allocation_amount: FeeMoney;
}
export interface CollectionLine {
  id: string;
  student_id: string;
  student_name: string;
  student_no: string;
  amount: FeeMoney;
  collected_on: string;
  remark: string;
  payment_id?: string;
  receivable_amount: FeeMoney;
  paid_amount: FeeMoney;
  balance_amount: FeeMoney;
  current_balance_amount?: FeeMoney;
  bill_line_count: number;
  problem?: string | null;
  bill_details?: BillDetail[];
  selected?: boolean;
  has_bill?: boolean;
  pending_review?: boolean;
}
export interface CollectionBatch {
  id: string;
  class_id: string;
  fee_item_id: string;
  period_key: string | null;
  period_label?: string;
  class_name?: string;
  item_name?: string;
  status_code: string;
  status_name: string;
  revision: number;
  remark: string;
  return_reason?: string;
  created_at?: string;
  can_edit?: boolean;
  can_review?: boolean;
  can_post?: boolean;
  has_bill_changes?: boolean;
  lines: CollectionLine[];
}
export interface CollectionOptions {
  classes: { id: string; name: string }[];
  class_id: string | null;
  fee_items: { id: string; name: string }[];
  fee_item_id: string | null;
  periods: {
    key: string;
    label: string;
    start: string | null;
    end: string | null;
    is_current_month: boolean;
  }[];
  period_key: string | null;
  students: {
    id: string;
    name: string;
    student_no: string;
    receivable_amount: FeeMoney;
    paid_amount: FeeMoney;
    balance_amount: FeeMoney;
    bill_line_count: number;
    has_bill: boolean;
    pending_review?: boolean;
  }[];
  pay_methods: { id: string; name: string }[];
  can_manage: boolean;
  can_review: boolean;
  can_post: boolean;
}
