import type { ManualCost, QuoteLine } from "./api";

export type MaterialOption = {
  name: string;
  aliases: string[];
  density: number | null;
  price_per_kg: number | null;
  price_unit: "kg" | "mm";
  condition: string;
  converted_price?: number;
  currency?: string;
  rate?: string;
  rate_date?: string;
};
// 按六位人民币单价、八位汇率转为整数计算，半分向上取整。
export function convertedPrice(cny: number, rate?: number | null) {
  if (
    !rate ||
    rate <= 0 ||
    rate > 1000000 ||
    !Number.isFinite(rate) ||
    !(cny > 0) ||
    cny > 100000000
  )
    return undefined;
  const price = BigInt(cny.toFixed(6).replace(".", ""));
  const divisor = BigInt(rate.toFixed(8).replace(".", ""));
  if (!divisor) return undefined;
  const cents = (price * BigInt(10000) + divisor / BigInt(2)) / divisor;
  if (cents > BigInt(0) && cents <= BigInt(10000000000))
    return Number(cents) / 100;
}
export function materialSource(row: CostRow, library: MaterialOption[]) {
  if (row.form.cny_price_per_kg) return row.form.cny_price_per_kg;
  const key = row.material.trim().toLowerCase();
  if (!key) return;
  const matches = library.filter((item) =>
    [item.name, ...item.aliases].some(
      (value) => value.trim().toLowerCase() === key,
    ),
  );
  if (
    matches.length === 1 &&
    matches[0].price_unit === "kg" &&
    matches[0].price_per_kg
  )
    return Number(matches[0].price_per_kg);
}
export function materialDefaults(
  option: MaterialOption,
  currency: string,
  rate?: number | null,
) {
  const cny =
    option.price_unit === "kg" && option.price_per_kg != null
      ? Number(option.price_per_kg)
      : undefined;
  return {
    cny_price_per_kg: cny,
    density: option.density == null ? undefined : Number(option.density),
    price_per_kg:
      currency === "CNY"
        ? cny
        : rate !== undefined
          ? convertedPrice(cny || 0, rate)
          : option.price_unit === "kg" &&
              option.currency === currency &&
              option.converted_price != null
            ? Number(option.converted_price)
            : undefined,
  };
}
export function costForm(line: QuoteLine): Partial<ManualCost> {
  if (!line.manual_cost) return { shape: "block" };
  const { shape, ...values } = line.manual_cost;
  return {
    shape,
    ...Object.fromEntries(
      Object.entries(values).map(([k, v]) => [k, Number(v)]),
    ),
  };
}
export function costInputs(form: Partial<ManualCost>): ManualCost | undefined {
  const {
    shape,
    length_mm,
    width_mm,
    height_mm,
    diameter_mm,
    density,
    price_per_kg,
    minutes,
    hourly_rate,
  } = form;
  if (
    !length_mm ||
    !density ||
    price_per_kg == null ||
    minutes == null ||
    hourly_rate == null
  )
    return;
  const common = {
    length_mm,
    density,
    price_per_kg,
    minutes,
    hourly_rate,
    ...(form.cny_price_per_kg
      ? { cny_price_per_kg: form.cny_price_per_kg }
      : {}),
  };
  if (shape === "round" && diameter_mm)
    return { ...common, shape, diameter_mm };
  if (shape === "block" && width_mm && height_mm)
    return { ...common, shape, width_mm, height_mm };
}
export function manualChanges(
  line: QuoteLine,
  inputs: ManualCost,
  material: string,
  amount: number,
): Partial<QuoteLine> {
  return {
    manual_cost: inputs,
    quoted_material: material.trim(),
    unit_price: amount,
    engineering_unit_price: amount,
    quantity_tiers: line.quantity_tiers?.map((tier) =>
      tier.unit_price == null
        ? { ...tier, unit_price: amount, engineering_unit_price: amount }
        : tier,
    ),
    historical_route_line_id: undefined,
    adopted_cnc_quote_id: undefined,
  };
}
export type CostRow = { material: string; form: Partial<ManualCost> };
export function fillRow(row: CostRow, common: CostRow, overwrite: boolean) {
  const name = common.material.trim();
  const changed =
    !!name && name.toLowerCase() !== row.material.trim().toLowerCase();
  const replace = changed && (overwrite || !row.material.trim());
  if (replace) {
    row.material = name;
    row.form.density = undefined;
    row.form.price_per_kg = undefined;
    delete row.form.cny_price_per_kg;
  }
  for (const key of [
    "density",
    "price_per_kg",
    "minutes",
    "hourly_rate",
  ] as const) {
    if (changed && !replace && (key === "density" || key === "price_per_kg"))
      continue;
    if (common.form[key] != null && (overwrite || row.form[key] == null)) {
      row.form[key] = common.form[key];
      if (key === "price_per_kg" && common.form.cny_price_per_kg)
        row.form.cny_price_per_kg = common.form.cny_price_per_kg;
    }
  }
  if (replace && common.form.cny_price_per_kg)
    row.form.cny_price_per_kg = common.form.cny_price_per_kg;
}
