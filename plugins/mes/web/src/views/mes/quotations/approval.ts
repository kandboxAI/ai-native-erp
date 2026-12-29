import type { Quote, QuoteLine } from "./api";

export function engineeringPrice(line: QuoteLine) {
  return line.engineering_unit_price ?? line.unit_price;
}

export function engineeringTierPrice(tier: {
  unit_price?: number | null;
  engineering_unit_price?: number | null;
}) {
  return tier.engineering_unit_price ?? tier.unit_price ?? null;
}

export function validRate(value: number | null | undefined) {
  return (
    value == null ||
    (Number.isFinite(value) && value > 0 && value <= 100)
  );
}

export function effectiveRate(
  line: QuoteLine,
  options: { useFinal?: boolean } = {},
) {
  const useFinal = options.useFinal !== false;
  if (useFinal && line.final_review_rate != null) return line.final_review_rate;
  if (line.first_review_rate != null) return line.first_review_rate;
  return 1;
}

export function customerUnitPrice(
  base: number | null | undefined,
  rate: number,
) {
  if (base == null || !Number.isFinite(base)) return null;
  return Math.round((base * rate + Number.EPSILON) * 100) / 100;
}

export function applyCustomerPrices(
  line: QuoteLine,
  options: { useFinal?: boolean } = {},
) {
  const rate = effectiveRate(line, options);
  for (const fee of line.additional_items || []) {
    if (line.tooling_in_unit_price && fee.item_code === "tooling") continue;
    if (fee.is_requested && !fee.is_fixed_price)
      fee.amount = customerUnitPrice(fee.engineering_amount, rate);
  }
  line.unit_price = customerUnitPrice(engineeringPrice(line), rate);
  for (const tier of line.quantity_tiers || []) {
    tier.unit_price = customerUnitPrice(engineeringTierPrice(tier), rate);
  }
  return line;
}

export function hasApprovalPriceChanges(
  quote: Quote,
  original?: Quote,
  stage: "review" | "final_review" = "review",
) {
  if (!original) return false;
  const lines = new Map(original.lines.map((line) => [line.id, line]));
  return quote.lines.some((line) => {
    if (stage === "review" && line.status_code && line.status_code !== "review")
      return false;
    if (
      stage === "final_review" &&
      line.status_code &&
      line.status_code !== "final_review"
    )
      return false;
    const before = lines.get(line.id);
    if (!before) return true;
    const preview = applyCustomerPrices(
      {
        ...line,
        additional_items: line.additional_items?.map(i => ({ ...i })),
        quantity_tiers: (line.quantity_tiers || []).map((tier) => ({ ...tier })),
      },
      { useFinal: stage === "final_review" },
    );
    if (preview.unit_price !== before.unit_price) return true;
    const tiers = new Map(
      (before.quantity_tiers || []).map((tier) => [tier.id, tier.unit_price]),
    );
    return (preview.quantity_tiers || []).some(
      (tier) => tier.unit_price !== tiers.get(tier.id),
    );
  });
}

export function approvalBody(quote: Quote, reason: string, note = "") {
  return {
    version_no: quote.version_no,
    note,
    price_adjustment_reason: reason.trim(),
    lines: quote.lines
      .filter((line) => !line.status_code || line.status_code === "review")
      .map((line) => ({
        id: line.id,
        lead_days: line.lead_days,
        first_review_rate: line.first_review_rate ?? null,
      })),
  };
}

export function finalApprovalBody(quote: Quote, reason: string, note = "") {
  return {
    version_no: quote.version_no,
    note,
    price_adjustment_reason: reason.trim(),
    lines: quote.lines
      .filter((line) => line.status_code === "final_review")
      .map((line) => ({
        id: line.id,
        final_review_rate: line.final_review_rate ?? null,
      })),
  };
}

export function finalReviewSubmission(quote: Quote) {
  const discount = quote.adjustments?.discount ?? null;
  const items = quote.lines.flatMap((line) => {
    if (line.status_code && line.status_code !== "sales_adjustment") return [];
    const fees = line.additional_items ?? (line.additional_item ? [line.additional_item] : []);
    if (new Set(fees.map(i => i.item_code)).size !== fees.length) throw Error("附加项目不能重复");
    return fees.flatMap(item => {
    if (!item || (!item.item_code && item.amount == null)) return [];
    if (item.item_code === "tooling" && (line.tooling_in_unit_price || (item.is_requested && item.engineering_amount == null && item.amount == null))) return [];
    if (!line.id || !quote.additional_item_options?.some((option) => option.item_code === item.item_code))
      throw Error(`${line.drawing_no}：请选择已启用的询价增加项目`);
    if (item.amount == null || !Number.isFinite(item.amount) || item.amount < 0)
      throw Error(`${line.drawing_no}：请填写有效的项目金额`);
    return [{ line_id: line.id, item_code: item.item_code, amount: item.amount, ...(item.is_fixed_price && {is_fixed_price:true}) }];
    });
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
