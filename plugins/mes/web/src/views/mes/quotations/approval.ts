import type { Quote, QuoteLine } from "./api";

export function hasApprovalPriceChanges(quote: Quote, original?: Quote) {
  if (!original) return false;
  const lines = new Map(original.lines.map((line) => [line.id, line]));
  return quote.lines.some((line) => {
    const before = lines.get(line.id);
    if (!before || line.unit_price !== before.unit_price) return true;
    const tiers = new Map(
      (before.quantity_tiers || []).map((tier) => [tier.id, tier.unit_price]),
    );
    return (line.quantity_tiers || []).some(
      (tier) => tier.unit_price !== tiers.get(tier.id),
    );
  });
}

export function approvalBody(quote: Quote, reason: string, note = "") {
  return {
    version_no: quote.version_no,
    note,
    price_adjustment_reason: reason.trim(),
    lines: quote.lines.map((line) => ({
      id: line.id,
      lead_days: line.lead_days,
      unit_price: line.unit_price,
      quantity_tiers: (line.quantity_tiers || []).map((tier) => ({
        id: tier.id,
        unit_price: tier.unit_price,
      })),
    })),
  };
}

export function finalReviewSubmission(quote: Quote) {
  const discount = quote.adjustments?.discount ?? null;
  const items = quote.lines.flatMap((line) => {
    const item = line.additional_item;
    if (!item || (!item.item_code && item.amount == null)) return [];
    if (!line.id || !quote.additional_item_options?.some((option) => option.item_code === item.item_code))
      throw Error(`${line.drawing_no}：请选择已启用的询价增加项目`);
    if (item.amount == null || !Number.isFinite(item.amount) || item.amount < 0)
      throw Error(`${line.drawing_no}：请填写有效的项目金额`);
    return [{ line_id: line.id, item_code: item.item_code, amount: item.amount }];
  });
  if (discount) {
    if (!Number.isFinite(discount.quantity) || discount.quantity <= 0)
      throw Error("请填写有效的折扣数量");
    if (!Number.isFinite(discount.unit_price) || discount.unit_price < 0)
      throw Error("请填写有效的折扣单价");
  }
  return {
    version_no: quote.version_no,
    additional_items: items,
    discount: discount && { quantity: discount.quantity, unit_price: discount.unit_price },
  };
}

export function originalLine(quote: Quote | undefined, line: QuoteLine) {
  return quote?.lines.find((item) => item.id === line.id);
}
