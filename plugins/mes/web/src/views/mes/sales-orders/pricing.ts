export const DISCOUNTS = [
  { value: "1", label: "不打折" },
  { value: "0.95", label: "九五折" },
  { value: "0.9", label: "九折" },
  { value: "0.85", label: "八五折" },
  { value: "0.8", label: "八折" },
  { value: "0.7", label: "七折" },
  { value: "manual", label: "手动定价" },
];

export function discountLabel(value: string | number | null | undefined) {
  return (
    DISCOUNTS.find((option) => option.value === String(Number(value)))?.label ||
    "手动定价"
  );
}

export function discountValue(value: string | number | null | undefined) {
  return value == null ? "manual" : String(Number(value));
}

export function amountCents(amount: string): bigint | null {
  if (!/^\d{1,16}(\.\d{1,2})?$/.test(amount)) return null;
  const [whole, fraction = ""] = amount.split(".");
  return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
}

export function formatAmount(cents: bigint) {
  const digits = (cents < 0n ? -cents : cents).toString().padStart(3, "0");
  return `${cents < 0n ? "-" : ""}${digits.slice(0, -2)}.${digits.slice(-2)}`;
}

export function lineAmountCents(quantity: number, unitPrice: number) {
  if (!(quantity > 0) || !Number.isFinite(quantity) || !(unitPrice >= 0) || !Number.isFinite(unitPrice))
    return 0n;
  const quantityThousandths = BigInt(quantity.toFixed(3).replace(".", ""));
  const priceCents = amountCents(unitPrice.toFixed(2)) ?? 0n;
  return (quantityThousandths * priceCents + 500n) / 1000n;
}

export function discountPrice(original: number | string, rate: string) {
  // 两位小数原价转为分，用整数倍率计算；底价向上取分，避免低于七折。
  const cents = BigInt(Number(original).toFixed(2).replace(".", ""));
  const minimum = (cents * 70n + 99n) / 100n;
  const discount = BigInt(Math.round(Number(rate) * 100));
  const result = (cents * discount + 50n) / 100n;
  return Number(result < minimum ? minimum : result) / 100;
}

export function applyDiscount(
  row: {
    discount_rate: string;
    unit_price: number;
    adjustment_reason: string;
    is_price_confirmed: boolean;
  },
  original: number | string,
) {
  row.is_price_confirmed = false;
  if (row.discount_rate === "manual") return;
  row.unit_price = discountPrice(original, row.discount_rate);
  if (
    !row.adjustment_reason ||
    row.adjustment_reason.startsWith("订单折扣：")
  ) {
    row.adjustment_reason =
      row.discount_rate === "1"
        ? ""
        : `订单折扣：${discountLabel(row.discount_rate)}`;
  }
}
