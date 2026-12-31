<script setup lang="ts">
import { computed, ref, shallowRef } from "vue";
import type { ManualField, ManualCost, ProcessCostKey, ProcessCostRow, QuoteLine } from "./api";
import { ElMessage } from "element-plus";
import { editStock, purchaseTotalCents, displayedMaterial, tierAmount, commonCosts, type CommonCosts, pastedCosts, storedUnitPrice, toolingShare, unitCost } from "./manualCost";

import { hasDirectPrice, savedDetails, pricingError, costDetails, keepOriginal, toolingAmount, sheetHeaders, operations, parameters, extra, operationCost, type Column, type CostDraft } from "./costSheet";
import ComponentRows from "./ComponentRows.vue";
import MaterialRows from "./MaterialRows.vue";
import type { MaterialOption } from "./manualCost";
import ContinuousCostRows from "./ContinuousCostRows.vue";
import { displayValue, editNumber, vSheetValue } from "./sheetValue";
import { useSheetNavigation } from "./useSheetNavigation";

const props = defineProps<{
  library?: MaterialOption[];
  priceHints?: WeakMap<Partial<ManualCost>, string>;
  fields?: ManualField[];
  drafts?: CostDraft[];
  currentDraft?: CostDraft;
  widths?: Record<string, number>;
  progress?: Map<string, string>;
  line: QuoteLine;
  rows: ProcessCostRow[];
  tooling?: number;
  form: Partial<ManualCost>;
  common?: CommonCosts;
  invalid?: boolean;
  useStoredPrices?: boolean;
  hidden?: string[];
  currency: string;
  unit: string;
  disabled?: boolean;
  readonly?: boolean;
}>();
const emit = defineEmits<{ "update:widths": [value: Record<string,number>]; activate: [row: CostDraft]; preview: [row: CostDraft]; "update:hidden": [value: string[]]; "update:tooling": [value?: number] }>();
type Panel = { add: () => void };
const componentPanels = new Map<string, Panel>();
const materialPanels = new Map<string, Panel>();
function bindPanel(map: Map<string, Panel>, id: string, panel: unknown) {
  if (panel) map.set(id, panel as Panel);
  else map.delete(id);
}
const selection = ref<{ id: string; tier: number }>();
function selectTier(event: Event) {
  const row = (event.target as HTMLElement).closest<HTMLTableRowElement>("tr[data-tier]");
  if (row) selection.value = { id: row.closest("tbody")?.dataset.id ?? props.line.id, tier: Number(row.dataset.tier) };
}
const selectedTier = computed(() => {
  const selected = selection.value;
  return selected && selected.id === props.line.id && props.rows[selected.tier] ? selected.tier : 0;
});
const fees = computed(() => props.fields?.map(f => [f.id, f.name, f.color] as const) ?? operations);
const headers = computed(() => sheetHeaders(fees.value));
const columnKeys = computed(() => headers.value.map(([key]) => key));
const rules = computed(() => new Map<string, ManualField>(props.fields?.map(f => [f.id, f])));
function rowPrice(i: number) {
  return props.useStoredPrices ? storedUnitPrice(props.line, i) :
    unitCost(props.rows[i], props.tooling, props.common, props.fields);
}
// 汇总只读取当前档的工程单价，所有分项按分拆分，不写回核价数据。
const summary = computed(() => {
  const i = selectedTier.value;
  const row = props.rows[i];
  if (!row) return;
  const draft = props.currentDraft ?? props.drafts?.find(d => d.line.id === props.line.id);
  const common = props.common ?? commonCosts(props.form, draft?.materials, draft?.components);
  const direct = props.drafts && draft && hasDirectPrice(draft, common.material);
  const stored = props.readonly || props.useStoredPrices || direct;
  const price = props.invalid ? undefined : stored ? storedUnitPrice(props.line, i) : rowPrice(i);
  const saved = props.line.manual_cost;
  const hasDetails = !stored || (saved && ("mode" in saved || !i));
  const raw = displayedMaterial(props.line, row.quantity, common, !!stored);
  const purchased = purchaseTotalCents(common.materials ?? [], row.quantity);
  let cents = Math.round(Number(raw === "—" ? 0 : raw) * 100) + (purchased ?? 0);
  for (const part of common.components ?? []) {
    const material = commonCosts(part.parameters).material;
    if (material != null && part.usage)
      cents += Math.round(Number(tierAmount(material, part.usage)) * 100);
  }
  const priced = price != null && hasDetails && purchased != null && cents <= Math.round(price * 100);
  return {
    quantity: row.quantity,
    material: priced ? (cents / 100).toFixed(2) : "—",
    processing: priced ? ((Math.round(price * 100) - cents) / 100).toFixed(2) : "—",
    price: price?.toFixed(2) ?? (props.invalid ? "待核对" : "待填写"),
    total: tierAmount(price, row.quantity),
  };
});
function headerTitle(key: string, label: string) {
  if (key === "casting" && !props.fields) return "外发加工（含原铸造费），按件单独计入单件价格";
  if (key === "amount") return "本档数量 × 单件价格（含开模费分摊）";
  if (key === "material") return "材料费用（只读）按未舍入原料重量 × 每公斤材料价格计算";
  if (key === "net") return "零件净重 (kg)，各档共用";
  if (key === "weight") return "原料重量 (kg)，按尺寸和密度计算";
  const field = rules.value.get(key);
  if (!field) return;
  if (field.pricing === "reference") return label + " · 仅供参考，不计价";
  return label + (field.pricing === "spread" ? " · 按本档数量分摊" : " · 单件费用") +
    (field.category === "process" ? "，计入工序费用" : "，单独计入单价");
}
function headerStyle(color: string) {
  if (!color.startsWith("#")) return;
  const rgb = parseInt(color.slice(1), 16);
  const light = (rgb >> 16) * 299 + ((rgb >> 8) & 255) * 587 + (rgb & 255) * 114;
  return { backgroundColor: color, color: light > 138000 ? "#152333" : "#fff" };
}
const shown = (key: string) => !props.hidden?.includes(key);
const selected = computed({
  get: () => columnKeys.value.filter(shown),
  set: (value: string[]) =>
    emit(
      "update:hidden",
      columnKeys.value.filter((key) => !value.includes(key)),
    ),
});
const visibleOps = computed(() => fees.value.filter(([key]) => shown(key)));
const visibleParams = computed(() => parameters.filter(([key]) => shown(key)));
const visibleHeaders = computed(() => headers.value.filter(([key]) => shown(key)));
function field(key: (typeof parameters)[number][0]) {
  return key === "width_mm" && props.form.shape === "round" ? "diameter_mm" : key;
}
const scroll = ref<HTMLElement>();
const groups = computed(() => props.drafts ?? (props.currentDraft ? [props.currentDraft] : []));
const { handlers, keydown, revealCurrent } = useSheetNavigation(scroll, () => groups.value, visibleHeaders);
const scale = computed(() => props.widths?.__scale ?? 90);
function fitSheet() {
  if (!scroll.value) return;
  const available = scroll.value.getBoundingClientRect().width;
  const percent = Math.max(60, Math.min(125, Math.floor((available - 18) * 100 / tableWidth.value)));
  emit("update:widths", { ...props.widths, __scale: percent });
  scroll.value.scrollLeft = 0;
}
function columnWidth(key: string) {
  const defaults: Record<string, number> = {
    description: 96, drawing: 132, quantity: 52, name: 152, net: 72,
    weight: 68, material: 76, processing: 74, price: 84, amount: 100, engineering_note: 160
  };
  return props.widths?.[key] ?? defaults[key] ?? (visibleOps.value.some(([id]) => id === key) ? 52 : 68);
}
const tableWidth = computed(() => visibleHeaders.value.reduce((sum, [key]) => sum + columnWidth(key), 1));
const sizing = computed(() => ({
  zoom: scale.value / 100,
  "--material-width": columnWidth("name") + "px",
  "--amount-width": shown("amount") ? columnWidth("amount") + "px" : "0px",
  "--price-width": columnWidth("price") + "px",
  "--processing-width": columnWidth("processing") + "px",
  ...(props.drafts && shown("drawing") ? { "--drawing-width": columnWidth("drawing") + "px" } : {}),
}));
function resize(e: PointerEvent, key: string) {
  const grip = e.currentTarget as HTMLElement;
  const head = grip.parentElement!;
  const start = head.offsetWidth;
  const min = key === "name" ? 112 : ["price", "amount", "processing","drawing"].includes(key) ? 68 : 44;
  grip.setPointerCapture(e.pointerId);
  grip.onpointermove = move => {
    const delta = (move.clientX - e.clientX) * (key === "price" || key === "amount" || key === "processing" ? -1 : 1);
    const width = Math.max(min, Math.min(480, Math.round(start + delta * 100 / scale.value)));
    emit("update:widths", { ...props.widths, [key]: width });
  };
  grip.onlostpointercapture = () => { grip.onpointermove = null; };
}
const detail = shallowRef<{ draft: CostDraft; tier: number; stored: boolean }>();
const detailOpen = ref(false);
function showDetail(event: MouseEvent) {
  const cell = (event.target as HTMLElement).closest<HTMLTableCellElement>("tbody td.total");
  if (!cell || cell.closest(".parts")) return;
  const id = cell.closest("tbody")?.dataset.id;
  const draft = props.drafts ? props.drafts.find(d => d.line.id === id) : props.currentDraft;
  if (!draft) return;
  const tier = (cell.parentElement as HTMLTableRowElement).sectionRowIndex;
  const stored = keepOriginal(draft) || !!cell.querySelector("[data-stored=true]");
  detail.value = { draft, tier, stored };
  detailOpen.value = true;
}
const detailData = computed(() => {
  if (!detail.value) return;
  const { draft, tier, stored } = detail.value;
  if (props.readonly) return savedDetails(draft, tier);
  const row = draft.breakdown[tier];
  const common = commonCosts(draft.form, draft.materials, draft.components);
  const tooling = toolingAmount(draft);
  return {
    title: draft.line.drawing_no + " · " + row.quantity + draft.line.unit_name,
    material: !stored && common.material != null
      ? "毛坯重约 " + common.weight + " kg × " + draft.form.price_per_kg + " / kg（按未舍入重量计费）" : "",
    parts: stored ? [] : costDetails(row, tooling, common, draft.fields),
    price: stored ? storedUnitPrice(draft.line, tier) : unitCost(row, tooling, common, draft.fields),
    issue: stored ? "保留原工程单价，不按当前工序重算" : pricingError(draft, common),
  };
});
function focusColumn(column: number) {
  const row = scroll.value?.querySelector<HTMLTableRowElement>("tbody.active tr");
  const input = row?.cells[column]?.querySelector<HTMLInputElement>(".cell");
  input?.focus({ preventScroll: true });
  input?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
defineExpose({ revealCurrent, focusColumn });
const processTarget = computed(() => visibleOps.value.find(([key]) => {
  const rule = rules.value.get(key);
  return rule ? rule.category === "process" && rule.pricing !== "reference" : !["casting", "tooling"].includes(key);
}));
const castingTarget = computed(() => visibleOps.value.find(([key]) => key === "casting" || key === "tooling"));
function locate(key: "start" | "surface" | "casting") {
  const el = scroll.value;
  if (!el) return;
  const first = key === "surface" ? processTarget.value : castingTarget.value;
  const target = key !== "start" && first ? el.querySelector<HTMLElement>("th." + first[0] + "-col") : null;
  el.scrollLeft = target ? target.offsetLeft - (el.querySelector("th.quantity")?.clientWidth || 0) - (props.drafts ? el.querySelector("th.drawing-col")?.clientWidth || 0 : 0) : 0;
}
function amount(i: number, key: Column) {
  const row = props.rows[i];
  return key === "tooling" ? (i ? row.tooling_amount : props.tooling) : row.costs[key];
}
function setAmount(i: number, key: Column, value?: number) {
  if (key !== "tooling") props.rows[i].costs[key] = value;
  else if (i) props.rows[i].tooling_amount = value;
  else emit("update:tooling", value);
}
function paste(event: ClipboardEvent, i: number, col: number) {
  const text = event.clipboardData?.getData("text/plain");
  if (!text || props.disabled || props.readonly || !/[\t\n\r,]/.test(text)) return;
  event.preventDefault();
  try {
    const order = visibleOps.value.slice(col).map(([key]) => key);
    const matrix = pastedCosts(text, props.rows.length - i, order.length);
    matrix.forEach((row, r) =>
      row.forEach((value, c) => {
        if (value != null) setAmount(i + r, order[c], value);
      }),
    );
  } catch (error) {
    ElMessage.warning((error as Error).message);
  }
}
function fillEmpty() {
  const [main, ...rest] = props.rows;
  for (const row of rest) {
    for (const k of Object.keys(main.costs) as ProcessCostKey[]) {
      if (!shown(k)) continue;
      if (row.costs[k] == null && main.costs[k] != null) row.costs[k] = main.costs[k];
    }
  }
}
</script>

<template>
  <div class="sheet" :class="{ multi: drafts, pinned: drafts && shown('drawing') }">
    <div class="toolbar">
      <el-popover trigger="click" placement="bottom-start" :width="456">
        <template #reference>
          <el-button size="small" type="primary" plain
            >显示列（{{ selected.length }}/{{ headers.length }}）</el-button
          >
        </template>
        <div class="column-heading">
          <strong>勾选要显示的列</strong>
          <el-button link @click="emit('update:widths', {})">重置尺寸</el-button>
          <el-button link type="primary" @click="emit('update:hidden', [])">全部显示</el-button>
        </div>
        <el-checkbox-group v-model="selected" class="column-options">
          <el-checkbox
            v-for="[key, label] in headers"
            :key="key"
            :value="key"
            :title="label"
            :disabled="key === 'quantity' || key === 'price'"
            >{{ label }}</el-checkbox
          >
        </el-checkbox-group>
        <small>数量与单件价格固定显示。隐藏列仍计价，粘贴按可见列顺序。</small>
      </el-popover>
      <label v-if="widths" class="sheet-size">格子大小
        <select :value="scale" aria-label="格子大小" @change="emit('update:widths', { ...widths, __scale: Number(($event.target as HTMLSelectElement).value) })">
          <option v-for="value in [...new Set([60, 70, 80, 90, 100, 110, 125, scale])].sort((a, b) => a - b)" :key="value" :value="value">{{ value }}%</option>
        </select>
      </label>
      <el-button v-if="widths" size="small" @click="fitSheet">适应全表</el-button>
      <el-button-group size="small">
        <el-button @click="locate('start')">材料</el-button>
        <el-button :disabled="!processTarget" @click="locate('surface')">加工工序</el-button>
        <el-button :disabled="!castingTarget" @click="locate('casting')">外发与开模</el-button>
      </el-button-group>
      <span>{{ currency }} / {{ unit }} · 未税</span>
      <el-popover v-if="!readonly" :width="330" trigger="hover">
        <template #reference><el-button link type="primary" size="small">快捷操作</el-button></template>
        拖选或 Shift + 点击选择区域，拖右下角向下填充。Ctrl + D 向下填充，Delete 清空数值，Ctrl + Z / Y 撤销或重做。
        方向键在数值格间移动，Enter 上下换行，Tab 切列，Ctrl + Enter 保存并继续。拖动表头边缘调整列宽，点击单件价格查看明细。
      </el-popover>
      <template v-if="!readonly && currentDraft">
        <el-button size="small" link type="primary" :disabled="disabled || (currentDraft.components?.length ?? 0) >= 100"
          @click="componentPanels.get(line.id)?.add()">＋ 新增组件</el-button>
        <el-button size="small" link type="primary" :disabled="disabled || (currentDraft.materials?.length ?? 0) >= 100"
          @click="materialPanels.get(line.id)?.add()">＋ 添加附加材料</el-button>
      </template>
      <el-button v-if="!readonly && rows.length > 1" size="small" :disabled="disabled" @click="fillEmpty"
        >用主档补齐空白费用</el-button
      >
      <span v-if="hidden?.some(id => columnKeys.some(key => key === id))" class="hidden-hint">隐藏列仍计价，粘贴按可见列顺序</span>
      <span v-if="!readonly"
        >尺寸 mm · 重量 kg · 工序金额最多显示两位小数。蓝色表面处理费按面积计算，手填优先，清空恢复自动计算。开模费按数量分摊，其他档留空沿用主档。</span
      >
    </div>
    <div ref="scroll" class="scroll" :style="sizing">
      <table :style="{ width: tableWidth + 'px' }" @keydown.capture="!readonly && !disabled && keydown($event)" aria-label="各数量档单件费用明细" @focusin.capture="selectTier" @click.capture="selectTier" @click="showDetail" v-on="!readonly && !disabled ? handlers : {}">
        <colgroup>
          <col v-for="[key] in visibleHeaders" :key="key" :style="{ width: columnWidth(key) + 'px' }" />
        </colgroup>
        <thead>
          <tr>
            <th
              v-for="[key, label, color] in visibleHeaders"
              :key="key"
              :style="[headerStyle(color), widths?.[key] && { minWidth: widths[key] + 'px' }]"
              :class="[color.startsWith('#') ? '' : color, key + '-col', { quantity: key === 'quantity', total: key === 'price' }]"
              :title="
                headerTitle(key, label) || (key === 'wire'
                  ? '线切割'
                  : key === 'tooling'
                    ? '开模费总额'
                    : key === 'processing'
                      ? '计入工序费用的各项单件金额之和'
                      : key === 'price_per_kg'
                        ? '材料单价 / kg'
                        : key === 'density'
                          ? '密度 g/cm³'
                          : label)
              "
            >
              <span class="grip" title="拖动调整列宽" @pointerdown.stop.prevent="resize($event,key)"></span>
              {{ label }}<small v-if="rules.get(key)?.pricing === 'reference'"> · 参考</small>
              <small v-else-if="key !== 'tooling' && rules.get(key)?.pricing === 'spread'"> · 分摊</small>
            </th>
          </tr>
        </thead>
        <template v-if="drafts">
          <template v-for="draft in drafts" :key="draft.line.id">
            <ContinuousCostRows
              :draft="draft" :readonly="readonly"
              :headers="visibleHeaders"
              :active="draft.line.id === line.id"
              :status="progress?.get(draft.line.id)"
              :disabled="disabled"
              @activate="emit('activate', draft)"
              @preview="emit('preview', draft)"
            >
              <template #material><slot name="material" /></template>
            </ContinuousCostRows>
            <ComponentRows :price-hints="priceHints" :ref="panel => bindPanel(componentPanels, draft.line.id, panel)" v-if="(!readonly && draft.line.id === line.id) || draft.components?.length"
              :draft="draft" :headers="visibleHeaders" :library="library" :currency="currency"
              :disabled="disabled" :readonly="readonly" @activate="emit('activate', draft)" />
            <MaterialRows :ref="panel => bindPanel(materialPanels, draft.line.id, panel)" v-if="(!readonly && draft.line.id === line.id) || draft.materials?.length"
              :items="draft.materials || []" :rows="draft.breakdown" :cols="visibleHeaders.length"
              :library="library" :currency="currency" :unit="draft.line.unit_name" :disabled="disabled" :readonly="readonly"
              @activate="emit('activate', draft)" />
          </template>
        </template>
        <tbody v-else>
          <tr v-for="(row, i) in rows" :key="row.quantity" :data-tier="i">
            <td v-if="shown('description')" class="text" :title="line.description">
              {{ i ? "" : line.description }}
            </td>
            <td v-if="shown('drawing')" class="text" :title="line.drawing_no">
              {{ i ? "" : line.drawing_no }}
            </td>
            <th scope="row" class="quantity">{{ row.quantity }}</th>
            <td v-if="shown('name')" class="material">
              <slot v-if="!i" name="material">{{ line.quoted_material }}</slot>
            </td>
            <td v-for="[key, label, precision, max] in visibleParams" :key="key">
              <template v-if="!i && !(key === 'height_mm' && form.shape === 'round')">
                <template v-if="readonly">{{ displayValue(form[field(key)], key) || "—" }}</template>
                <input v-else v-sheet-value:[key]="form[field(key)]" class="cell"
                  inputmode="decimal" :aria-label="field(key) === 'diameter_mm' ? '直径' : label" :disabled="disabled"
                  :placeholder="field(key) === 'diameter_mm' ? '直径' : ''" :title="String(form[field(key)] ?? '')"
                  @input="editNumber($event, { digits: precision, max }, value => editStock(form, field(key), value))" />
              </template>
            </td>
            <td v-if="shown('net')">
              <template v-if="!i">
                <template v-if="readonly">{{ displayValue(line.weight_kg, "weight") || "—" }}</template>
                <input v-else v-sheet-value:weight="line.weight_kg" class="cell" inputmode="decimal" :disabled="disabled"
                  aria-label="零件净重 (kg)" placeholder="可留空"
                  @input="editNumber($event, { digits: 6, max: 1000000 }, n => line.weight_kg = n ?? null)" />
              </template>
            </td>
            <td v-if="shown('weight')">{{ i ? "" : (common?.weight?.toFixed(3) ?? "—") }}</td>
            <td v-if="shown('material')" class="material-col">
              {{ displayedMaterial(line, row.quantity, common, useStoredPrices) }}
            </td>
            <td v-for="([key, label], j) in visibleOps" :key="key" @paste.capture="paste($event, i, j)"
                :class="{ 'auto-surface': key === 'surface' && row.costs.surface == null && common?.surface != null }">
              <template v-if="readonly">{{
                displayValue(amount(i, key) ?? (key === "tooling" ? tooling : key === "surface" ? common?.surface : undefined), "fee") || "—"
              }}</template>
              <input v-else v-sheet-value:fee="amount(i, key)" class="cell" inputmode="decimal"
                :title="String(amount(i, key) ?? (key === 'surface' ? common?.surface : undefined) ?? '')"
                @input="editNumber($event, { digits: 2, max: 100000000 }, n => setAmount(i, key, n))"
                :aria-label="row.quantity + unit + label"
                :disabled="disabled"
                :placeholder="
                  key === 'surface' ? displayValue(common?.surface, 'fee') : key === 'tooling' && i
                    ? (displayValue(tooling, 'fee') || '同主档')
                    : ''
                "
              />
            </td>
            <td v-if="shown('processing')" class="processing-col">{{ displayValue(operationCost(row, fields, common?.surface), "fee") }}</td>
            <td class="total">
              <span v-if="readonly">{{ rowPrice(i)?.toFixed(2) ?? "待填写" }}</span>
              <button v-else type="button" class="price-link" title="查看单件价格明细">{{ invalid ? "待核对" : (rowPrice(i)?.toFixed(2) ?? "待填写") }}</button>
            </td>
            <td v-if="shown('amount')" class="amount-col">{{ invalid ? "待核对" : tierAmount(rowPrice(i), row.quantity) }}</td>
            <td v-if="shown('engineering_note')">
              <template v-if="!i">
                <span v-if="readonly" class="material">{{ line.engineering_note }}</span>
                <input v-else v-model="line.engineering_note" class="sheet-note" aria-label="工程内部备注" maxlength="1000" :disabled="disabled" :title="line.engineering_note" />
              </template>
            </td>
          </tr>
        </tbody>
        <ComponentRows :price-hints="priceHints" :ref="panel => bindPanel(componentPanels, line.id, panel)" v-if="!drafts && currentDraft && (!readonly || currentDraft.components?.length)"
          :draft="currentDraft" :headers="visibleHeaders" :library="library" :currency="currency"
          :disabled="disabled" :readonly="readonly" />
        <MaterialRows :ref="panel => bindPanel(materialPanels, line.id, panel)" v-if="!drafts && (currentDraft || common?.materials?.length)"
          :items="currentDraft?.materials || common?.materials || []" :rows="rows" :cols="visibleHeaders.length"
          :library="library" :currency="currency" :unit="unit" :disabled="disabled" :readonly="readonly" />
      </table>
    </div>
    <el-dialog v-model="detailOpen" append-to-body title="单件价格明细" width="min(440px, 94vw)">
      <template v-if="detailData">
        <strong>{{ detailData.title }} · {{ currency }} / {{ unit }}（未税）</strong>
        <p v-if="detailData.material">{{ detailData.material }}</p>
        <div class="price-list">
          <div v-for="(part,i) in detailData.parts" :key="i">
            <span>{{ part.name }}</span><span>{{ part.formula }}</span><b>{{ part.amount }}</b>
          </div>
        </div>
        <div v-if="detailData.issue">{{ detailData.issue }}</div>
        <strong v-if="readonly || !detailData.issue || detail?.stored">单件价格　{{ detailData.price?.toFixed(2) ?? "待填写" }}</strong>
      </template>
    </el-dialog>
    <div v-if="summary" class="tier-summary" aria-label="当前数量档报价汇总">
      <span class="drawing" :title="line.drawing_no">图号 <b>{{ line.drawing_no }}</b></span>
      <span>数量 <b>{{ summary.quantity }} {{ unit }}</b></span>
      <span title="每件成品的主料、附加材料和组件原料合计">材料费/件 <b>{{ summary.material }}</b></span>
      <span title="单价扣除材料费，含计入单价的外发、分摊和其他费用">加工总费用/件 <b>{{ summary.processing }}</b></span>
      <span>单价 <strong>{{ summary.price }}</strong></span>
      <span>总价 <strong>{{ summary.total }}</strong> {{ currency }}</span>
    </div>
    <div :key="line.id" class="supplement">
      <div v-for="(row,i) in rows" :key="row.quantity" class="tier" :class="{ selected: i === selectedTier && rows.length > 1 }"
        @focusin="selection = { id: line.id, tier: i }" @click="selection = { id: line.id, tier: i }">
        <strong v-if="rows.length > 1">{{ row.quantity }} {{ unit }}</strong>
        <label v-for="[key, label] in extra" :key="key"
          >{{ label }}
          <span v-if="readonly">{{ displayValue(row.costs[key], "fee") || "—" }}</span>
          <input v-else v-sheet-value:fee="row.costs[key]" class="extra-fee" inputmode="decimal"
            :disabled="disabled" :aria-label="row.quantity + unit + label" :title="String(row.costs[key] ?? '')"
            @input="editNumber($event, { digits: 2, max: 100000000 }, n => row.costs[key] = n)" />
        </label>
        <span v-if="row.tooling_amount ?? tooling">每件开模费 {{ toolingShare(row.tooling_amount ?? tooling, row.quantity).toFixed(2) }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tier-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 0;
  padding: 9px 0;
  background: var(--el-color-primary-light-9);
  border-block: 1px solid var(--el-color-primary-light-7);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
.tier-summary span {
  flex: 1 0 auto;
  padding-inline: 12px;
  white-space: nowrap;
  color: var(--el-text-color-regular);
}
.tier-summary span + span { border-left: 1px solid var(--el-color-primary-light-7); }
.tier-summary .drawing { flex: 2 1 180px; overflow: hidden; text-overflow: ellipsis; }
.tier-summary b, .tier-summary strong { margin-left: 6px; color: var(--el-text-color-primary); }
.tier-summary strong { font-size: 16px; color: var(--el-color-primary); }
.tier.selected strong { color: var(--el-color-primary); }
.sheet:not(.multi) .scroll { max-height: 48vh; scroll-padding-block-start: 42px; }
.sheet:not(.multi) .tier-summary { position: sticky; bottom: 0; z-index: 5; }
.price-list { margin: 12px 0; overflow: auto; max-height: 55vh; }
.price-list div { display: grid; grid-template-columns: 1fr auto minmax(82px, auto); padding: 8px 0; border-bottom: 1px solid var(--el-border-color-lighter); font-variant-numeric: tabular-nums; }
.price-list b { text-align: right; }
.scroll :deep(.price-link) { cursor: pointer; border: none; background: transparent; color: inherit; font: inherit; }
.scroll :deep(.price-link:hover) { text-decoration: underline; }
thead th { position: relative; box-sizing: border-box; }
.grip { position: absolute; inset: 0 0 0 auto; width: 7px; cursor: col-resize; touch-action: none; }
.grip:hover { background: #1677ff88; }
:is(.total,.processing-col,.amount-col) .grip { right: auto; left: 0; }
.scroll :deep(.axis > td), .scroll :deep(td.axis), .scroll :deep(th.axis) {
  background-image: linear-gradient(#409eff1a,#409eff1a);
}
.scroll :deep(th.axis) { box-shadow: inset 0 -3px #145ab4; }
.scroll :deep(td.selected), .scroll :deep(td.filling) { background: var(--el-color-primary-light-8) !important; }
.scroll :deep(td.fill-corner) { position: relative; }
.scroll :deep(td.fill-corner::after) {
  position: absolute; content: ""; bottom: 0; right: 0; width: 9px; height: 9px;
  cursor: crosshair; background: var(--el-color-primary); border: 1px solid white;
}
.scroll :deep(td.filling) { outline: 1px dashed var(--el-color-primary); outline-offset: -1px; }

.column-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.column-options {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  max-height: 55vh;
  overflow: auto;
  margin: 8px 0;
}
.column-options .el-checkbox {
  margin-right: 0;
}
.column-options :deep(.el-checkbox__label) {
  overflow: hidden;
  text-overflow: ellipsis;
}
.toolbar .hidden-hint {
  color: var(--el-color-warning);
}

.sheet {
  min-width: 0;
  margin: 12px 0;
}
.toolbar,
.tier,
.supplement,
label {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.toolbar,
.supplement {
  font-size: 13px;
}
.toolbar {
  margin-bottom: 10px;
}
.supplement {
  margin-top: 12px;
  gap: 10px 22px;
}
.tier span,
.toolbar span {
  color: var(--el-text-color-regular);
}
.scroll {
  container-type: inline-size;
  --price-width: 104px;
  --processing-width: 92px;
  overflow: auto;
  position: relative;
  scroll-padding-inline: 82px calc(var(--amount-width) + var(--price-width) + 4px);
}
.scroll:has(.processing-col) {
  scroll-padding-inline-end: calc(var(--amount-width) + var(--price-width) + var(--processing-width) + 4px);
}
table {
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  border-left: 1px solid var(--el-border-color);
  border-top: 1px solid var(--el-border-color);
}
th,
td,
:slotted(td) {
  background: var(--el-bg-color);
  border-right: 1px solid var(--el-border-color);
  border-bottom: 1px solid var(--el-border-color);
  padding: 3px;
  text-align: right;
  white-space: nowrap;
  min-width: 0;
}
thead th {
  text-align: center;
  padding: 6px 2px;
  white-space: normal;
  overflow-wrap: anywhere;
  background: var(--el-fill-color-light);
}
thead .surface {
  background: #609439;
  color: white;
}
thead .heat {
  background: #fff2cc;
  color: #382900;
}
thead .green {
  background: #00b050;
  color: #082714;
}
thead .blue {
  background: #00b0f0;
  color: #052433;
}
thead .gold {
  background: #ffc000;
  color: #302000;
}
thead .teal {
  background: #39b9af;
  color: #082725;
}
thead .pink {
  background: #efb3b7;
  color: #392326;
}
thead .red {
  background: #e72222;
  color: white;
}
.text {
  max-width: 200px;
  text-align: left;
  padding-inline: 8px;
  overflow: hidden;
  text-overflow: ellipsis;
}
.material {
  min-width: var(--material-width);
  text-align: left;
  white-space: normal;
  overflow-wrap: anywhere;
}
.scroll :deep(.quantity),
.scroll :deep(.processing-col),
.scroll :deep(.total) {
  position: sticky;
  z-index: 1;
  text-align: center;
}
.scroll :deep(.quantity) {
  left: 0;
  box-shadow: 1px 0 var(--el-border-color);
}
.scroll :deep(.processing-col),
.scroll :deep(.total) {
  box-sizing: border-box;
  font-weight: 600;
  padding-inline: 6px;
}
.scroll :deep(.processing-col) {
  right: calc(var(--price-width) + var(--amount-width));
  min-width: var(--processing-width);
  width: var(--processing-width);
}
.scroll :deep(.amount-col) {
  position: sticky;
  right: 0;
  z-index: 1;
  box-sizing: border-box;
  width: var(--amount-width);
  min-width: var(--amount-width);
  font-weight: 600;
  text-align: right;
  background: var(--el-bg-color);
}
.scroll :deep(.total) {
  right: var(--amount-width);
  min-width: var(--price-width);
  width: var(--price-width);
  color: var(--el-color-primary);
}
.scroll :deep(.processing-col),
.scroll :deep(.total:not(.processing-col + .total)) {
  box-shadow: -1px 0 var(--el-border-color);
}
.scroll :deep(thead .processing-col),
.scroll :deep(thead .total) {
  background: var(--el-color-primary-light-8);
  color: var(--el-color-primary);
}
.scroll :deep(tbody .processing-col),
.scroll :deep(tbody .total) {
  background: var(--el-color-primary-light-9);
}
.multi {
  --drawing-width: 0px;
  display: flex;
  flex: 1 0 240px;
  flex-direction: column;
  min-height: 240px;
}
.multi.pinned {
  --drawing-width: 146px;
}
.multi .scroll {
  flex: 1 1 0;
  min-height: 130px;
  scroll-padding-block-start: 42px;
  scroll-padding-inline-start: calc(82px + var(--drawing-width));
  border-bottom: 1px solid var(--el-border-color);
}
.multi .scroll :deep(.quantity) {
  left: var(--drawing-width);
}
.multi .scroll :deep(.drawing-col) {
  position: sticky;
  left: 0;
  z-index: 2;
  box-sizing: border-box;
  width: var(--drawing-width);
  min-width: var(--drawing-width);
  max-width: var(--drawing-width);
}
.sheet .scroll thead th {
  position: sticky;
  top: 0;
  z-index: 3;
}
.sheet .scroll thead :is(.drawing-col, .quantity, .total, .processing-col, .amount-col) {
  z-index: 4;
}
.multi .scroll :deep(tbody.active .drawing-col) {
  box-shadow: inset 3px 0 var(--el-color-primary);
}
.multi .scroll :deep(tbody.active .total) {
  background: var(--el-color-primary-light-8);
}
.multi .supplement {
  max-height: 13vh;
  overflow-y: auto;
}
tbody tr:hover td:not(.total, .processing-col) {
  background: var(--el-fill-color-lighter);
}
:deep(.el-input-number) {
  width: 82px;
}
:deep(.el-input-number .el-input__wrapper) {
  padding-inline: 5px;
}
:deep(.el-input-number input) {
  text-align: right;
}
.sheet-size select {
  border: 1px solid var(--el-border-color);
  border-radius: 4px;
  background: var(--el-bg-color);
  color: inherit;
  height: 24px;
}
.scroll :deep(.el-input-number) { width: 100%; min-width: 0; }
.scroll :deep(.el-input-number .el-input__wrapper) { padding-inline: 2px; }
.scroll :deep(input) { font-size: 12px; min-width: 0; }
.extra-fee, .scroll :deep(.sheet-note), .scroll .cell {
  width: 100%;
  height: 30px;
  padding-inline: 2px;
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 3px;
  box-sizing: border-box;
}
.extra-fee { width: 86px; height: 26px; text-align: right; }
.scroll .cell { text-align: right; }
.scroll :deep(td.auto-surface),
.scroll :deep(td.auto-surface .cell::placeholder) {
  color: var(--el-color-primary);
  opacity: 1;
}
.scroll :deep(.sheet-note:focus), .scroll .cell:focus { outline: 1px solid var(--el-color-primary); }
.scroll :deep(.price-link) { padding-inline: 0; }
.scroll :deep(.material-input) { gap: 3px; }
.scroll :deep(.material-input .el-input__wrapper) { padding-inline: 4px; }
</style>
