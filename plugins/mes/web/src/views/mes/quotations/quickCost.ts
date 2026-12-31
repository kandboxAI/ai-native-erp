import { matchStock } from "./stockPrice";
import type { QuickData, QuoteLine } from "./api";
import type { CostDraft } from "./costSheet";
import { materialDefaults, type MaterialOption } from "./manualCost";

export function quickData(line: QuoteLine) {
  if (line.recognition)
    return (line.recognition.status_code === "completed" || line.recognition.has_retained_data)
      && line.recognition.quick_data && Object.keys(line.recognition.quick_data).length
      ? line.recognition.quick_data : undefined;
  const record = line.cnc_records?.[0];
  if (record?.is_quick && record.status_code === "completed" && !record.is_stale)
    return record.quick_data ?? undefined;
}
export function canPriceSurface(row: CostDraft) {
  return !row.fields || row.fields.some(f => f.id === "surface" && f.is_active && f.pricing === "unit");
}
export function inferredWeight(data: QuickData, density?: number) {
  if (data.weight_kg) return data.weight_kg;
  if (!data.volume_mm3 || !density) return;
  const kg = Math.round(data.volume_mm3 * density) / 1e6;
  if (kg > 0 && kg <= 1e6) return kg;
}
export function fillStock(row: CostDraft, sizes?: number[]) {
  if (row.form.shape === "round" || sizes?.length !== 3) return;
  row.form.length_mm ??= sizes[0];
  row.form.width_mm ??= sizes[1];
  row.form.height_mm ??= sizes[2];
}

// 自动识别只补未报价草稿。工程师主动采用时可补当前编辑行的空项。
export function suggestCost(row: CostDraft, data: QuickData, library: MaterialOption[],
  currency: string, rate?: number | null, mode: "auto" | "manual" = "auto") {
  const { line, form } = row;
  if (mode === "auto" && (line.manual_cost || line.unit_price != null || line.adopted_cnc_quote_id || line.historical_route_line_id)) return;
  const candidate = data.material || line.customer_material || "";
  if (!row.material.trim() && candidate.length <= 128) row.material = candidate;
  const stock = form.shape === "round" || form.height_mm || !data.stock_mm?.[2]
    ? form : { ...form, height_mm: data.stock_mm[2] };
  const { item } = matchStock({ material: row.material, form: stock }, library);
  if (item) {
    const defaults = materialDefaults(item, currency, rate);
    if (defaults.density && defaults.density <= 100) form.density ??= defaults.density;
    if (form.price_per_kg == null && defaults.price_per_kg) {
      if (item.size_min != null || item.size_max != null) row.material = item.name;
      form.price_per_kg = Number(defaults.price_per_kg.toFixed(2));
      form.cny_price_per_kg = defaults.cny_price_per_kg;
    }
  }
  if (data.density && (!data.material || data.material.trim().toLowerCase() === row.material.trim().toLowerCase())) form.density ??= data.density;
  const weight = inferredWeight(data, form.density);
  if (weight && line.weight_kg == null) line.weight_kg = weight;
  if (data.area_mm2 && canPriceSurface(row)) form.surface_area_mm2 ??= data.area_mm2;
  if (mode === "manual") fillStock(row, data.stock_mm);
  else suggestStock(row, data);
}

export function suggestStock(row: CostDraft, data: QuickData) {
  const { form, line } = row;
  if (line.manual_cost || line.unit_price != null || line.adopted_cnc_quote_id || line.historical_route_line_id) return;
  // 铸件及尚不能自动算料的货品只展示净尺寸，避免引入毛坯费用或阻止直接填价。
  const casting = row.breakdown.some(r => r.costs.casting != null) ||
    line.additional_items?.some(f => f.item_code === "tooling" && f.is_requested) ||
    /铸造|铸件|压铸|砂型|铸铝|铸铁|铸钢|casting/i.test(
      [line.description, line.note, line.customer_material, row.material, data.material].join(" "));
  if (!casting && form.density && form.price_per_kg && !form.length_mm && !form.width_mm && !form.height_mm)
    fillStock(row, data.stock_mm);
}
