<script setup lang="ts">
import { computed, nextTick, type ObjectDirective } from "vue";
import { ElMessage } from "element-plus";
import { requiresWeight } from "./validation";
import { displayedMaterial, tierAmount, commonCosts, storedUnitPrice, unitCost } from "./manualCost";
import {
  cellKey, savedLabor, keepOriginal, operationCost, parseNumber, pricingError,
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
const common = computed(() => commonCosts(props.draft.form, props.draft.materials));
const issue = computed(() => props.readonly ? "" : pricingError(props.draft, common.value));
const original = computed(() => keepOriginal(props.draft));
const tooling = computed(() => toolingAmount(props.draft));
const required = computed(() => props.draft.line.additional_items?.some(f => f.item_code === "tooling" && f.is_requested));
const lines = computed(() => props.draft.breakdown.map((row, tier) => {
  const line = { draft: props.draft, tier };
  return { row, tier, cells: props.headers.map(([key, label]) => {
    const spec = cellKey(line, key);
    return { key, label, edit: spec && { line, spec } };
  }) };
}));
const directPrice = computed(() => !props.draft.line.manual_cost && props.draft.line.unit_price != null &&
  props.draft.breakdown.every(row => Object.values(row.costs).every(n => n == null)) &&
  !props.draft.materials?.length && common.value.material == null);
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
// 输入期间保留小数点和末尾零，切换单元格后再按列精度显示。
const vAmount: ObjectDirective<HTMLInputElement, string> = {
  mounted(el, { value }) { el.value = value; },
  updated(el, { value, oldValue }) {
    const editing = el === document.activeElement;
    const sameNumber = el.value !== "" && value !== "" && Number(el.value) === Number(value);
    if (!editing || (value !== oldValue && !sameNumber)) el.value = value;
  }
};
function change(event: Event, edit: Edit) {
  const input = event.target as HTMLInputElement;
  try {
    const raw = input.value;
    const value = raw === "" ? undefined : parseNumber(raw.startsWith(".") ? "0" + raw : raw, edit.spec);
    writeCell(edit.line, edit.spec.field, value);
  } catch (e) {
    input.value = display(edit);
    input.select();
    ElMessage.warning((e as Error).message);
  }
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
    <tr v-for="{ row, tier, cells } in lines" :key="row.quantity" :class="{ secondary: tier }">
      <td v-for="{ key, label, edit } in cells" :key="key" :data-key="key"
        :class="[key + '-col', { total: key === 'price', quantity: key === 'quantity' }]">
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
        <template v-else-if="key === 'weight'">{{ tier ? "" : (common.weight ?? "—") }}</template>
        <template v-else-if="key === 'material'">{{ displayedMaterial(draft.line, row.quantity, common, readonly || original) }}</template>
        <template v-else-if="key === 'processing'">{{ readonly && draft.line.manual_cost && !("mode" in draft.line.manual_cost)
          ? savedLabor(draft, tier)?.toFixed(2) ?? "—" : operationCost(row, draft.fields, common.surface) }}</template>
        <template v-else-if="key === 'amount'">{{ total(tier, true) }}</template>
        <button type="button" class="price-link" v-else-if="key === 'price'" :data-stored="original || directPrice" :title="readonly ? '查看单件价格明细' : issue || (original ? '保留历史单价' : directPrice ? '已存工程价，填写费用后重新计算' : '')">{{ total(tier) }}</button>
        <span v-else-if="readonly && edit">{{ display(edit) || (key === "surface" ? common.surface?.toFixed(2) : "") || "—" }}</span>
        <input v-else-if="edit" v-amount="display(edit)" class="cell" type="text" inputmode="decimal"
          autocomplete="off" :disabled="disabled"
          :aria-label="[draft.line.drawing_no, row.quantity + draft.line.unit_name, edit.spec.field === 'diameter_mm' ? '直径' : label].join(' ')"
          :placeholder="key === 'net' ? (requiresWeight(draft.line) ? '必填' : '可留空') :
            key === 'surface' ? common.surface?.toFixed(2) :
            key === 'tooling' ? (tier ? tooling?.toFixed(2) ?? '同主档' : required ? '必填' : '') :
            edit.spec.field === 'diameter_mm' ? '直径' : ''"
          @focus="($event.target as HTMLInputElement).select()"
          @blur="($event.target as HTMLInputElement).value = display(edit)"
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
  min-width: 78px;
  height: 32px;
  box-sizing: border-box;
  padding-inline: 6px;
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
@media (min-width: 2100px) {
  .cell { min-width: 58px; padding-inline: 3px; }
}
</style>
