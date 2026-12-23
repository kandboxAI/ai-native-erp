import type { Quote } from "./api";
import {
  applyCustomerPrices,
  engineeringPrice,
  validRate,
} from "./approval";

export function validateRequirements(quote: Quote, submitting = false) {
  if (!quote.title.trim()) throw Error("请填写询价名称");
  if (!quote.customer_id) throw Error("请选择客户");
  if (!quote.lines.length) throw Error("请至少录入一项货品");
  quote.lines.forEach((line, index) => {
    const missing: string[] = [];
    if (!line.drawing_no.trim()) missing.push("图号");
    if (!line.description.trim()) missing.push("描述");
    if (!Number.isFinite(line.quantity) || line.quantity <= 0)
      missing.push("有效数量");
    if (!line.customer_material.trim()) missing.push("客户材料");
    if (missing.length)
      throw Error(
        `${line.drawing_no || `第 ${index + 1} 项货品`}：请填写${missing.join("、")}`,
      );
    if (submitting && !line.files.length)
      throw Error(`${line.drawing_no}：请上传图纸或模型`);
  });
}

export function lineEditable(line: Quote["lines"][number]) {
  return !line.status_code || ["pending", "returned"].includes(line.status_code);
}

function validWeight(weight: number | null) {
  return weight != null && Number.isFinite(weight) && weight > 0;
}

export function lineReady(line: Quote["lines"][number]) {
  return (
    !!line.quoted_material.trim() &&
    validWeight(line.weight_kg) &&
    line.unit_price != null &&
    Number.isFinite(line.unit_price) &&
    line.unit_price >= 0 &&
    (line.quantity_tiers || []).every(
      (tier) =>
        tier.unit_price != null &&
        Number.isFinite(tier.unit_price) &&
        tier.unit_price >= 0,
    )
  );
}

export function engineeringSubmitCounts(quote: Quote) {
  const editable = quote.lines.filter((line) => lineEditable(line));
  return {
    readyCount: editable.filter((line) => lineReady(line)).length,
    remainCount: editable.filter((line) => !lineReady(line)).length,
  };
}

export function validateEngineering(quote: Quote) {
  if (!quote.lines.length) throw Error("请至少录入一项货品");
  const ready = quote.lines.filter((line) => lineEditable(line) && lineReady(line));
  if (!ready.length) {
    const missing = quote.lines.find(
      (line) => lineEditable(line) && !validWeight(line.weight_kg),
    );
    if (missing)
      throw Error(`${missing.drawing_no}：请填写大于 0 的单件净重（kg）`);
    throw Error("请至少完成一项货品的材料、工程原价、单件净重和数量档后再提交初审");
  }
}

export function validateApproval(quote: Quote) {
  const lines = quote.lines.filter(
    (line) => !line.status_code || line.status_code === "review",
  );
  if (!lines.length) throw Error("当前没有待初审的货品");
  lines.forEach((line) => {
    const missing: string[] = [];
    if (!line.quoted_material.trim()) missing.push("报价采用材料");
    const base = engineeringPrice(line);
    if (base == null || !Number.isFinite(base) || base < 0)
      missing.push("有效工程原价");
    if (missing.length)
      throw Error(`${line.drawing_no}：请填写${missing.join("、")}`);
    if (!validRate(line.first_review_rate))
      throw Error(`${line.drawing_no}：请填写有效的初审系数`);
    if (
      (line.quantity_tiers || []).some((tier) => {
        const price = tier.engineering_unit_price ?? tier.unit_price;
        return price == null || !Number.isFinite(price) || price < 0;
      })
    )
      throw Error(`${line.drawing_no}：请完成所有数量档的报价`);
    const preview = applyCustomerPrices(
      {
        ...line,
        quantity_tiers: (line.quantity_tiers || []).map((tier) => ({ ...tier })),
      },
      { useFinal: false },
    );
    if (
      preview.unit_price == null ||
      preview.unit_price > 100000000 ||
      (preview.quantity_tiers || []).some(
        (tier) => tier.unit_price == null || tier.unit_price > 100000000,
      )
    )
      throw Error(`${line.drawing_no}：对客单价超出允许范围`);
    if (
      line.lead_days == null ||
      !Number.isInteger(line.lead_days) ||
      line.lead_days < 1 ||
      line.lead_days > 3650
    )
      throw Error(`${line.drawing_no}：请填写最终交期（1–3650 个自然日）`);
  });
}

export function validateFinalApproval(quote: Quote) {
  const lines = quote.lines.filter((line) => line.status_code === "final_review");
  if (!lines.length) throw Error("当前没有待复审的货品");
  lines.forEach((line) => {
    if (!validRate(line.final_review_rate))
      throw Error(`${line.drawing_no}：请填写有效的复审系数`);
    const preview = applyCustomerPrices(
      {
        ...line,
        quantity_tiers: (line.quantity_tiers || []).map((tier) => ({ ...tier })),
      },
      { useFinal: true },
    );
    if (
      preview.unit_price == null ||
      preview.unit_price > 100000000 ||
      (preview.quantity_tiers || []).some(
        (tier) => tier.unit_price == null || tier.unit_price > 100000000,
      )
    )
      throw Error(`${line.drawing_no}：对客单价超出允许范围`);
  });
}
