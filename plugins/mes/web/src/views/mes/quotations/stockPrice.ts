import { materialDefaults, type CostRow, type MaterialOption } from "./manualCost";

const normalize = (s: string) => s.trim().toLowerCase();
type Match = { item?: MaterialOption; message: string; conflict?: boolean; choices?: MaterialOption[] };

export function selectedStock(option: MaterialOption, form: CostRow["form"], library: MaterialOption[]) {
  // 先填尺寸再选材料时也按实际规格取价。冲突时使用人工明确选中的候选。
  const size = form.shape === "round" ? form.diameter_mm : form.height_mm;
  if (!size || option.price_unit !== "kg" ||
      (option.size_min == null && option.size_max == null && option.condition?.trim())) return option;
  const match = matchStock({ material: option.name, form }, library);
  if (match.item) return match.item;
  if (match.choices?.some(item => item.name === option.name && item.condition === option.condition &&
      item.size_min === option.size_min && item.size_max === option.size_max &&
      item.stock_form_code === option.stock_form_code && item.price_per_kg === option.price_per_kg)) return option;
  return { ...option, price_per_kg: null, converted_price: undefined };
}

export function matchStock(row: CostRow, library: MaterialOption[]): Match {
  const { form } = row;
  const round = form.shape === "round";
  const shape = round ? "round" : "plate";
  const size = round ? form.diameter_mm : form.height_mm;
  const key = normalize(row.material);
  if (!key) return { message: "" };
  // 选择后表单保存的是规则名。将该名称对应的牌号别名用于寻找同牌号的其他规格。
  const names = new Set([key]);
  for (const m of library) {
    if (normalize(m.name) === key)
      for (const alias of m.aliases) if (alias.trim()) names.add(normalize(alias));
  }
  const named = library.filter(m => m.price_unit === "kg" &&
    [m.name, ...m.aliases].some(alias => names.has(normalize(alias))));
  const candidates = named.filter(m =>
    !m.stock_form_code || m.stock_form_code === "any" || m.stock_form_code === shape);
  const label = round ? "直径" : "厚度";
  const bounded = (m: MaterialOption) => m.size_min != null || m.size_max != null;
  if (!size && candidates.some(bounded)) return { message: "待填写" + label };
  let best = -1;
  const hits: MaterialOption[] = [];
  for (const m of candidates) {
    // 仅有采购条件文字（如整条、精开料）不能当作任意规格通用价格。
    if (!bounded(m) && m.condition?.trim()) continue;
    const min = Number(m.size_min ?? 0), max = Number(m.size_max ?? Infinity);
    if (bounded(m) && (!size || !(size >= min && size <= max))) continue;
    const rank = (bounded(m) ? (min === max ? 4 : 2) : 0) + Number(m.stock_form_code === shape);
    if (rank < best) continue;
    if (rank > best) hits.length = 0;
    best = rank;
    hits.push(m);
  }
  if (!hits.length) return { message: "无匹配公斤价，请选材或手填" };
  if (hits.length > 1) return { message: "规格冲突，请手选材料或填价", conflict: true, choices: hits };
  const item = hits[0];
  const spec = item.condition || (bounded(item)
    ? label + (item.size_min ?? 0) + "–" + (item.size_max ?? "∞") + " mm" : "通用");
  return { item, message: item.name + " · " + spec +
    (item.price_per_kg == null ? " · 缺少单价" : " · " + Number(item.price_per_kg) + " 元/kg") };
}

// 只跟踪本次编辑产生的报价，已保存、复用、恢复的表单默认保持原价。
export function stockPricing() {
  const automatic = new WeakSet<CostRow["form"]>();
  function update(row: CostRow, library: MaterialOption[], currency: string,
    rate: number | null, force = false) {
    const { form } = row;
    const match = matchStock(row, library);
    if (!force && form.price_per_kg != null &&
        (!automatic.has(form) || form.cny_price_per_kg == null)) {
      automatic.delete(form);
      return "保留原价 · " + match.message;
    }
    if (!match.item?.price_per_kg) {
      if (!force && automatic.has(form)) {
        form.price_per_kg = undefined;
        form.cny_price_per_kg = undefined;
      }
      return match.message;
    }
    const defaults = materialDefaults(match.item, currency, rate);
    if (defaults.price_per_kg == null && (force || !automatic.has(form))) return "待填写汇率";
    // 通用价格只提供参考价，保留原牌号。规格价随板厚、棒径同步更新材料名。
    if (match.item.size_min != null || match.item.size_max != null) row.material = match.item.name;
    form.density ??= defaults.density;
    form.price_per_kg = defaults.price_per_kg;
    form.cny_price_per_kg = defaults.cny_price_per_kg;
    automatic.add(form);
    return defaults.price_per_kg == null ? "待填写汇率" : "自动 · " + match.message;
  }
  return { update, automatic };
}
