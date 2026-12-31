import type { CostComponent, AdditionalMaterial, ManualField, ManualCost, ProcessCost, ProcessCostRow, QuoteLine } from "./api";

export type MaterialOption = {
  name: string;
  aliases: string[];
  density: number | null;
  price_per_kg: number | null;
  price_unit: "kg" | "mm";
  condition: string;
  stock_form_code?: "plate" | "round" | "profile" | "any";
  size_min?: number | null;
  size_max?: number | null;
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
export function editStock(form: Partial<ManualCost>, key: Exclude<keyof ManualCost, "shape">, value?: number) {
  form[key] = value;
  if (key === "price_per_kg") delete form.cny_price_per_kg;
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
  const saved = "mode" in line.manual_cost ? line.manual_cost.parameters : line.manual_cost;
  if (!saved) return { shape: "block" };
  const { shape = "block", ...values } = saved;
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
export function processRows(line: QuoteLine): ProcessCostRow[] {
  const saved = line.manual_cost && "mode" in line.manual_cost ? line.manual_cost.rows : [];
  return [line, ...(line.quantity_tiers || [])].map(({ quantity }) => {
    const row = saved.find(r => Number(r.quantity) === Number(quantity));
    return {
      quantity: Number(quantity),
      ...(row?.tooling_amount != null && { tooling_amount: Number(row.tooling_amount) }),
      costs: Object.fromEntries(Object.entries(row?.costs || {}).filter(([key]) => key !== "material").map(([k, v]) => [k, Number(v)])),
    };
  });
}

// 分子按分，数量按千分之一件，半分向上取整，避免浮点数使临界值少一分。
export function toolingShare(amount: number | undefined, quantity: number) {
  if (!amount || !(quantity > 0)) return 0;
  const cents = Math.round(amount * 100);
  const units = Math.round(quantity * 1000);
  return Math.floor((cents * 1000 + Math.floor(units / 2)) / units) / 100;
}

// 以整数进行十进制定点计算；毛坯重量只在展示时取六位，材料费按未舍入重量计算。
const scaled = (n: number, places: number) => BigInt(Number(n).toFixed(places).replace(".", ""));
// 单价按分、数量按千分之一件计算，避免浮点误差及大额溢出。
export function tierAmount(price: number | undefined | null, quantity: number) {
  if (price == null || !Number.isFinite(price)) return "—";
  const cents = (scaled(price, 2) * scaled(quantity, 3) + BigInt(500)) / BigInt(1000);
  const digits = cents.toString().padStart(3, "0");
  return digits.slice(0, -2) + "." + digits.slice(-2);
}
function rounded(n: bigint, d: bigint) {
  return Number((n + d / BigInt(2)) / d);
}
// 历史快照保留旧工时，工作台只编辑和传递毛坯参数。
export function stockForm(form: Partial<ManualCost>) {
  const stock = { ...form };
  delete stock.minutes;
  delete stock.hourly_rate;
  return stock;
}
export function hasTimedSnapshot(line: QuoteLine) {
  const cost = line.manual_cost;
  return !!cost && ("mode" in cost ? cost.parameters?.minutes : cost.minutes) != null;
}
export function hasLegacyPricing(line: QuoteLine) {
  const cost = line.manual_cost;
  return hasTimedSnapshot(line) || !!(cost && "mode" in cost && cost.rows.some(r => r.costs.material != null));
}

// 仅原样查看历史报价时展示当时的手填值，重新核价统一使用自动算料结果。
export function displayedMaterial(line: QuoteLine, quantity: number, common?: CommonCosts, stored = false) {
  const cost = line.manual_cost;
  const original = stored && cost && "mode" in cost
    ? cost.rows.find(r => Number(r.quantity) === quantity)?.costs.material : undefined;
  const amount = original ?? common?.material;
  return amount == null ? "—" : Number(amount).toFixed(2);
}
export function storedUnitPrice(line: QuoteLine, tierIndex: number) {
  const source = tierIndex === 0 ? line : line.quantity_tiers?.[tierIndex - 1];
  return source?.engineering_unit_price ?? source?.unit_price;
}
// 读取服务端十进制字符串，按数量匹配，不能依赖档位的排列顺序。
export function materialLines(cost: QuoteLine["manual_cost"], rows: ProcessCostRow[]): AdditionalMaterial[] {
  if (!cost || !("mode" in cost)) return [];
  return (cost.additional_materials ?? []).map(item => ({
    name: item.name, unit_name: item.unit_name, usage: Number(item.usage), unit_price: Number(item.unit_price),
    tier_prices: rows.slice(1).map(({ quantity }) => {
      const price = item.tier_prices?.find(p => Number(p.quantity) === quantity)?.unit_price;
      return { quantity, unit_price: price == null ? undefined : Number(price) };
    }),
  }));
}
export function purchasePrice(item: AdditionalMaterial, quantity: number) {
  return item.tier_prices.find(p => p.quantity === quantity)?.unit_price ?? item.unit_price;
}
export function purchaseCents(item: AdditionalMaterial, quantity: number) {
  const price = purchasePrice(item, quantity);
  if (!item.usage || price == null) return;
  return rounded(scaled(item.usage, 3) * scaled(price, 2), BigInt(1000));
}
export function purchaseTotalCents(items: AdditionalMaterial[], quantity: number) {
  let total = 0;
  for (const item of items) {
    const amount = purchaseCents(item, quantity);
    if (amount == null) return;
    total += amount;
  }
  return total;
}
// 组件数量档以成品数量为键，不能把用量乘进开模费或其他整批费用。
export function componentLines(cost: QuoteLine["manual_cost"], rows: ProcessCostRow[]): CostComponent[] {
  if (!cost || !("mode" in cost)) return [];
  return (cost.components ?? []).map(c => ({
    name: c.name, drawing_no: c.drawing_no || "", note: c.note || "", material: c.material || "",
    usage: Number(c.usage), weight_kg: c.weight_kg == null ? undefined : Number(c.weight_kg),
    parameters: Object.fromEntries(Object.entries(c.parameters || {}).filter(([,v]) => v != null)
      .map(([key, v]) => [key, key === "shape" ? v : Number(v)])),
    rows: (c.rows.length === 1 ? rows.slice(0, 1) : rows).map(({ quantity }, i) => {
      const saved = c.rows.find(r => Number(r.quantity) === quantity) ?? c.rows[0];
      const tooling = saved.tooling_amount ?? (!i ? c.rows[0].tooling_amount : undefined);
      return { quantity, tooling_amount: tooling == null ? undefined : Number(tooling),
        costs: Object.fromEntries(Object.entries(saved.costs).map(([key, v]) => [key, Number(v)])) };
    })
  }));
}

export function componentPrice(item: CostComponent, quantity: number, fields?: ManualField[]) {
  const row = item.rows.length === 1 ? item.rows[0] : item.rows.find(r => r.quantity === quantity);
  if (!row || !item.usage || item.usage < 0) return;
  const common = commonCosts(item.parameters);
  if (costIssue(item.parameters, common)) return;
  const tooling = row.tooling_amount ?? item.rows[0].tooling_amount;
  let spread = Math.round(toolingShare(tooling, quantity) * 100);
  let priced = tooling != null || common.material != null;
  let cents = Math.round((common.material ?? 0) * 100);
  if (common.surface != null && row.costs.surface == null) {
    cents += Math.round(common.surface * 100);
    priced = true;
  }
  for (const [key, amount] of Object.entries(row.costs)) {
    if (amount == null) continue;
    const field = fields?.find(f => f.id === key);
    if (field?.pricing === "reference") continue;
    if (fields && !field && !["finishing","other"].includes(key)) return;
    priced = true;
    if (field?.pricing === "spread") spread += Math.round(toolingShare(amount, quantity) * 100);
    else cents += Math.round(amount * 100);
  }
  if (!priced) return;
  const subtotal = rounded(BigInt(cents) * scaled(item.usage, 3), BigInt(1000)) + spread;
  return { unit: (cents + spread / item.usage) / 100, subtotal: subtotal / 100, spread: spread / 100 };
}

export type CommonCosts = { components?: CostComponent[]; materials?: AdditionalMaterial[]; weight?: number; material?: number; surface?: number };
export function commonCosts(form: Partial<ManualCost> = {}, materials?: AdditionalMaterial[], components?: CostComponent[]): CommonCosts {
  const { shape, length_mm, width_mm, height_mm, diameter_mm, density, price_per_kg } = form;
  const result: CommonCosts = materials?.length ? { materials } : {};
  if (components?.length) result.components = components;
  if (form.surface_area_mm2 && form.surface_rate_per_m2 != null) {
    // mm² 转 m²，面积及费率各六位小数，结果按分四舍五入。
    result.surface = rounded(scaled(form.surface_area_mm2, 6) * scaled(form.surface_rate_per_m2, 6),
      BigInt("10000000000000000")) / 100;
  }
  if (!length_mm || !density) return result;
  let numerator = scaled(length_mm, 3) * scaled(density, 6);
  let denominator = BigInt("1000000000000000000000"); // mm³ × g/cm³ ÷ 10⁶，含输入小数位
  if (shape === "round") {
    if (!diameter_mm) return result;
    numerator *= scaled(diameter_mm, 3) * scaled(diameter_mm, 3) * BigInt("3141592653589793238462643383");
    denominator *= BigInt("4000000000000000000000000000");
  } else {
    if (!width_mm || !height_mm) return result;
    numerator *= scaled(width_mm, 3) * scaled(height_mm, 3);
  }
  result.weight = rounded(numerator * BigInt(1000000), denominator) / 1000000;
  if (price_per_kg != null) result.material = rounded(numerator * scaled(price_per_kg, 2), denominator) / 100;
  return result;
}

export function costIssue(form: Partial<ManualCost>, common: CommonCosts): string {
  for (const [i, part] of (common.components ?? []).entries()) {
    const prefix = "组件 " + (i + 1) + " · ";
    if (!part.name.trim() || !part.usage || part.usage <= 0) return prefix + "请填写组件名称和正数用量";
    const stock = commonCosts(part.parameters);
    const issue = costIssue(part.parameters, stock);
    if (issue) return prefix + issue;
    if (stock.material != null && !part.material.trim()) return prefix + "请填写算料所用材料";
  }
  for (const [i, item] of (common.materials ?? []).entries()) {
    if (!item.name.trim() || !item.unit_name.trim() || !item.usage || item.unit_price == null)
      return "请补齐第 " + (i + 1) + " 行附加材料的名称、用量、单位和采购单价";
  }
  if (form.surface_rate_per_m2 != null && !form.surface_area_mm2) return "请填写单件计费面积";
  const sizes =
    form.shape === "round"
      ? [form.length_mm, form.diameter_mm]
      : [form.length_mm, form.width_mm, form.height_mm];
  if ([...sizes, form.density].some((n) => n != null && n <= 0)) return "尺寸和密度必须大于零，未使用请留空";
  if (sizes.some((n) => n != null) && common.material == null)
    return "请补齐毛坯尺寸、密度和材料价格，无需算料请清空毛坯尺寸";
  if ((common.weight ?? 0) > 1000000) return "毛坯重量超出范围，请核对尺寸和密度";
  return "";
}

// 按档总额独立分摊到分，参考项不参与计价。
export function chargeCents(row: ProcessCostRow, fields?: ManualField[], subtotal = false, surface?: number) {
  let cents: number | undefined;
  const field = fields?.find(f => f.id === "surface");
  if (row.costs.surface == null && surface != null && (!fields || field?.pricing === "unit") &&
      (!subtotal || field?.category !== "separate")) cents = Math.round(surface * 100);
  for (const [key, amount] of Object.entries(row.costs)) {
    if (key === "material" || amount == null) continue;
    const field = fields?.find(f => f.id === key);
    if (field?.pricing === "reference") continue;
    if (subtotal && (field ? field.category === "separate" : key === "casting")) continue;
    const value = field?.pricing === "spread" ? toolingShare(amount, row.quantity) : amount;
    cents = (cents ?? 0) + Math.round(value * 100);
  }
  return cents;
}

export function unitCost(row: ProcessCostRow, tooling?: number, common: CommonCosts = {}, fields?: ManualField[]) {
  let cents = chargeCents(row, fields, false, common.surface);
  if (common.material != null)
    cents = (cents ?? 0) + Math.round(common.material * 100);
  if (common.materials?.length) {
    const extra = purchaseTotalCents(common.materials, row.quantity);
    if (extra == null) return;
    cents = (cents ?? 0) + extra;
  }
  for (const component of common.components ?? []) {
    const part = componentPrice(component, row.quantity, fields);
    if (!part) return;
    cents = (cents ?? 0) + Math.round(part.subtotal * 100);
  }
  if (cents == null) return;
  return (cents + Math.round(toolingShare(row.tooling_amount ?? tooling, row.quantity) * 100)) / 100;
}

export function structuredCloneComponents(components: CostComponent[]): CostComponent[] {
  // 草稿为 Vue 代理，按接口 JSON 快照复制，避免保存后继续共享可编辑对象。
  return JSON.parse(JSON.stringify(components));
}

export function processInputs(
  rows: ProcessCostRow[],
  tooling?: number,
  form: Partial<ManualCost> = {},
  fields?: ManualField[],
  materials?: AdditionalMaterial[],
  components?: CostComponent[],
): ProcessCost | undefined {
  const common = commonCosts(form, materials, components);
  if (
    costIssue(form, common) ||
    !rows.length ||
    rows.some((r) => {
      const price = unitCost(r, tooling, common, fields);
      return price == null || price > 100000000;
    })
  )
    return;
  const { shape, diameter_mm, width_mm, height_mm, ...rest } = stockForm(form);
  const params = { ...rest, ...(shape === "round" ? { diameter_mm } : { width_mm, height_mm }) };
  const values = Object.fromEntries(Object.entries(params).filter(([, value]) => value != null));
  return {
    mode: "process",
    ...(fields && { fields_snapshot: fields }),
    ...(components?.length && { components: structuredCloneComponents(components) }),
    ...(materials?.length && { additional_materials: materials.map(m => ({
      ...m, name: m.name.trim(), unit_name: m.unit_name.trim(),
      tier_prices: m.tier_prices.filter(p => p.unit_price != null).map(p => ({ ...p })),
    })) }),
    ...(Object.keys(values).length && { parameters: { shape: shape ?? "block", ...values } }),
    ...(tooling != null && { tooling_amount: tooling }),
    rows: rows.map(({ quantity, costs, tooling_amount }) => ({
      quantity,
      ...(tooling_amount != null && { tooling_amount }),
      costs: Object.fromEntries(Object.entries(costs).filter(([key, v]) => key !== "material" && v != null)),
    })),
  };
}

export function manualChanges(
  line: QuoteLine,
  inputs: ManualCost | ProcessCost,
  material: string,
  amount: number,
): Partial<QuoteLine> {
  return {
    manual_cost: inputs,
    quoted_material: material.trim(),
    unit_price: amount,
    engineering_unit_price: amount,
    quantity_tiers: line.quantity_tiers?.map((tier) => {
      if ("mode" in inputs) {
        const price = unitCost(inputs.rows.find(r => r.quantity === tier.quantity)!, inputs.tooling_amount, commonCosts(inputs.parameters, inputs.additional_materials, inputs.components), inputs.fields_snapshot)!;
        return { ...tier, unit_price: price, engineering_unit_price: price };
      }
      return tier.unit_price == null
        ? { ...tier, unit_price: amount, engineering_unit_price: amount }
        : tier;
    }),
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
  if (changed && !replace) return;
  for (const key of ["density", "price_per_kg"] as const) {
    if (common.form[key] != null && (overwrite || row.form[key] == null)) {
      row.form[key] = common.form[key];
      if (key === "price_per_kg") {
        if (common.form.cny_price_per_kg) row.form.cny_price_per_kg = common.form.cny_price_per_kg;
        else delete row.form.cny_price_per_kg;
      }
    }
  }
  if (replace && common.form.cny_price_per_kg)
    row.form.cny_price_per_kg = common.form.cny_price_per_kg;
}

// 先校验整个 Excel 区域再写入，空单元格不覆盖已有报价。
export function pastedCosts(text: string, height: number, width: number) {
  const cells = text.replace(/\r\n?/g, "\n").replace(/\n+$/, "").split("\n").map(line => line.split("\t"));
  if (cells.length > height || cells.some(row => row.length > width))
    throw Error("粘贴范围超出当前费用表，请从对应档位开始，只复制金额。");
  return cells.map((row, i) => row.map((cell, j) => {
    const value = cell.trim();
    if (!value) return;
    const amount = Number(value.replace(/,/g, ""));
    if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$/.test(value) || amount > 100000000)
      throw Error('第 ' + (i + 1) + ' 行第 ' + (j + 1) + ' 列金额无效，请填写非负数，最多两位小数。');
    return amount;
  }));
}
