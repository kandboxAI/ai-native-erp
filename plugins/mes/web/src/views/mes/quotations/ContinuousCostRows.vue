<script setup lang="ts">
import { computed, nextTick } from "vue";
import { displayValue, editNumber, vSheetValue } from "./sheetValue";
import { displayedMaterial, tierAmount, commonCosts, storedUnitPrice, unitCost } from "./manualCost";
import {
  cellKey, hasDirectPrice, savedLabor, keepOriginal, operationCost, pricingError,
  readCell, toolingAmount, writeCell, type CostDraft, type Header, type SheetLine
} from "./costSheet";

const props = defineProps<{
  draft: CostDraft;
  headers: Header[];
  active: boolean;
  readonly?: boolean;
  disabled?: boolean;
  status?: string;
}>();
const emit = defineEmits<{ activate: []; preview: [] }>();
const common = computed(() => commonCosts(props.draft.form, props.draft.materials, props.draft.components));
const issue = computed(() => props.readonly ? "" : pricingError(props.draft, common.value));
const original = computed(() => keepOriginal(props.draft));
const tooling = computed(() => toolingAmount(props.draft));
const lines = computed(() => props.draft.breakdown.map((row, tier) => {
  const line = { draft: props.draft, tier };
  return { row, tier, cells: props.headers.map(([key, label]) => {
    const spec = cellKey(line, key);
    return { key, label, edit: spec && { line, spec } };
  }) };
}));
const directPrice = computed(() => hasDirectPrice(props.draft, common.value.material));
function total(tier: number, extended = false) {
  if (issue.value) return "待核对";
  const amount = props.readonly || original.value || directPrice.value ? storedUnitPrice(props.draft.line, tier)
    : unitCost(props.draft.breakdown[tier], tooling.value, common.value, props.draft.fields);
  if (extended) return tierAmount(amount, props.draft.breakdown[tier].quantity);
  return amount?.toFixed(2) ?? "待填写";
}
type Edit = { line: SheetLine; spec: NonNullable<ReturnType<typeof cellKey>> };
function display(edit: Edit) {
  const n = props.readonly && edit.spec.field === "tooling"
    ? props.draft.breakdown[edit.line.tier].tooling_amount ?? props.draft.tooling
    : readCell(edit.line, edit.spec.field);
  return n == null ? "" : n.toFixed(edit.spec.digits);
}
function displayKind(edit: Edit) {
  if (edit.spec.field === "density" || edit.spec.field === "price_per_kg") return edit.spec.field;
  if (edit.spec.field === "net") return "weight";
  return edit.spec.digits === 2 ? "fee" : edit.spec.field;
}
function change(event: Event, edit: Edit) {
  editNumber(event, edit.spec, value => writeCell(edit.line, edit.spec.field, value));
}
function activateCell(event: FocusEvent) {
  if (!(event.target as HTMLElement).matches(".pick")) emit("activate");
}
async function editMaterial(event: Event) {
  const cell = (event.currentTarget as HTMLElement).parentElement;
  emit("activate");
  await nextTick();
  cell?.querySelector("input")?.focus();
}
</script>

<template>
  <tbody :class="{ active }" :data-id="draft.line.id" @focusin="activateCell" @click="emit('activate')">
    <tr v-for="{ row, tier, cells } in lines" :key="row.quantity" :data-tier="tier" :class="{ secondary: tier }">
      <td v-for="{ key, label, edit } in cells" :key="key" :data-key="key"
        :class="[key + '-col', { total: key === 'price', quantity: key === 'quantity',
          'auto-surface': key === 'surface' && row.costs.surface == null && common.surface != null }]">
        <button v-if="key === 'drawing'" type="button" class="drawing-link"
          :title="draft.line.drawing_no + ' · ' + draft.line.drawing_revision + ' · ' + status + ' · 查看图纸'"
          :disabled="disabled" @click.stop="emit('preview')">
          <i :class="{ changed: status === '未保存', done: status === '已完成' }"></i>
          {{ draft.line.drawing_no }}
        </button>
        <span v-else-if="key === 'description'" :title="draft.line.description">{{ tier ? "" : draft.line.description }}</span>
        <template v-else-if="key === 'name' && !tier">
          <span v-if="readonly" class="saved-material">{{ draft.material || "—" }}</span>
          <slot v-else-if="active" name="material" />
          <button v-else type="button" class="pick" :disabled="disabled" @click.stop="editMaterial"
            :title="draft.material || draft.line.customer_material">{{ draft.material || "选择材料" }}</button>
        </template>
        <template v-else-if="key === 'quantity'">{{ row.quantity }}</template>
        <template v-else-if="key === 'weight'">{{ tier ? "" : (common.weight?.toFixed(3) ?? "—") }}</template>
        <template v-else-if="key === 'material'">{{ displayedMaterial(draft.line, row.quantity, common, readonly || original) }}</template>
        <template v-else-if="key === 'processing'">{{ readonly && draft.line.manual_cost && !("mode" in draft.line.manual_cost)
          ? displayValue(savedLabor(draft, tier), "fee") || "—" : displayValue(operationCost(row, draft.fields, common.surface), "fee") }}</template>
        <template v-else-if="key === 'amount'">{{ total(tier, true) }}</template>
        <button type="button" class="price-link" v-else-if="key === 'price'" :data-stored="original || directPrice" :title="readonly ? '查看单件价格明细' : issue || (original ? '保留历史单价' : directPrice ? '已存工程价，填写费用后重新计算' : '')">{{ total(tier) }}</button>
        <template v-else-if="key === 'engineering_note' && !tier">
          <span v-if="readonly" class="saved-material">{{ draft.line.engineering_note }}</span>
          <input v-else v-model="draft.line.engineering_note" class="sheet-note" aria-label="工程内部备注" maxlength="1000" :disabled="disabled" :title="draft.line.engineering_note" />
        </template>
        <span v-else-if="readonly && edit">{{ displayValue(display(edit), displayKind(edit)) || (key === "surface" ? displayValue(common.surface, "fee") : "") || "—" }}</span>
        <input v-else-if="edit" v-sheet-value:[displayKind(edit)]="display(edit)" class="cell" type="text" inputmode="decimal"
          autocomplete="off" :disabled="disabled"
          :aria-label="[draft.line.drawing_no, row.quantity + draft.line.unit_name, edit.spec.field === 'diameter_mm' ? '直径' : label].join(' ')"
          :placeholder="key === 'net' ? '可留空' :
            key === 'surface' ? displayValue(common.surface, 'fee') :
            key === 'tooling' ? (tier ? displayValue(tooling, 'fee') || '同主档' : '') :
            edit.spec.field === 'diameter_mm' ? '直径' : ''"
          :title="display(edit) || (key === 'surface' ? displayValue(common.surface, 'fee') : '')"
          @input="change($event, edit)" />
      </td>
    </tr>
  </tbody>
</template>

<style scoped>
.saved-material { white-space: normal; overflow-wrap: anywhere; }
td {
  height: 34px;
  padding: 0 5px;
  background: var(--el-bg-color);
  border-right: 1px solid var(--el-border-color);
  border-bottom: 1px solid var(--el-border-color);
  text-align: right;
  white-space: nowrap;
}
.secondary td { background: var(--el-fill-color-extra-light); }
.active td { background: var(--el-color-primary-light-9); }
td:has(.cell) { padding: 0; }
.cell {
  width: 100%;
  min-width: 0;
  height: 32px;
  box-sizing: border-box;
  padding-inline: 2px;
  text-align: right;
  background: transparent;
  border: none;
  color: var(--el-text-color-primary);
  font: inherit;
}
.cell:focus {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
  background: var(--el-bg-color);
}
.cell::placeholder { color: var(--el-text-color-placeholder); }
.description-col span, .drawing-link, .pick {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  text-align: left;
}
.description-col span { max-width: 120px; }
.name-col { min-width: var(--material-width); }
.drawing-link, .pick {
  cursor: pointer;
  padding: 0;
  border: none;
  background: transparent;
  font: inherit;
  color: var(--el-color-primary);
  white-space: nowrap;
  max-width: calc(var(--drawing-width) - 12px);
}
.pick {
  width: 100%;
  max-width: var(--material-width);
  min-height: 30px;
  white-space: normal;
  overflow-wrap: anywhere;
  color: var(--el-text-color-regular);
}
.drawing-link:hover { text-decoration: underline; }
.drawing-link i {
  display: inline-block;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--el-text-color-placeholder);
}
.drawing-link .changed { background: var(--el-color-warning); }
.drawing-link .done { background: var(--el-color-success); }
td.selected { background: var(--el-color-primary-light-8) !important; }
</style>
