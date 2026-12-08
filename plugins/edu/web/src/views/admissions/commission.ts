/** 佣金规则预留：减免越多佣金越少。具体系数后续再改。 */
export const COMMISSION_RULE = {
  basePerStudent: 800,
  reductionFactor: 0.2,
  note: "每招 1 名已缴清学生基础佣金 800 元；学费减免每 1 元扣佣金 0.2 元。规则待定。"
};

export function commissionOf(tuitionReduction: number) {
  const reduction = Math.max(0, Number(tuitionReduction) || 0);
  return Math.max(
    0,
    Math.round(
      COMMISSION_RULE.basePerStudent -
        reduction * COMMISSION_RULE.reductionFactor
    )
  );
}

export function settlementOf(
  students: Array<{
    title?: string;
    student_name?: string;
    paid?: string;
    tuition_reduction?: number;
    program?: string;
  }>
) {
  const rows = students.map(item => {
    const paid = item.paid === "是" || item.paid === "已缴清";
    const reduction = Number(item.tuition_reduction) || 0;
    return {
      name: item.title || item.student_name || "未命名",
      program: item.program || "",
      paid,
      tuition_reduction: reduction,
      commission: paid ? commissionOf(reduction) : 0
    };
  });
  return {
    count: rows.length,
    paidCount: rows.filter(item => item.paid).length,
    totalReduction: rows.reduce((sum, item) => sum + item.tuition_reduction, 0),
    totalCommission: rows.reduce((sum, item) => sum + item.commission, 0),
    rows
  };
}
