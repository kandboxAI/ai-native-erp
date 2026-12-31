<script setup lang="ts">
import { computed, ref, watch, nextTick } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { editNumber, vSheetValue } from "./sheetValue";
import ProcessCostGrid from "./ProcessCostGrid.vue";
import CostDrawingWindow from "./CostDrawingWindow.vue";
import ManualMaterial from "./ManualMaterial.vue";
import EngineeringFees from "./EngineeringFees.vue";
import { canPreviewDrawing, request, type ManualField, type QuoteLine } from "./api";
import { lineReady, validWeight } from "./validation";
import {
  costForm,
  stockForm,
  storedUnitPrice,
  componentLines,
  materialLines,
  hasLegacyPricing,
  processRows,
  processInputs,
  unitCost,
  convertedPrice,
  materialSource,
  commonCosts,
  fillRow,
  manualChanges,
  type CostRow,
  type MaterialOption,
} from "./manualCost";

import { stockPricing } from "./stockPrice";
import { snapshot, useCostJournal } from "./useCostJournal";
import { canPriceSurface, fillStock, inferredWeight, quickData, suggestCost, suggestStock } from "./quickCost";
import { type CostHistory, reuseCosts, type CostDraft as Row, pricingKey, pricingError, keepOriginal, toolingAmount, setTooling } from "./costSheet";

const props = defineProps<{
  quoteId: string;
  orgId?: string;
  versionNo?: number;
  currency: string;
  lines: QuoteLine[];
  sourceLines?: QuoteLine[];
  canRetry?: boolean;
  recognizing?: boolean;
  recognitionMessage?: string;
  disabled: boolean;
  savedRate?: number | string | null;
  persist: (lines: QuoteLine[], rate?: number) => Promise<QuoteLine[]>;
}>();
const emit = defineEmits<{ retry: [lines: QuoteLine[]] }>();
function updateTooling(value?: number) {
  setTooling(current.value, value);
}
function quotedMaterial(row: Row) {
  const customer = row.line.customer_material?.trim();
  return row.material.trim() || (row.components?.length && customer && customer.length <= 128 ? customer : "");
}
function rowInputs(row: Row) {
  return processInputs(row.breakdown, toolingAmount(row), row.form, row.fields, row.materials, row.components);
}
const sheetFields = ref<ManualField[]>();
const frozen = ref(false);
const continuous = ref(false);
const sheet = ref<InstanceType<typeof ProcessCostGrid>>();
const visible = ref(false),
  saving = ref(false),
  batch = ref(false),
  overwrite = ref(false);
const rows = ref<Row[]>([]),
  index = ref(0),
  search = ref(""),
  pending = ref(false);
const current = computed(() => rows.value[index.value]);
const common = ref<CostRow>({ material: "", form: {} });
const library = ref<MaterialOption[]>([]),
  loadingLibrary = ref(false);
const foreign = computed(() => props.currency !== "CNY");
const rate = ref<number | null>(null),
  originalRate = ref<number | null>(null);
const fetchingRate = ref(false),
  rateStatus = ref("");
const rateChanged = computed(
  () => foreign.value && rate.value !== originalRate.value,
);
const pricedLibrary = computed(() =>
  library.value.map((item) => ({
    ...item,
    currency: props.currency,
    converted_price:
      foreign.value && item.price_unit === "kg"
        ? convertedPrice(Number(item.price_per_kg), rate.value)
        : undefined,
  })),
);
let rateRequest = 0;
function editRate(value?: number | null) {
  ++rateRequest;
  fetchingRate.value = false;
  rate.value = value ?? null;
  rateStatus.value = rate.value ? "手动汇率" : "请填写有效汇率";
}
async function fetchRate() {
  const token = ++rateRequest;
  fetchingRate.value = true;
  rateStatus.value = "获取中…";
  try {
    const ref = await request<{ rate: string; rate_date: string }>(
      "/" + props.quoteId + "/exchange-rate?quote_currency=CNY",
    );
    if (token !== rateRequest || !visible.value) return;
    const value = Number(ref.rate);
    if (!(value > 0 && value <= 1000000)) throw Error("汇率无效");
    rate.value = value;
    rateStatus.value = "参考日期 " + ref.rate_date;
  } catch {
    if (token === rateRequest)
      rateStatus.value = rate.value
        ? "获取失败，已保留原值"
        : "获取失败，请手填汇率";
  } finally {
    if (token === rateRequest) fetchingRate.value = false;
  }
}
async function reprice() {
  if (!rate.value || saving.value) return;
  const changes = [];
  let skipped = 0;
  const lines: CostRow[] = rows.value.flatMap(row => [
    row, ...(row.components ?? []).map(c => ({ material: c.material, form: c.parameters }))
  ]);
  for (const row of lines) {
    const source = materialSource(row, library.value);
    const price = convertedPrice(source || 0, rate.value);
    if (!source || price == null) {
      skipped++;
      continue;
    }
    if (price !== row.form.price_per_kg) changes.push({ row, price, source });
  }
  const skipText = skipped
    ? "跳过 " + skipped + " 项（缺少唯一有效的人民币公斤价）。"
    : "";
  if (!changes.length)
    return ElMessage.info("没有需要换算的材料单价。" + skipText);
  const existing = changes.filter(
    (c) => c.row.form.price_per_kg != null,
  ).length;
  try {
    await ElMessageBox.confirm(
      "按 1 " +
        props.currency +
        " = " +
        rate.value +
        " CNY 重算本工作台全部货品（含筛选隐藏项），将更新 " +
        changes.length +
        " 项，其中覆盖已有单价 " +
        existing +
        " 项，含手填价格。" +
        skipText +
        "已填工序费用和附加费用保持不变。",
      "批量换算材料单价",
      {
        confirmButtonText: "确认换算",
        cancelButtonText: "取消",
        type: "warning",
      },
    );
  } catch {
    return;
  }
  for (const { row, source, price } of changes) {
    row.form.cny_price_per_kg = source;
    row.form.price_per_kg = price;
  }
  ElMessage.success("已更新 " + changes.length + " 项材料单价，请保存进度");
}
const requirementKeys = ["description", "customer_material", "surface_treatment", "heat_treatment", "note"] as const;
const list = ref<HTMLElement>();
const requirements = computed(() => current.value && requirementKeys
  .map(key => current.value.line[key]).filter(Boolean).join(" · "));
const drawingWindow = ref<InstanceType<typeof CostDrawingWindow>>();
function preview(i: number) {
  jump(i);
  drawingWindow.value?.open(!continuous.value);
}

const fields = [
  { key: "density", label: "密度 (g/cm³)", precision: 6, max: 100 },
  { key: "price_per_kg", label: "材料单价 / kg", precision: 2, max: 100000000 },
] as const;
const showingOriginal = computed(() => current.value && keepOriginal(current.value));
function makeRow(line: QuoteLine): Row {
  const row: Row = {
    line: {
      ...line,
      quantity_tiers: line.quantity_tiers?.map((t) => ({ ...t })),
      additional_items: line.additional_items?.map((f) => ({ ...f })),
    },
    material: line.quoted_material || "",
    tooling: line.manual_cost && "mode" in line.manual_cost && line.manual_cost.tooling_amount != null
      ? Number(line.manual_cost.tooling_amount) : undefined,
    fields: sheetFields.value,
    breakdown: processRows(line),
    form: stockForm(costForm(line)),
    baseline: "",
  };
  row.components = componentLines(line.manual_cost, row.breakdown);
  row.materials = materialLines(line.manual_cost, row.breakdown);
  if (hasLegacyPricing(line)) row.originalPricing = pricingKey(row);
  row.baseline = snapshot(row);
  return row;
}
const hiddenColumns = ref<string[]>([]);
const widths = ref<Record<string, number>>({});
const pricing = stockPricing();
const priceHints = ref(new WeakMap<Row["form"], string>());
function matchPrice(row: CostRow, force = false) {
  const hint = pricing.update(row, library.value, props.currency, rate.value, force);
  priceHints.value.set(row.form, hint);
}
// 同一轮粘贴结束后再选价。打开、撤销和复用历史会替换整个表单，不能自动重定价。
watch(() => rows.value.flatMap(row => [row, ...(row.components ?? [])]).map(target => {
  const form = "parameters" in target ? target.parameters : target.form;
  return {
    target, form, material: target.material, shape: form.shape,
    size: form.shape === "round" ? form.diameter_mm : form.height_mm,
    price: form.price_per_kg, source: form.cny_price_per_kg
  };
}), (inputs, previous) => {
  if (!visible.value || saving.value || loadingLibrary.value || !library.value.length) return;
  const prior = new Map(previous.map(item => [item.form, item]));
  for (const input of inputs) {
    const old = prior.get(input.form);
    if (!old) continue;
    const dimensions = old.shape !== input.shape || old.size !== input.size;
    const material = old.material !== input.material;
    const edited = old.price !== input.price || old.source !== input.source;
    if (!dimensions && !material && !edited) continue;
    if (edited && input.source != null && !pricing.automatic.has(input.form)) {
      // 从下拉列表明确选中的价格允许后续按尺寸联动。
      pricing.automatic.add(input.form);
      priceHints.value.set(input.form, "材料库 · " + input.source + " 元/kg");
    }
    if (edited && input.source == null && input.price != null) {
      pricing.automatic.delete(input.form);
      priceHints.value.set(input.form, "手填价 · 不随尺寸变化");
      continue;
    }
    if (dimensions || (material && input.price == null && input.size)) {
      matchPrice(input);
      input.target.material = input.material;
    }
    else if (edited && input.price == null && !pricing.automatic.has(input.form))
      priceHints.value.delete(input.form);
  }
});
const journal = useCostJournal(props, rows, visible, rate, originalRate, () => {
  ++rateRequest;
  fetchingRate.value = false;
  rateStatus.value = "请核对汇率";
}, continuous, hiddenColumns, widths);
const { dirty, canUndo, canRedo, localStatus, pendingDraft } = journal;
const applied = new Set<string>();
const suggestionsOnly = ref(new Set<string>());
const recognitionSummary = computed(() => {
  const lines = rows.value.map(row => row.line).filter(line => line.recognition);
  const count = (status: string) => lines.filter(line => line.recognition?.status_code === status).length;
  return { total: lines.length, completed: count("completed"), running: count("running"),
    queued: count("queued"), cancelled: count("cancelled"),
    failed: lines.filter(line => line.recognition?.status_code === "failed") };
});
const autoWeights = new WeakMap<Row, number>();
const quick = computed(() => current.value && quickData(current.value.line));
const suggestedWeight = computed(() => quick.value && inferredWeight(quick.value, current.value.form.density));
const quickInfo = computed(() => {
  const data = quick.value;
  if (!data) return [];
  const facts: { label: string; value: string }[] = [];
  function add(label: string, value?: string) {
    if (value) facts.push({ label, value });
  }
  add("材料", data.material);
  if (data.bounds?.length)
    add("净尺寸", data.bounds.map(v => v == null ? "—" : Number(v).toFixed(1)).join(" × ") + " mm");
  if (data.diameter_mm) add("成品外径", "Ø" + Number(data.diameter_mm).toFixed(1) + " mm");
  add("表面处理", data.treatment);
  add("热处理", data.heat_treatment);
  add("硬度", data.hardness);
  if (data.area_mm2) add("表面积", Number(data.area_mm2).toFixed(0) + " mm²");
  if (suggestedWeight.value)
    add(data.weight_kg ? "图纸净重" : "体积估重", Number(suggestedWeight.value).toFixed(3) + " kg");
  if (data.stock_mm?.length === 3 && current.value.form.shape !== "round")
    add("推荐毛坯", data.stock_mm.map(n => Number(n).toFixed(0)).join(" × ") + " mm");
  for (const warning of data.warnings ?? []) add("提示", warning);
  return facts;
});
// 按主动采用规则试算，允许在已核价的编辑行补回清空的毛坯尺寸。
const canAdoptQuick = computed(() => {
  const row = current.value;
  const data = quick.value;
  if (!row || !data || saving.value || loadingLibrary.value || pendingDraft.value || fetchingRate.value) return false;
  const candidate = { ...row, form: { ...row.form }, line: { ...row.line } };
  suggestCost(candidate, data, library.value, props.currency, rate.value, "manual");
  return candidate.material !== row.material || candidate.line.weight_kg !== row.line.weight_kg ||
    Object.keys(candidate.form).some(key => {
      const field = key as keyof typeof row.form;
      return candidate.form[field] !== row.form[field];
    });
});
// 轮询只更新识别记录，不能用服务器上的整行替换编辑中的报价草稿。
watch([
  () => visible.value && (props.sourceLines ?? props.lines).map(line =>
    [line.id, { cnc_records: line.cnc_records, recognition: line.recognition }] as const),
  loadingLibrary, pendingDraft, fetchingRate, saving,
], ([sources]) => {
  if (!sources || loadingLibrary.value || fieldsFailed.value || pendingDraft.value || saving.value) return;
  const latest = new Map(sources);
  for (const row of rows.value) {
    const source = latest.get(row.line.id);
    if (source) Object.assign(row.line, source);
    const data = quickData(row.line);
    const id = row.line.recognition?.id ?? row.line.cnc_records?.[0]?.id;
    if (data && id && !applied.has(id) && !fetchingRate.value) {
      if (row.line.recognition && snapshot(row) !== row.baseline) {
        suggestionsOnly.value.add(id);
        applied.add(id);
        continue;
      }
      const emptyWeight = row.line.weight_kg == null;
      suggestCost(row, data, library.value, props.currency, rate.value);
      // 仅由后台建议补齐的行不纳入「保存进度」，避免只含材料费的半成品报价被批量提交。
      if (row.line.recognition) row.baseline = snapshot(row);
      if (emptyWeight && !data.weight_kg && row.line.weight_kg != null)
        autoWeights.set(row, row.line.weight_kg);
      applied.add(id);
    }
  }
}, { flush: "post" });
function acceptSuggestions(row: Row) {
  const data = quickData(row.line);
  if (!data || row !== current.value || !canAdoptQuick.value) return;
  if (row.line.recognition) suggestionsOnly.value.delete(row.line.recognition.id);
  const emptyWeight = row.line.weight_kg == null;
  suggestCost(row, data, library.value, props.currency, rate.value, "manual");
  if (emptyWeight && !data.weight_kg && row.line.weight_kg != null)
    autoWeights.set(row, row.line.weight_kg);
}
// 只跟随当前会话按体积算出的净重，图纸标注、历史值及手工修订均保留。
watch(() => rows.value.map(r => [r.form.density, r.form.price_per_kg] as const), (inputs, before) => {
  if (!visible.value || pendingDraft.value || saving.value || inputs.length !== before.length) return;
  rows.value.forEach((row, i) => {
    const [density, price] = inputs[i];
    if (row.line.recognition && suggestionsOnly.value.has(row.line.recognition.id)) return;
    if (row.line.manual_cost || row.line.unit_price != null ||
        (before[i][0] === density && before[i][1] === price)) return;
    const data = quickData(row.line);
    if (!data) return;
    suggestStock(row, data);
    if (!data.volume_mm3 || data.weight_kg || before[i][0] === density) return;
    const old = autoWeights.get(row);
    if (row.line.weight_kg != null && row.line.weight_kg !== old) return;
    const kg = inferredWeight(data, density);
    if (kg != null) {
      row.line.weight_kg = kg;
      autoWeights.set(row, kg);
    } else if (old != null && old === row.line.weight_kg) {
      row.line.weight_kg = null;
      autoWeights.delete(row);
    }
  });
});
function shortcuts(e: KeyboardEvent) {
  const input = e.target;
  if (e.key.startsWith("Arrow") && !e.isComposing && input instanceof HTMLInputElement &&
      input.closest(".el-input-number,.extra-fee") && !input.closest("tbody:not(.parts)")) {
    // 表格外的数值组件也要在 Element Plus 步进处理前拦截。
    e.preventDefault();
    e.stopPropagation();
    const group = input.closest(".part-panel,.supplement,.extras,.batch,.params,.rate-tools");
    if (!group) return;
    const fields = Array.from(group.querySelectorAll<HTMLInputElement>(".el-input-number input:enabled,.extra-fee:enabled"));
    const step = e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 1;
    const stride = e.key === "ArrowUp" || e.key === "ArrowDown"
      ? input.closest(".part,.tier")?.querySelectorAll(".el-input-number input:enabled,.extra-fee:enabled").length ?? 1 : 1;
    const next = fields[fields.indexOf(input) + step * stride];
    next?.focus();
    next?.select();
    return;
  }
  if (!(e.ctrlKey || e.metaKey) || e.altKey || e.isComposing || saving.value || pendingDraft.value) return;
  const key = e.key.toLowerCase();
  if (!["z","y"].includes(key) || (e.target as HTMLElement).closest(".filter,.batch")) return;
  e.preventDefault();
  journal.replay(key === "y" || e.shiftKey);
}
const historyBusy = ref(false);
async function reuseHistory() {
  const row = current.value;
  if (!row || !row.line.id || historyBusy.value || saving.value) return;
  historyBusy.value = true;
  const before = snapshot(row);
  try {
    const source = await request<CostHistory | null>("/" + props.quoteId + "/manual-history/" + row.line.id);
    if (!visible.value || current.value !== row || saving.value || before !== snapshot(row))
      return ElMessage.warning("当前货品或输入已变化，未覆盖，请重新复用");
    if (!source?.manual_cost) return ElMessage.warning("未找到该客户图纸版本、材料、处理要求、单位和币种均匹配的已通过人工核价");
    if (row.line.manual_cost || row.line.unit_price != null || dirty.value[index.value] ||
        (row.material && row.material !== source.quoted_material)) {
      await ElMessageBox.confirm("将使用 " + source.quote_no + " R" + source.revision + " 的 " + source.quoted_material +
        " 和核价参数替换当前材料、附加材料及各档费用。数量不匹配时沿用历史主档费用，按当前数量分摊。", "复用历史核价",
        { confirmButtonText: "复用参数", cancelButtonText: "取消" });
    }
    if (current.value !== row || before !== snapshot(row) || saving.value) return;
    const notice = reuseCosts(row, source, props.currency);
    const message = "已复用 " + source.quote_no + " R" + source.revision + "，按当前数量重新计价。";
    if (notice) ElMessage.warning(message + notice);
    else ElMessage.success(message + "请核对后保存");
  } catch (e) {
    if (e instanceof Error) ElMessage.warning(e.message);
  } finally { historyBusy.value = false; }
}
const done = computed(() =>
  rows.value.map((r, i) => !dirty.value[i] && lineReady(r.line)),
);
const completed = computed(() => done.value.filter(Boolean).length);
const progress = computed(() => new Map(rows.value.map((row, i) =>
  [row.line.id, dirty.value[i] ? "未保存" : done.value[i] ? "已完成" : "待报价"])));
const filtered = computed(() =>
  rows.value
    .map((r, i) => i)
    .filter(
      (i) =>
        (!pending.value || !done.value[i]) &&
        rows.value[i].line.drawing_no
          .toLowerCase()
          .includes(search.value.trim().toLowerCase()),
    ),
);
const targets = computed(() => filtered.value.map((i) => rows.value[i]));
const targetLines = computed(() => targets.value.map((r) => r.line));
const fees = computed(() => current.value?.line.additional_items?.filter(i => i.is_requested) || []);
const extraFees = computed(() => fees.value.filter(f => f.item_code !== "tooling"));
function activate(row: Row) {
  const i = rows.value.indexOf(row);
  if (i >= 0 && i !== index.value) index.value = i;
}
function jump(i: number) {
  if (i < 0 || !rows.value[i]) return;
  index.value = i;
  nextTick(() => {
    if (continuous.value) sheet.value?.revealCurrent();
    else list.value?.querySelector(".active")?.scrollIntoView({ block: "nearest" });
  });
}
watch(continuous, () => jump(index.value));
let libraryRequest = 0;
const fieldsFailed = ref(false);
let pendingSettings: Promise<void> | undefined;
function open(lines: QuoteLine[], id?: string) {
  if (!lines.length || props.disabled) return;
  if (lines.length > 500) return ElMessage.warning("一次最多核价 500 项");
  journal.reset();
  applied.clear();
  suggestionsOnly.value.clear();
  hiddenColumns.value = [];
  const cached = lines.find(l => l.manual_cost && "mode" in l.manual_cost)?.manual_cost;
  sheetFields.value = cached && "mode" in cached ? cached.fields_snapshot : undefined;
  frozen.value = !!cached;
  rows.value = lines.map(makeRow);
  const initial = rows.value.find((row) => row.line.id === id);
  if (
    initial &&
    !initial.line.recognition &&
    !initial.line.cnc_records?.[0]?.is_quick &&
    !initial.material &&
    initial.line.customer_material?.length <= 128
  ) {
    initial.material = initial.line.customer_material;
    initial.baseline = snapshot(initial);
  }
  search.value = "";
  pending.value = false;
  batch.value = false;
  overwrite.value = false;
  common.value = { material: "", form: {} };
  visible.value = true;
  ++rateRequest;
  fetchingRate.value = false;
  originalRate.value = rate.value =
    foreign.value && props.savedRate ? Number(props.savedRate) : null;
  rateStatus.value = rate.value ? "已保存汇率" : "";
  if (foreign.value && !rate.value) void fetchRate();
  jump(
    Math.max(
      0,
      lines.findIndex((l) => l.id === id),
    ),
  );
  library.value = [];
  loadSettings();
}
function loadSettings() {
  fieldsFailed.value = false;
  const token = ++libraryRequest;
  loadingLibrary.value = true;
  pendingSettings = request<MaterialOption[] | { materials: MaterialOption[]; fields_snapshot: ManualField[] | null; is_frozen: boolean }>(
    "/" + props.quoteId + "/manual-materials?convert=false&include_fields=true",
  )
    .then(data => {
      if (token !== libraryRequest || !visible.value) return;
      if (Array.isArray(data)) {
        library.value = data;
        journal.start();
        return;
      }
      library.value = data.materials;
      frozen.value = data.is_frozen;
      sheetFields.value = data.fields_snapshot ?? undefined;
      for (const row of rows.value) row.fields = sheetFields.value;
      hiddenColumns.value = (sheetFields.value ?? [])
        .filter(f => !f.default_visible && !rows.value.some(r => f.id === "tooling"
          ? toolingAmount(r) != null || r.breakdown.some(t => t.tooling_amount != null) ||
            r.line.additional_items?.some(item => item.item_code === "tooling" && item.is_requested)
          : r.breakdown.some(t => t.costs[f.id as keyof typeof t.costs] != null)))
        .map(f => f.id);
      journal.start();
    })
    .catch((e) => {
      if (token === libraryRequest) {
        fieldsFailed.value = true;
        ElMessage.warning(e.message);
      }
    })
    .finally(() => {
      if (token === libraryRequest) loadingLibrary.value = false;
    });
}
defineExpose({ open });
watch([search, pending], () => {
  if (filtered.value.length)
    jump(filtered.value.includes(index.value) ? index.value : filtered.value[0]);
});
const inputs = computed(() => current.value && rowInputs(current.value));
const commonAmount = computed(() => commonCosts(current.value?.form, current.value?.materials, current.value?.components));
const error = computed(() => current.value ? pricingError(current.value, commonAmount.value) : "");
const result = computed(() => {
  const row = current.value;
  if (!row || error.value) return;
  const amount = showingOriginal.value ? storedUnitPrice(row.line, 0) : unitCost(row.breakdown[0], toolingAmount(row), commonAmount.value, row.fields);
  if (amount != null) return { unit_price: amount.toFixed(2) };
});
function fill() {
  for (const row of targets.value) {
    const replacePrice = overwrite.value || row.form.price_per_kg == null;
    fillRow(row, common.value, overwrite.value);
    if (replacePrice && common.value.form.cny_price_per_kg && row.material === common.value.material &&
        (row.form.shape === "round" ? row.form.diameter_mm : row.form.height_mm)) {
      pricing.automatic.add(row.form);
      matchPrice(row);
    }
  }
  ElMessage.success(
    "已在工作台填充 " + targets.value.length + " 项，请核对后保存",
  );
}
function copyLast() {
  const previous = rows.value[index.value - 1];
  if (!previous) return;
  current.value.material = previous.material;
  const copied = stockForm(previous.form);
  copied.surface_area_mm2 = current.value.form.surface_area_mm2;
  copied.surface_rate_per_m2 = current.value.form.surface_rate_per_m2;
  current.value.form = copied;
}
function close() {
  if (saving.value) return;
  if (pendingDraft.value || (!dirty.value.some(Boolean) && !rateChanged.value)) {
    journal.flush();
    journal.reset();
    visible.value = false;
    return;
  }
  ElMessageBox.confirm(
    (rateChanged.value ? "汇率尚未保存。" : "") +
      (dirty.value.some(Boolean)
        ? "还有 " + dirty.value.filter(Boolean).length + " 项未保存。"
        : "") +
      "关闭后将丢失这些修改。",
    "关闭人工核价",
    {
      type: "warning",
      confirmButtonText: "放弃修改",
      cancelButtonText: "继续核价",
    },
  )
    .then(() => { journal.flush(true); journal.reset(); visible.value = false; })
    .catch(() => {});
}
const previousIndex = computed(() =>
  filtered.value.filter((i) => i < index.value).at(-1),
);
const nextIndex = computed(() => filtered.value.find((i) => i > index.value));
async function quickSave() {
  if (saving.value || !filtered.value.length) return;
  const active = document.activeElement;
  const column = continuous.value && active?.matches("input.cell")
    ? active.closest("td")?.cellIndex : undefined;
  const before = index.value;
  if (active instanceof HTMLInputElement) active.blur();
  await nextTick();
  if (error.value) return ElMessage.warning(error.value);
  await save("next");
  if (column != null && index.value !== before) {
    await nextTick();
    sheet.value?.focusColumn(column);
  }
}
async function save(mode: "next" | "all" | "direct") {
  if (loadingLibrary.value) await pendingSettings;
  if (pendingDraft.value || fieldsFailed.value || saving.value || props.disabled) return;
  const r = current.value;
  const direct = mode === "direct";
  const wanted =
    mode === "all" ? rows.value.filter((_, i) => dirty.value[i]) : [r];
  const candidates = wanted.filter(
    (row) => direct || (quotedMaterial(row) && (keepOriginal(row) || rowInputs(row))),
  );
  if (rateChanged.value && !rate.value)
    return ElMessage.warning("请填写大于零的汇率");
  if (wanted.some(row => row.components?.length && !candidates.includes(row))) {
    const invalid = wanted.find(row => row.components?.length && !candidates.includes(row))!;
    return ElMessage.warning(invalid.line.drawing_no + " · " + (pricingError(invalid) || "请核对组件、采用材料和各档费用"));
  }
  if (!candidates.length && !(mode === "all" && rateChanged.value))
    return ElMessage.warning(error.value || "请填写采用材料，并补齐各数量档的单件费用");
  const following = nextIndex.value;
  saving.value = true;
  try {
    const changingHistory = candidates.some(row => row.originalPricing != null && !keepOriginal(row));
    if (
      !direct &&
      (changingHistory || candidates.some(
        (row) =>
          row.line.adopted_cnc_quote_id ||
          row.line.historical_route_line_id ||
          (!row.line.manual_cost && row.line.unit_price != null),
      ))
    ) {
      await ElMessageBox.confirm(
        (changingHistory ? "重新核价将取消旧工时费和手填材料费，请核对算料参数及各档费用。" : "") +
          "保存将根据当前费用重新计算各档工程原价，覆盖已有档位单价并解除已选工艺路线。",
        "确认更新报价",
        {
          type: "warning",
          confirmButtonText: "确认更新",
          cancelButtonText: "取消",
        },
      );
    }
    const updates = candidates.map((row) => {
      if (direct) return { ...row.line, manual_cost: null };
      if (keepOriginal(row)) return { ...row.line, quoted_material: row.material };
      const cost = rowInputs(row)!;
      const price = unitCost(cost.rows[0], cost.tooling_amount, commonCosts(cost.parameters, cost.additional_materials, cost.components), row.fields)!;
      return { ...row.line, ...manualChanges(row.line, cost, quotedMaterial(row), price) };
    });
    if (mode === "next") {
      const missing = updates[0].additional_items?.find(
        (f) => f.is_requested && f.item_code !== "tooling" && f.engineering_amount == null,
      );
      if (!validWeight(updates[0]) || missing) {
        ElMessage.warning(
          !validWeight(updates[0])
            ? "请填写大于 0 的成品净重，或先保存进度"
            : "请填写" +
                (missing?.item_name_snapshot || missing?.item_code) +
                "金额，不收费请填 0",
        );
        return;
      }
    }
    const savingRate = foreign.value ? (rate.value ?? undefined) : undefined;
    const saved = await props.persist(updates, savingRate);
    await nextTick();
    frozen.value = saved.some(l => l.manual_cost && "mode" in l.manual_cost);
    originalRate.value = savingRate ?? null;
    const ids = new Set(updates.map((l) => l.id));
    const byId = new Map(saved.map((l) => [l.id, l]));
    rows.value = rows.value.map((row) =>
      ids.has(row.line.id) ? makeRow(byId.get(row.line.id)!) : row,
    );
    journal.saved();
    const skipped = wanted.length - updates.length;
    if (skipped)
      ElMessage.warning(
        "已保存 " +
          updates.length +
          " 项，另有 " +
          skipped +
          " 项参数未填全，仍保留在工作台",
      );
    else
      ElMessage.success(
        direct
          ? "已保留原价并切换为直接填价"
          : updates.length
            ? "已保存 " + updates.length + " 项核价进度"
            : "已保存询价汇率",
      );
    if (mode === "next" && following != null) jump(following);
    else if (
      pending.value &&
      !filtered.value.includes(index.value) &&
      filtered.value.length
    )
      jump(filtered.value[0]);
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(e instanceof Error ? e.message : "保存失败，输入已保留");
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-button
    type="primary"
    plain
    :disabled="disabled || !lines.length"
    @click="open(lines)"
    >人工核价（{{ lines.length }}）</el-button
  >
  <el-dialog
    v-model="visible"
    fullscreen
    append-to-body
    destroy-on-close
    class="manual-desk"
    :before-close="close"
    :close-on-click-modal="false"
    :show-close="!saving"
    @opened="jump(index)"
    @closed="rows = []"
    aria-label="人工核价工作台"
  >
    <template #header>
      <div class="bar">
        <strong>人工核价工作台</strong>
        <el-radio-group v-model="continuous" :disabled="saving" size="small" aria-label="报价模式">
          <el-radio-button :value="false">单项报价</el-radio-button>
          <el-radio-button :value="true">Excel 连续报价</el-radio-button>
        </el-radio-group>
        <span>已完成 {{ completed }} / {{ rows.length }}</span>
        <el-progress
          :percentage="Math.round((100 * completed) / (rows.length || 1))"
          :show-text="false"
          style="width: 120px"
        />
        <span>未保存 {{ dirty.filter(Boolean).length }} 项</span>
        <div v-if="recognitionSummary.total" class="recognition-progress">
          <strong>AI 识别 {{ recognitionSummary.completed }}/{{ recognitionSummary.total }}</strong>
          <span v-if="recognitionSummary.queued">排队 {{ recognitionSummary.queued }}</span>
          <span v-if="recognitionSummary.running">识别中 {{ recognitionSummary.running }}</span>
          <span v-if="recognitionSummary.cancelled">已停止 {{ recognitionSummary.cancelled }}</span>
          <span v-if="recognitionSummary.failed.length">失败 {{ recognitionSummary.failed.length }}</span>
          <el-button v-if="canRetry && recognitionSummary.failed.length" link type="primary"
            :loading="recognizing" :disabled="saving" @click="emit('retry', recognitionSummary.failed)">重试失败项</el-button>
          <span v-if="recognitionMessage">{{ recognitionMessage }}</span>
        </div>
        <el-button-group size="small">
          <el-button :disabled="saving || !canUndo" title="Ctrl + Z" @click="journal.replay()">撤销</el-button>
          <el-button :disabled="saving || !canRedo" title="Ctrl + Y" @click="journal.replay(true)">重做</el-button>
        </el-button-group>
        <span v-if="localStatus" class="draft-status">{{ localStatus }}</span>
        <div v-if="foreign && !pendingDraft" class="rate-tools" @keydown.capture="shortcuts">
          <span>1 {{ currency }} =</span>
          <el-input-number
            aria-label="人工核价汇率"
            :model-value="rate"
            @update:model-value="editRate"
            :controls="false"
            :precision="8"
            :min="0"
            :max="1000000"
            :disabled="saving"
            placeholder="手填汇率"
          />
          <span>CNY</span>
          <el-button
            link
            type="primary"
            :loading="fetchingRate"
            :disabled="saving"
            @click="fetchRate"
            >获取参考汇率</el-button
          >
          <el-button
            plain
            type="primary"
            size="small"
            :disabled="!rate || saving || loadingLibrary || fetchingRate"
            @click="reprice"
            >批量换算材料单价</el-button
          >
          <span>{{ rateStatus }}{{ rateChanged ? " · 未保存" : "" }}</span>
        </div>
        <el-button :disabled="saving || pendingDraft" @click="batch = !batch">{{
          batch ? "收起批量设置" : "批量设置"
        }}</el-button>
      </div>
    </template>
    <el-result v-if="fieldsFailed" icon="warning" title="核价字段加载失败">
      <template #extra><el-button type="primary" @click="loadSettings">重新加载</el-button></template>
    </el-result>
    <div v-else-if="pendingDraft" class="bar recovery">
      <strong>发现本机未保存的核价草稿</strong>
      <span>{{ localStatus || "恢复后可继续编辑，保存进度后才会更新询价单。" }}</span>
      <el-button @click="journal.recover(false)">放弃草稿</el-button>
      <el-button type="primary" @click="journal.recover(true)">恢复草稿</el-button>
    </div>
    <div v-else-if="current" v-loading="saving || loadingLibrary" class="desk-body"
      @keydown.capture="shortcuts" @focusin="journal.boundary" @input.capture="journal.input" @keydown.ctrl.enter.prevent="quickSave">
      <el-form
        v-if="batch"
        class="batch"
        label-position="top"
        :disabled="saving"
        size="small"
      >
        <el-form-item label="统一材料"
          ><ManualMaterial
            v-model="common.material"
            :form="common.form"
            :quote-id="quoteId"
            :currency="currency"
            :loading="loadingLibrary"
            :library="pricedLibrary"
            :exchange-rate="rate"
        /></el-form-item>
        <el-form-item v-for="f in fields" :key="f.key" :label="f.label"
          ><el-input-number
            v-model="common.form[f.key]"
            @change="f.key === 'price_per_kg' && (common.form.cny_price_per_kg = undefined)"
            :precision="f.precision"
            :min="0"
            :max="f.max"
            :controls="false"
        /></el-form-item>
        <el-checkbox v-model="overwrite">覆盖已填参数</el-checkbox>
        <el-button type="primary" :disabled="!targets.length" @click="fill"
          >填充列表（{{ targets.length }}）</el-button
        >
        <EngineeringFees
          :lines="targetLines"
          :currency="currency"
          :busy="saving"
        />
      </el-form>
      <div class="filter">
        <el-input v-model="search" placeholder="搜索图号" clearable style="width: 220px" />
        <el-checkbox v-model="pending">只看待报价</el-checkbox>
        <span>共 {{ filtered.length }} 项</span>
        <span v-if="frozen" title="本询价沿用首次保存人工核价时的字段及计价方式">沿用本单核价配置</span>
        <span v-if="continuous" class="tip">点击图号预览图纸 · ↑ ↓ 或回车换行 · 拖选或 Shift 点击后可复制区域</span>
        <span v-else class="tip">点击行切换货品，独立图纸窗口同步切换</span>
      </div>
      <div v-if="!continuous || !filtered.length" ref="list" class="goods">
        <table v-if="filtered.length" aria-label="核价货品">
          <thead>
            <tr>
              <th style="width: 52px">序号</th>
              <th style="width: 17%">图号 / 版本</th>
              <th style="width: 96px">图纸</th>
              <th>名称</th>
              <th style="width: 16%">客户材料</th>
              <th>表面处理</th>
              <th style="width: 8%">热处理</th>
              <th>客户备注</th>
              <th style="width: 14%">数量档</th>
              <th style="width: 84px">进度</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="i in filtered"
              :key="rows[i].line.id"
              v-memo="[rows[i], i, i === index, done[i], dirty[i]]"
              :class="{ active: i === index }"
              :aria-current="i === index"
              @click="jump(i)"
            >
              <td>{{ i + 1 }}</td>
              <td>
                <button type="button" class="link">
                  {{ rows[i].line.drawing_no }} · {{ rows[i].line.drawing_revision }}
                </button>
              </td>
              <td>
                <button
                  v-if="rows[i].line.files?.some(canPreviewDrawing)"
                  type="button"
                  class="link"
                  title="在独立窗口打开图纸"
                  @click.stop="preview(i)"
                >
                  预览图纸 ↗
                </button>
                <span v-else>—</span>
              </td>
              <td v-for="key in requirementKeys" :key="key" :title="rows[i].line[key]">
                <span>{{ rows[i].line[key] || "—" }}</span>
              </td>
              <td>
                {{
                  [rows[i].line.quantity, ...(rows[i].line.quantity_tiers || []).map((t) => t.quantity)].join(
                    " / ",
                  )
                }}
                {{ rows[i].line.unit_name }}
              </td>
              <td :class="{ complete: done[i], changed: dirty[i] }">
                {{ dirty[i] ? "未保存" : done[i] ? "已完成" : "待报价" }}
              </td>
            </tr>
          </tbody>
        </table>
        <el-empty v-else description="没有匹配的货品" :image-size="60" />
      </div>
      <el-form
        v-if="filtered.length"
        :key="continuous ? 'sheet' : current.line.id"
        :class="{ continuous }"
        label-position="top"
        :disabled="saving"
        class="editor"
      >
        <div class="bar">
          <button v-if="continuous" type="button" class="link" @click="preview(index)">{{ current.line.drawing_no }} ↗</button>
          <strong v-else>{{ current.line.drawing_no }}</strong>
          <span v-if="continuous" class="requirements" :title="requirements">{{ requirements }}</span>
          <span v-if="continuous" :class="{ changed: dirty[index], complete: done[index] }">
            {{ progress.get(current.line.id) }}
          </span>
          <span>{{ currency }} · 未税</span>
          <el-button
            v-if="hiddenColumns.includes('name') && !current.material.trim()"
            link
            type="warning"
            @click="hiddenColumns = hiddenColumns.filter((k) => k !== 'name')"
            >显示材料列并填写</el-button
          >
          <el-button link type="primary" :loading="historyBusy" :disabled="!current.line.id || loadingLibrary"
            title="按客户、图号、版本、材料、处理要求、币种和单位匹配最近已通过的人工核价" @click="reuseHistory">复用历史核价</el-button>
          <el-button link type="primary" :disabled="!index" @click="copyLast">复制上一项参数</el-button>
          <el-button
            v-if="
              current.line.customer_material?.trim() &&
              current.line.customer_material.length <= 128 &&
              current.material !== current.line.customer_material
            "
            link
            type="primary"
            @click="current.material = current.line.customer_material"
            >采用客户材料</el-button
          >
        </div>
        <div v-if="quick" class="quick-facts">
          <strong>快速识别 · 待复核</strong>
          <span :title="canAdoptQuick ? '只补空项，含推荐毛坯尺寸。补齐后会重新计算材料费和单价' : '当前没有可补齐的空项或正在加载数据'">
            <el-button size="small" type="primary" :disabled="!canAdoptQuick"
              @click="acceptSuggestions(current)">快捷采用</el-button>
          </span>
          <span v-for="(fact, i) in quickInfo" :key="i" class="fact">
            <span class="fact-label">{{ fact.label }}</span>
            <span class="fact-value">{{ fact.value }}</span>
          </span>
          <el-button v-if="quick.area_mm2 && canPriceSurface(current) && current.form.surface_area_mm2 == null"
            link type="primary" @click="current.form.surface_area_mm2 = quick.area_mm2">带入表面积</el-button>
          <el-button v-if="quick.stock_mm?.length === 3 && current.form.shape !== 'round' &&
            (!current.form.length_mm || !current.form.width_mm || !current.form.height_mm)"
            link type="primary" @click="fillStock(current, quick.stock_mm)">补齐毛坯</el-button>
          <el-button v-if="suggestedWeight && current.line.weight_kg == null" link type="primary"
            @click="current.line.weight_kg = suggestedWeight">带入净重</el-button>
        </div>
        <div v-else-if="current.line.recognition" class="quick-facts">
          {{ current.line.recognition.stage }} · 可直接人工报价
        </div>
        <div v-else-if="current.line.cnc_records?.[0]?.is_quick" class="quick-facts">
          {{ current.line.cnc_records[0].is_stale ? "原件或要求已变更，请重新识别" : current.line.cnc_records[0].stage }}
        </div>
        <div class="params">
          <el-radio-group v-model="current.form.shape" size="small" aria-label="毛坯类型">
            <el-radio-button value="block">方料</el-radio-button>
            <el-radio-button value="round">圆棒</el-radio-button>
          </el-radio-group>
          <span v-if="current.form.shape === 'round'">圆棒直径填在“宽”列</span>
          <span v-if="priceHints.get(current.form)" role="status">{{ priceHints.get(current.form) }}</span>
          <el-button v-if="current.material && !loadingLibrary" link type="primary"
            :disabled="saving" title="按当前规格重新匹配，匹配成功会替换当前材料单价"
            @click="matchPrice(current, true)">重新匹配材料价</el-button>
          <template v-if="canPriceSurface(current)">
            <label>计费面积 (mm²)
              <input v-sheet-value:area="current.form.surface_area_mm2" class="area-input extra-fee" inputmode="decimal"
                :disabled="saving" :title="String(current.form.surface_area_mm2 ?? '')"
                placeholder="单件面积" aria-label="单件计费面积 (mm²)"
                @input="editNumber($event, { digits: 6, max: 1e12 }, value => current.form.surface_area_mm2 = value || undefined)" />
            </label>
            <label>表面处理 ({{ currency }}/m²)
              <el-input-number v-model="current.form.surface_rate_per_m2" :controls="false"
                :precision="6" :min="0" :max="1e8" placeholder="每平方米单价" aria-label="表面处理每平方米单价" />
            </label>
            <span v-if="commonAmount.surface != null" class="surface-result">
              {{ commonAmount.surface.toFixed(2) }} {{ currency }}/件 · 各档手填优先
            </span>
          </template>
          <div class="summary" aria-live="polite">
            <span v-if="error" class="changed">{{ error }}</span>
            <strong v-else-if="result"
              >主档单价　{{ result.unit_price }} {{ currency }} / {{ current.line.unit_name }}</strong
            >
            <span v-else>按需填入费用，自动计算各档单价</span>
            <template v-if="current.originalPricing != null">
              <span class="changed">{{ showingOriginal ? "保留历史单价（旧计价规则）" : "重新核价，按当前材料和工序计算" }}</span>
              <el-button v-if="pricingKey(current) === current.originalPricing" link type="primary"
                @click="current.repriceLegacy = current.repriceLegacy ? undefined : true">
                {{ showingOriginal ? "按工序重新核价" : "恢复历史单价" }}
              </el-button>
            </template>
          </div>
        </div>
        <ProcessCostGrid
          ref="sheet"
          :key="continuous ? 'sheet' : current.line.id"
          :drafts="continuous ? targets : undefined"
          :progress="continuous ? progress : undefined"
          @activate="activate"
          @preview="row => preview(rows.indexOf(row))"
          v-model:hidden="hiddenColumns"
          v-model:widths="widths"
          :current-draft="current"
          :price-hints="priceHints"
          :line="current.line"
          :form="current.form"
          :common="commonAmount"
          :use-stored-prices="showingOriginal"
          :invalid="!!error"
          :tooling="toolingAmount(current)"
          @update:tooling="updateTooling"
          :library="pricedLibrary"
          :fields="sheetFields"
          :rows="current.breakdown"
          :unit="current.line.unit_name"
          :currency="currency"
          :disabled="saving"
        >
          <template #material>
            <ManualMaterial
              v-model="current.material"
              :form="current.form"
              :quote-id="quoteId"
              :currency="currency"
              :loading="loadingLibrary"
              :library="pricedLibrary"
              :exchange-rate="rate"
            />
          </template>
        </ProcessCostGrid>
        <div :key="current.line.id" class="extras">
          <template v-if="extraFees.length"
            ><h4>附加项目 · 不收费填 0</h4>
            <label v-for="fee in extraFees" :key="fee.item_code" class="amount"
              >{{ fee.item_name_snapshot || fee.item_code
              }}<el-input-number
                v-model="fee.engineering_amount"
                placeholder="工程金额"
                :precision="2"
                :min="0"
                :max="100000000"
                :controls="false"
            /></label>
          </template>
          <el-button
            v-if="current.line.manual_cost && !current.line.tooling_in_unit_price"
            link
            :disabled="dirty[index]"
            @click="save('direct')"
            >保留已存原价，改为直接填价</el-button
          >
        </div>
      </el-form>
    </div>
    <template #footer>
      <div class="erp-form-actions">
        <span v-if="current" class="counter"
          >第 {{ index + 1 }} / {{ rows.length }} 项　·　Ctrl + Enter 保存并继续　·　回明细提交初审</span
        >
        <el-button :disabled="saving" @click="close">关闭</el-button>
        <el-button :disabled="pendingDraft || saving || previousIndex == null" @click="jump(previousIndex!)"
          >上一项</el-button
        >
        <el-button :disabled="pendingDraft || saving || loadingLibrary || fieldsFailed || (!dirty.some(Boolean) && !rateChanged)" @click="save('all')"
          >保存进度</el-button
        >
        <el-button
          type="primary"
          :loading="saving"
          :disabled="pendingDraft || loadingLibrary || fieldsFailed || !filtered.length || (!showingOriginal && !inputs) || !!error || !quotedMaterial(current)"
          @click="save('next')"
          >{{ nextIndex == null ? "保存当前项" : "保存并下一项" }}</el-button
        >
      </div>
    </template>
  </el-dialog>
  <CostDrawingWindow
    v-if="visible"
    ref="drawingWindow"
    :quote-id="quoteId"
    :line="filtered.length ? current?.line : undefined"
  />
</template>

<style scoped>
.recognition-progress {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.recognition-progress strong { color: var(--el-color-primary); }
.quick-facts {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
  padding: 6px 10px;
  margin: 6px 0;
  font-size: 13px;
  background: var(--el-color-primary-light-9);
}
.fact, .area-input {
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: var(--el-bg-color);
  padding: 3px 8px;
}
.area-input {
  width: 135px;
  height: 32px;
  box-sizing: border-box;
  text-align: center;
  color: var(--el-text-color-regular);
}
.area-input:focus { outline: 1px solid var(--el-color-primary); }
.fact {
  display: inline-flex;
  min-width: 0;
  max-width: 100%;
  padding: 0;
  overflow: hidden;
}
.fact-label, .fact-value { padding: 4px 8px; line-height: 18px; }
.fact-label {
  display: flex;
  align-items: center;
  flex: none;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
  border-right: 1px solid var(--el-border-color);
}
.fact-value {
  max-height: 54px;
  overflow: auto;
  overflow-wrap: anywhere;
  color: var(--el-text-color-primary);
  font-weight: 500;
}
.quick-facts strong, .surface-result { color: var(--el-color-primary); font-size: 13px; }
.draft-status { font-size: 12px; color: var(--el-text-color-secondary); }
.recovery { padding: 20px; background: var(--el-color-primary-light-9); }
.rate-tools {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.rate-tools .el-input-number {
  width: 132px;
}
.rate-tools .el-button {
  margin: 0;
}
:global(.el-dialog.manual-desk.is-fullscreen) {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 0;
}
:global(.manual-desk > .el-dialog__header) {
  padding: 14px 56px 14px 20px;
  border-bottom: 1px solid var(--el-border-color-light);
}
:global(.manual-desk > .el-dialog__body) {
  min-height: 0;
  flex: 1;
  display: flex;
  overflow: auto;
}
:global(.manual-desk > .el-dialog__footer) {
  padding: 12px 20px;
  border-top: 1px solid var(--el-border-color-light);
}
.erp-form-actions {
  margin: 0;
  align-items: center;
}
.counter {
  margin-right: auto;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.desk-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: auto;
  padding: 0 20px 16px;
}
.bar,
.batch,
.amount,
.filter {
  display: flex;
  align-items: center;
  gap: 12px;
}
.bar,
.filter,
.batch {
  flex-wrap: wrap;
  font-size: 13px;
}
.bar strong {
  font-size: 17px;
  color: var(--el-text-color-primary);
}
.batch {
  padding: 12px 20px;
  align-items: flex-end;
  border-bottom: 1px solid var(--el-border-color-light);
  max-height: 30vh;
  overflow: auto;
}
.batch .el-form-item {
  margin: 0;
  width: 124px;
}
.batch .el-form-item:first-child {
  width: 230px;
}
.desk-body > * {
  flex: none;
}
.filter {
  padding: 10px 0;
}
.tip {
  margin-left: auto;
  color: var(--el-text-color-secondary);
}
.goods {
  overflow: auto;
}
.goods {
  max-height: 29vh;
}
.goods table {
  width: 100%;
  border-spacing: 0;
  border-top: 1px solid var(--el-border-color-light);
  border-left: 1px solid var(--el-border-color-light);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.goods table {
  min-width: 1100px;
  table-layout: fixed;
}
.goods :is(th, td) {
  padding: 7px 10px;
  border-right: 1px solid var(--el-border-color-light);
  border-bottom: 1px solid var(--el-border-color-light);
  text-align: left;
  overflow-wrap: anywhere;
}
.goods th {
  background: var(--el-fill-color-light);
  color: var(--el-text-color-regular);
  white-space: nowrap;
}
.goods th {
  position: sticky;
  top: 0;
  z-index: 1;
}
.goods tbody tr {
  cursor: pointer;
  scroll-margin-top: 38px;
}
.goods tbody tr:hover {
  background: var(--el-fill-color-lighter);
}
.goods tbody tr.active {
  background: var(--el-color-primary-light-9);
}
.goods .active td:first-child {
  box-shadow: inset 3px 0 var(--el-color-primary);
}
.goods tr:not(.active) td span {
  display: block;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.link {
  padding: 0;
  border: none;
  background: transparent;
  color: var(--el-color-primary);
  cursor: pointer;
  font: inherit;
  text-align: left;
}
.link:hover {
  text-decoration: underline;
}
.complete {
  color: var(--el-color-success);
}
.changed {
  color: var(--el-color-warning);
}
.requirements {
  max-width: 45vw;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.editor.continuous {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-height: 0;
}
.continuous .bar {
  padding: 0;
}
.editor:not(.continuous) .bar {
  padding: 16px 0 10px;
}
.params {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 18px;
  align-items: center;
}
.params label {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
}
.params .el-input-number {
  width: 135px;
}
.required::before {
  content: "* ";
  color: var(--el-color-danger);
}
.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  font-size: 13px;
  padding: 10px 0;
}
.summary strong {
  color: var(--el-color-primary);
  font-size: 16px;
}
.extras {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}
.extras:empty { display: none; }
.amount {
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
</style>
