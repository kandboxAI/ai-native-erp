import type { CostComponent, AdditionalMaterial, ManualField, ProcessCostKey, ProcessCostRow, QuoteLine } from "./api";
import { editStock, componentLines, componentPrice, processRows, storedUnitPrice, materialLines, purchaseCents, purchasePrice, chargeCents, commonCosts, costForm, costIssue, stockForm, toolingShare, unitCost, type CostRow } from "./manualCost";

export type CostDraft = CostRow & {
  line: QuoteLine;
  materials?: AdditionalMaterial[];
  components?: CostComponent[];
  fields?: ManualField[];
  tooling?: number;
  breakdown: ProcessCostRow[];
  baseline: string;
  originalPricing?: string;
  repriceLegacy?: boolean;
};
// 只读工作台使用保存的核价参数和分档原价，不带入当前规则、草稿或 AI 建议。
export function savedCostRow(line: QuoteLine): CostDraft {
  const cost = line.manual_cost;
  const process = cost && "mode" in cost ? cost : undefined;
  const breakdown = processRows(line);
  return {
    line, material: line.quoted_material || "", baseline: "", breakdown,
    form: costForm(line), fields: process?.fields_snapshot,
    materials: materialLines(cost, breakdown),
    components: componentLines(cost, breakdown),
    tooling: process?.tooling_amount == null ? undefined : Number(process.tooling_amount)
  };
}

// 旧版仅记录主档工时，其他数量档只保存了工程单价。
export function savedLabor(draft: CostDraft, tier: number) {
  const { minutes, hourly_rate } = draft.form;
  if (tier || minutes == null || hourly_rate == null) return;
  const product = BigInt(Math.round(minutes * 1000)) * BigInt(Math.round(hourly_rate * 100));
  return Number((product + BigInt(30000)) / BigInt(60000)) / 100;
}

export function savedDetails(draft: CostDraft, tier: number) {
  const row = draft.breakdown[tier];
  const price = storedUnitPrice(draft.line, tier);
  const saved = draft.line.manual_cost;
  const process = saved && "mode" in saved ? saved : undefined;
  const common = commonCosts(draft.form, draft.materials, draft.components);
  const material = process?.rows.find(r => Number(r.quantity) === row.quantity)?.costs.material;
  const parts = !process && tier ? [] : costDetails(row, draft.tooling, common, draft.fields);
  if (material != null) {
    const i = parts.findIndex(p => p.name === "材料费（自动）");
    parts.splice(Math.max(0, i), i < 0 ? 0 : 1, { name: "历史材料费", amount: Number(material).toFixed(2), formula: "" });
  }
  const labor = savedLabor(draft, tier);
  if (labor != null) parts.push({ name: "历史加工费", amount: labor.toFixed(2),
    formula: draft.form.minutes + " 分钟 ÷ 60 × " + draft.form.hourly_rate });
  return {
    title: draft.line.drawing_no + " · " + row.quantity + draft.line.unit_name,
    material: "", parts, price,
    issue: parts.length ? "按保存时的工程原价展示" : "该档仅保存了工程原价，无分项明细"
  };
}

export function toolingAmount(row: CostDraft) {
  const fee = row.line.additional_items?.find(f => f.is_requested && f.item_code === "tooling");
  return fee ? fee.engineering_amount ?? undefined : row.tooling;
}
export function setTooling(row: CostDraft, value?: number) {
  const fee = row.line.additional_items?.find(f => f.is_requested && f.item_code === "tooling");
  if (fee) fee.engineering_amount = value ?? null;
  else row.tooling = value;
}
export function pricingKey(row: CostDraft) {
  return JSON.stringify([row.material, row.form, row.breakdown, toolingAmount(row), row.materials, row.components]);
}
export function hasDirectPrice(draft: CostDraft, material?: number) {
  return !draft.line.manual_cost && draft.line.unit_price != null &&
    draft.breakdown.every(row => Object.values(row.costs).every(n => n == null)) &&
    !draft.components?.length && !draft.materials?.length && material == null;
}
export function keepOriginal(row: CostDraft) {
  return row.originalPricing != null && !row.repriceLegacy && pricingKey(row) === row.originalPricing;
}
export function operationCost(row: ProcessCostRow, fields?: ManualField[], surface?: number) {
  return ((chargeCents(row, fields, true, surface) ?? 0) / 100).toFixed(2);
}
export type Column = ProcessCostKey | "tooling";
// 客户表 M–AL。保留旧费用标识，避免历史金额错位。
export const operations = [
  ["surface", "表面处理", "#ffc000"],
  ["heat", "热处理", "#fff2cc"],
  ["milling", "铣床", "#fff2cc"],
  ["cnc3", "CNC三轴", "#00b050"],
  ["cnc4", "CNC四轴", "#00b050"],
  ["cnc5", "CNC五轴", "#00b050"],
  ["horizontal", "卧加", "#00b050"],
  ["gantry", "龙门", "#00b050"],
  ["lathe", "普车", "#00b0f0"],
  ["turning", "数车", "#00b0f0"],
  ["mill_turn", "车铣复合", "#00b0f0"],
  ["flat_grind", "平磨", "#ffc000"],
  ["round_grind", "圆磨", "#ffc000"],
  ["water_grind", "大水磨", "#ffc000"],
  ["honing", "珩磨", "#ffc000"],
  ["jig_grind", "坐标磨", "#ffc000"],
  ["wire", "W/C", "#f4b6bc"],
  ["bench", "钳工", "#39b9af"],
  ["edm", "EDM", "#ef929d"],
  ["deep_drill", "深孔钻", "#00b050"],
  ["casting", "外发加工", "#00b050"],
  ["tooling", "开模费", "#00b050"],
  ["fixture", "工装", "#00b050"],
  ["engraving", "刻字", "#00b050"],
  ["third_inspection", "第三方检测", "#00b050"],
  ["inspection", "检测", "#00b050"],
] as const satisfies ReadonlyArray<readonly [Column, string, string]>;
export const extra = [
  ["finishing", "回厂精加工"],
  ["other", "其他费用"],
] as const;
export const parameters = [
  ["length_mm", "长", 3, 1000000],
  ["width_mm", "宽", 3, 1000000],
  ["height_mm", "高", 3, 1000000],
  ["density", "密度", 6, 100],
  ["price_per_kg", "材料价格", 2, 100000000],
] as const;
type FeeHeader = readonly [Column, string, string];
export function sheetHeaders(fees: readonly FeeHeader[]) {
  return [
    ["description", "名称", ""],
    ["drawing", "图号", ""],
    ["quantity", "数量", ""],
    ["name", "材料", ""],
    ...parameters.map(([key, label]) => [key, label, ""] as const),
    ["net", "零件净重", ""],
    ["weight", "原料重量", "gold"],
    ["material", "材料费用", "red"],
    ...fees,
    ["processing", "工序费用", "#ffc000"],
    ["price", "单件价格", "#ffc000"],
    ["amount", "总价", ""],
    ["engineering_note", "备注", ""],
  ] as const;
}
export const headers = sheetHeaders(operations);

export type Header = (typeof headers)[number];
export type SheetKey = Header[0];
export type SheetLine = { draft: CostDraft; tier: number };

export function pricingError(row: CostDraft, common = commonCosts(row.form, row.materials, row.components)) {
  if (keepOriginal(row)) return "";
  const issue = costIssue(row.form, common);
  if (issue) return issue;
  for (const part of common.components ?? []) {
    const missing = row.breakdown.find(r => !componentPrice(part, r.quantity, row.fields));
    if (missing) return "组件「" + part.name + "」" + (part.rows.length > 1 ? missing.quantity + " 档" : "") + "缺少有效计价费用，免费填 0";
  }
  if (row.fields && !common.components?.length && !common.materials?.length && common.material == null && row.breakdown.some(r =>
    Object.entries(r.costs).some(([, amount]) => amount != null) && chargeCents(r, row.fields, false, common.surface) == null))
    return "参考列不计价，请补充计价费用，免费填 0";
  if (row.breakdown.some(r => (unitCost(r, toolingAmount(row), common, row.fields) ?? 0) > 100000000))
    return "单件成本超出范围，请核对费用";
  return "";
}

type Field = (typeof parameters)[number][0] | "diameter_mm" | "net" | Column;
export function cellKey({ draft, tier }: SheetLine, key: SheetKey): { field: Field; digits: number; max: number } | undefined {
  if (key === "net" && !tier) return { field: "net", digits: 6, max: 1000000 };
  const param = parameters.find(([name]) => name === key);
  if (param) {
    if (tier || (draft.form.shape === "round" && key === "height_mm")) return;
    const field = key === "width_mm" && draft.form.shape === "round" ? "diameter_mm" : param[0];
    return { field, digits: param[2], max: param[3] };
  }
  if (key !== "material" && (draft.fields ? draft.fields.some(f => f.id === key) : operations.some(([name]) => key === name)))
    return { field: key as Column, digits: 2, max: 100000000 };
}
function isStock(field: Field): field is Exclude<Field, Column | "net"> {
  return field === "diameter_mm" || parameters.some(([key]) => field === key);
}
export function readCell({ draft, tier }: SheetLine, field: Field) {
  if (field === "net") return draft.line.weight_kg ?? undefined;
  if (isStock(field)) return draft.form[field];
  const row = draft.breakdown[tier];
  if (field === "tooling") return tier ? row.tooling_amount : toolingAmount(draft);
  return row.costs[field];
}
export function writeCell({ draft, tier }: SheetLine, field: Field, value?: number) {
  if (field === "net") draft.line.weight_kg = value ?? null;
  else if (isStock(field)) editStock(draft.form, field, value);
  else if (field !== "tooling") draft.breakdown[tier].costs[field] = value;
  else if (tier) draft.breakdown[tier].tooling_amount = value;
  else setTooling(draft, value);
}

export function parseNumber(text: string, spec: { digits: number; max: number }) {
  const normalized = text.replace(/,/g, "");
  if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d*)?$/.test(text) ||
      (normalized.split(".")[1]?.length ?? 0) > spec.digits || Number(normalized) > spec.max)
    throw Error("请填写 0 至 " + spec.max + " 的数值，最多 " + spec.digits + " 位小数");
  return Number(normalized);
}

// 以可见行列为准，先校验整块再落到草稿，禁止跨过只读列错填。
export function pasteSheet(text: string, lines: SheetLine[], columns: Header[]) {
  const matrix = text.replace(/\r\n?/g, "\n").replace(/\n+$/, "").split("\n").map(row => row.split("\t"));
  if (matrix.length > lines.length || matrix.some(row => row.length > columns.length))
    throw Error("粘贴范围超出当前表格，请检查可见行列");
  const writes: (() => void)[] = [];
  matrix.forEach((row, i) => row.forEach((cell, j) => {
    const raw = cell.trim();
    if (!raw) return;
    const line = lines[i];
    const [key, label] = columns[j];
    const prefix = line.draft.line.drawing_no + " · " + line.draft.breakdown[line.tier].quantity + " · " + label + "，";
    if (key === "engineering_note" && !line.tier) {
      if (raw.length > 1000) throw Error(prefix + "备注最多 1000 个字符");
      writes.push(() => { line.draft.line.engineering_note = raw; });
      return;
    }
    if (key === "name" && !line.tier) {
      if (raw.length > 128) throw Error(prefix + "材料名称最多 128 个字符");
      writes.push(() => {
        if (line.draft.material === raw) return;
        line.draft.material = raw;
        line.draft.form.density = undefined;
        line.draft.form.price_per_kg = undefined;
        line.draft.form.cny_price_per_kg = undefined;
      });
      return;
    }
    const spec = cellKey(line, key);
    if (!spec) throw Error(prefix + "此格只读，请调整粘贴区域");
    try {
      const value = parseNumber(raw, spec);
      if (isStock(spec.field) && spec.field !== "price_per_kg" && !value)
        throw Error("尺寸和密度必须大于零");
      writes.push(() => writeCell(line, spec.field, value));
    } catch (e) {
      throw Error(prefix + (e as Error).message);
    }
  }));
  writes.forEach(write => write());
  return writes.length;
}

export type CostHistory = Pick<QuoteLine, "manual_cost" | "quoted_material" | "drawing_revision" | "unit_name"> & {
  quote_no: string;
  revision: number;
  currency: string;
};

// 不复制已审批的价格、旧工时、重量、附件或当前询价的业务字段。
export function reuseCosts(target: CostDraft, source: CostHistory, currency: string) {
  const cost = source.manual_cost;
  if (!cost || source.currency !== currency || source.unit_name.trim().toLowerCase() !== target.line.unit_name.trim().toLowerCase() ||
      source.drawing_revision.trim() !== target.line.drawing_revision.trim())
    throw Error("图纸版本、币种或单位不一致，不能复用");
  const saved = "mode" in cost ? cost : undefined;
  const skipped = new Set<string>();
  let fallback = 0;
  const rows = target.breakdown.map(({ quantity }) => {
    const match = saved?.rows.find(r => Number(r.quantity) === quantity);
    if (saved && !match) fallback++;
    const row = match || saved?.rows[0];
    const amounts: ProcessCostRow["costs"] = {};
    for (const [key, value] of Object.entries(row?.costs || {})) {
      if (value == null) continue;
      const old = saved?.fields_snapshot?.find(f => f.id === key);
      const next = target.fields?.find(f => f.id === key);
      if (key === "material") {
        skipped.add("历史手填材料费");
        continue;
      }
      if (!["finishing", "other"].includes(key) &&
          (!(target.fields ? next : operations.some(([id]) => id === key)) ||
            (old?.pricing ?? "unit") !== (next?.pricing ?? "unit"))) {
        skipped.add(old?.name ?? key);
        continue;
      }
      amounts[key as ProcessCostKey] = Number(value);
    }
    const total = row?.tooling_amount ?? saved?.tooling_amount;
    return { quantity, costs: amounts, tooling_amount: total == null ? undefined : Number(total) };
  });
  const components = componentLines(cost, rows);
  for (const part of components) {
    for (const tier of part.rows) {
      for (const key of Object.keys(tier.costs) as ProcessCostKey[]) {
        const old = saved?.fields_snapshot?.find(f => f.id === key);
        const next = target.fields?.find(f => f.id === key);
        if ((target.fields && !next && !["finishing","other"].includes(key)) ||
            (old?.pricing ?? "unit") !== (next?.pricing ?? "unit")) {
          delete tier.costs[key];
          skipped.add(part.name + " · " + (old?.name ?? key));
        }
      }
    }
  }
  target.components = components;
  target.material = source.quoted_material;
  target.form = stockForm(costForm({ ...target.line, manual_cost: cost }));
  if (target.fields && !target.fields.some(f => f.id === "surface" && f.pricing === "unit")) {
    if (target.form.surface_rate_per_m2 != null) skipped.add("表面处理");
    delete target.form.surface_area_mm2;
    delete target.form.surface_rate_per_m2;
  }
  target.breakdown = rows;
  target.materials = materialLines(cost, rows);
  setTooling(target, rows[0].tooling_amount);
  rows[0].tooling_amount = undefined;
  // 同主档的开模费保持联动，历史单独覆盖的档位保留原值。
  for (const tier of rows.slice(1)) {
    const old = saved?.rows.find(r => Number(r.quantity) === tier.quantity) ?? saved?.rows[0];
    if (old?.tooling_amount == null && tier.tooling_amount === toolingAmount(target))
      tier.tooling_amount = undefined;
  }
  target.repriceLegacy = true;
  return [
    fallback && fallback + " 档沿用历史主档费用，请核对",
    skipped.size && "未复用已停用或计价方式不同的列：" + [...skipped].join("、"),
    (!saved || saved.parameters?.minutes != null) && "旧工时费用未带入，请补填工序费",
  ].filter(Boolean).join("。");
}

export function costDetails(row: ProcessCostRow, tooling?: number, common?: ReturnType<typeof commonCosts>, fields?: ManualField[]) {
  const parts: { name: string; formula: string; amount: string }[] = [];
  const add = (name: string, amount: number, spread = false) => {
    parts.push({ name, formula: spread ? amount.toFixed(2) + " ÷ " + row.quantity : "",
      amount: (spread ? toolingShare(amount, row.quantity) : amount).toFixed(2) });
  };
  const material = common?.material;
  if (material != null) add("材料费（自动）", material);
  for (const component of common?.components ?? []) {
    const price = componentPrice(component, row.quantity, fields);
    if (price) parts.push({ name: "组件 · " + component.name,
      formula: "用量 " + component.usage + (price.spread ? "，含分摊 " + price.spread.toFixed(2) : ""),
      amount: price.subtotal.toFixed(2) });
  }
  for (const item of common?.materials ?? []) {
    const cents = purchaseCents(item, row.quantity);
    if (cents != null) parts.push({ name: "附加材料 · " + item.name,
      formula: item.usage + item.unit_name + " × " + purchasePrice(item, row.quantity),
      amount: (cents / 100).toFixed(2) });
  }
  if (row.costs.surface == null && common?.surface != null) add("表面处理（按面积）", common.surface);
  for (const [key, amount] of Object.entries(row.costs)) {
    if (key === "material" || amount == null) continue;
    const field = fields?.find(f => f.id === key);
    if (field?.pricing === "reference") continue;
    const name = field?.name ?? [...operations, ...extra].find(([id]) => id === key)?.[1] ?? key;
    add(name, amount, field?.pricing === "spread");
  }
  const total = row.tooling_amount ?? tooling;
  if (total != null) add("开模费", total, true);
  return parts;
}
