import type { CollectionLine, CollectionOptions } from "./eduFeeCollectionTypes";

export function rosterLines(o: CollectionOptions, collectedOn: string, saved?: CollectionLine[]) {
  const creating = saved === undefined;
  saved ??= [];
  const old = new Map(saved.map((l) => [l.student_id, l]));
  const result: CollectionLine[] = o.students.filter((s) =>
    old.has(s.id) || (s.has_bill && Number(s.balance_amount) > 0 && !s.pending_review),
  ).map((s) => ({
    id: "",
    student_id: s.id,
    student_name: s.name,
    student_no: s.student_no,
    amount: creating ? Number(s.balance_amount) : 0,
    collected_on: collectedOn,
    remark: "",
    receivable_amount: s.receivable_amount,
    paid_amount: s.paid_amount,
    balance_amount: s.balance_amount,
    bill_line_count: s.bill_line_count,
    has_bill: s.has_bill,
    selected: creating,
    pending_review: s.pending_review,
    ...(old.has(s.id)
      ? {
          ...old.get(s.id),
          receivable_amount: s.receivable_amount,
          paid_amount: s.paid_amount,
          balance_amount: s.balance_amount,
          bill_line_count: s.bill_line_count,
          has_bill: s.has_bill,
          pending_review: s.pending_review,
          selected: true,
        }
      : {}),
  }));
  for (const l of saved)
    if (!result.some((s) => s.student_id === l.student_id))
      result.push({
        ...l,
        selected: true,
        has_bill: false,
        problem: "学生已不在当前班级，请核对后移除",
      });
  return result;
}

export function updateSelection(line: CollectionLine, checked: boolean) {
  line.selected = checked;
  line.amount = checked ? Number(line.balance_amount) : 0;
}
