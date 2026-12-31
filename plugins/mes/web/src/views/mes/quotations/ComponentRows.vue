<script setup lang="ts">
import { selectedStock } from "./stockPrice";
import { computed, nextTick, ref } from "vue";
import type { CostComponent, ProcessCostKey, ProcessCostRow } from "./api";
import { parameters, operationCost, type CostDraft, type Header, type SheetKey } from "./costSheet";
import { editStock, commonCosts, componentPrice, materialDefaults, structuredCloneComponents, tierAmount, type MaterialOption } from "./manualCost";
import { editNumber, vSheetValue, displayValue } from "./sheetValue";

const props = defineProps<{
  draft: CostDraft;
  priceHints?: WeakMap<CostComponent["parameters"], string>;
  headers: readonly Header[];
  library?: MaterialOption[];
  currency: string;
  readonly?: boolean;
  disabled?: boolean;
}>();
const emit = defineEmits<{ activate: [] }>();
const panel = ref<HTMLElement>();
const collapsed = ref(false);
const parts = computed(() => props.draft.components ?? []);
function selectMaterial(part: CostComponent, option: MaterialOption) {
  const chosen = selectedStock(option, part.parameters, props.library ?? []);
  part.material = chosen.name;
  Object.assign(part.parameters, materialDefaults(chosen, props.currency));
}
const shown = (key: string) => props.headers.some(h => h[0] === key);
const lines = computed(() => parts.value.map(part => ({
  part, common: commonCosts(part.parameters),
  tiers: part.rows.map(row => ({ row, price: componentPrice(part, row.quantity, props.draft.fields) }))
})));
async function add(source?: CostComponent) {
  if (parts.value.length >= 100 || props.disabled || props.readonly) return;
  const list = props.draft.components ??= [];
  const part: CostComponent = source ? structuredCloneComponents([source])[0] : {
    name: "", drawing_no: "", note: "", material: "",
    parameters: { shape: "block" }, rows: [{ quantity: props.draft.breakdown[0].quantity, costs: {} }]
  };
  // 复制旧分档组件时只取主档，新组件始终共用一行。
  part.rows = part.rows.slice(0, 1);
  list.push(part);
  collapsed.value = false;
  await nextTick();
  const input = panel.value?.querySelectorAll<HTMLInputElement>(".component-name");
  input?.[input.length - 1]?.focus();
}
function search(query: string, done: (options: MaterialOption[]) => void) {
  const key = query.trim().toLowerCase();
  done((props.library ?? []).filter(m => [m.name, ...m.aliases, m.condition].some(v => v.toLowerCase().includes(key))));
}
function toggleShape(c: CostComponent) {
  const p = c.parameters;
  p.shape = p.shape === "round" ? "block" : "round";
  delete p.diameter_mm;
  delete p.height_mm;
  delete p.width_mm;
}
function numeric(c: CostComponent, row: ProcessCostRow, key: SheetKey, tier: number) {
  if (key === "net") return tier ? undefined : {
    value: c.weight_kg, digits: 6, max: 1000000, kind: "weight", set: (v?: number) => c.weight_kg = v
  };
  const param = parameters.find(([id]) => id === key);
  if (param) {
    if (tier || (key === "height_mm" && c.parameters.shape === "round")) return;
    const id = key === "width_mm" && c.parameters.shape === "round" ? "diameter_mm" : param[0];
    const value = c.parameters[id];
    return { value, digits: param[2], max: param[3], kind: id,
      set: (v?: number) => editStock(c.parameters, id, v) };
  }
  if (["description","drawing","quantity","name","weight","material","processing","price","amount","engineering_note"].includes(key)) return;
  const id = key as ProcessCostKey;
  return { value: key === "tooling" ? row.tooling_amount : row.costs[id], digits: 2, max: 1e8, kind: "fee",
    set: (v?: number) => { if (key === "tooling") row.tooling_amount = v; else row.costs[id] = v; } };
}
function navigate(e: KeyboardEvent) {
  const el = e.target as HTMLInputElement;
  if (!el.matches("input.number") || !e.key.startsWith("Arrow") || e.isComposing) return;
  e.preventDefault();
  const cell = el.closest("td")!;
  const horizontal = ["ArrowLeft","ArrowRight"].includes(e.key);
  const step = ["ArrowUp","ArrowLeft"].includes(e.key) ? -1 : 1;
  const rows = Array.from(panel.value!.querySelectorAll<HTMLTableRowElement>("tr.component"));
  let i = rows.indexOf(cell.parentElement as HTMLTableRowElement), j = cell.cellIndex;
  while (true) {
    if (horizontal) j += step;
    else i += step;
    const next = rows[i]?.cells[j];
    if (!next) return;
    const input = next.querySelector<HTMLInputElement>("input.number:enabled");
    if (input) { input.focus(); return; }
  }
}
defineExpose({ add });
</script>

<template>
  <tbody ref="panel" class="parts components" @click="emit('activate')" @focusin="emit('activate')" @keydown="navigate" @copy.stop>
    <tr v-if="parts.length"><td :colspan="headers.length">
      <div class="bar">
        <el-button link @click="collapsed = !collapsed">{{ collapsed ? "展开" : "收起" }} {{ parts.length }} 个组件</el-button>
        <span>数量填每件成品的用量 · 各档共用组件费用，开模费按各档成品数量分摊 · 仅内部可见</span>
        <span v-if="!draft.material && draft.line.customer_material">成品沿用客户材料</span>
      </div>
    </td></tr>
    <template v-if="!collapsed">
      <template v-for="({part, common, tiers}, i) in lines" :key="i">
        <tr><td :colspan="headers.length">
          <div class="bar">
            <b>组件 {{ i + 1 }}</b>
            <span v-if="!readonly && priceHints?.get(part.parameters)">{{ priceHints.get(part.parameters) }}</span>
            <input v-if="!shown('description') && !readonly" v-model="part.name" class="component-name" placeholder="组件名称" maxlength="128" :disabled="disabled" />
            <span v-else-if="!shown('description')">{{ part.name }}</span>
            <label v-if="tiers.length > 1">历史分档 · 单件用量
              <span v-if="readonly">{{ part.usage }}</span>
              <input v-else v-sheet-value="part.usage" inputmode="decimal" aria-label="组件单件用量" :disabled="disabled"
                @input="editNumber($event, { digits: 3, max: 1000000 }, n => part.usage = n)" />
            </label>
            <el-button link type="primary" :disabled="readonly || disabled" @click="toggleShape(part)">
              {{ part.parameters.shape === "round" ? "圆棒（宽列填直径）" : "方料" }}
            </el-button>
            <span v-if="tiers.length === 1">组件总价按每件成品显示{{ tiers[0].price?.spread ? "（含主档分摊）" : "" }}</span>
            <span v-else>复制时仅取主档费用</span>
            <el-button v-if="!readonly" link type="primary" :disabled="disabled || parts.length >= 100" @click="add(part)">复制组件</el-button>
            <el-button v-if="!readonly" link type="danger" :disabled="disabled" @click="parts.splice(i, 1)">删除组件</el-button>
          </div>
        </td></tr>
        <tr v-for="({row, price}, tier) in tiers" :key="row.quantity" class="component">
          <td v-for="[key,label] in headers" :key="key"
            :class="[key + '-col', { quantity: key === 'quantity', total: key === 'price' }]">
            <template v-if="key === 'quantity'">
              <template v-if="tiers.length > 1">{{ row.quantity }}</template>
              <span v-else-if="readonly">{{ part.usage }}</span>
              <input v-else v-sheet-value="part.usage" class="number" inputmode="decimal" aria-label="组件单件用量"
                placeholder="用量" title="每件成品使用的组件数量" :disabled="disabled"
                @input="editNumber($event, { digits: 3, max: 1000000 }, n => part.usage = n)" />
            </template>
            <template v-else-if="key === 'description' && !tier">
              <span v-if="readonly">{{ part.name }}</span>
              <input v-else v-model="part.name" class="component-name" aria-label="组件名称" placeholder="组件名称" maxlength="128" :disabled="disabled" />
            </template>
            <template v-else-if="key === 'drawing' && !tier">
              <span v-if="readonly">{{ part.drawing_no }}</span>
              <input v-else v-model="part.drawing_no" placeholder="组件图号（选填）" maxlength="128" :disabled="disabled" />
            </template>
            <template v-else-if="key === 'name' && !tier">
              <span v-if="readonly">{{ part.material }}</span>
              <el-autocomplete v-else v-model="part.material" value-key="name" :fetch-suggestions="search" :debounce="100" size="small"
                placeholder="组件材料" @input="part.parameters.price_per_kg = part.parameters.cny_price_per_kg = part.parameters.density = undefined" :maxlength="128" :disabled="disabled"
                @select="m => selectMaterial(part, m as MaterialOption)" />
            </template>
            <template v-else-if="key === 'engineering_note' && !tier">
              <span v-if="readonly">{{ part.note }}</span>
              <input v-else v-model="part.note" placeholder="内部备注" maxlength="1000" :disabled="disabled" />
            </template>
            <template v-else-if="key === 'weight'">{{ tier ? "" : common.weight?.toFixed(3) ?? "—" }}</template>
            <template v-else-if="key === 'material'">{{ common.material?.toFixed(2) ?? "—" }}</template>
            <template v-else-if="key === 'processing'">{{ displayValue(operationCost(row, draft.fields), "fee") }}</template>
            <template v-else-if="key === 'price'">{{ price?.unit.toFixed(2) ?? "待填写" }}</template>
            <template v-else-if="key === 'amount'">{{ tiers.length === 1 ? price?.subtotal.toFixed(2) ?? "—" : tierAmount(price?.subtotal, row.quantity) }}</template>
            <template v-else>
              <template v-for="spec in [numeric(part,row,key,tier)]" :key="key">
                <span v-if="readonly && spec">{{ displayValue(spec.value, spec.kind) }}</span>
                <input v-else-if="spec" v-sheet-value:[spec.kind]="spec.value" class="number" inputmode="decimal"
                  :aria-label="'组件' + (i+1) + ' ' + (tiers.length > 1 ? row.quantity + '档 ' : '') + label" :title="String(spec.value ?? '')"
                  :placeholder="key === 'tooling' && tier ? '同主档' : ''" :disabled="disabled"
                  @input="editNumber($event, spec, spec.set)" />
              </template>
            </template>
          </td>
        </tr>
      </template>
    </template>
  </tbody>
</template>

<style scoped>
.components td { background: var(--el-fill-color-extra-light); border: solid var(--el-border-color); border-width: 0 1px 1px 0; padding: 0; }
.component td { text-align: right; overflow-wrap: anywhere; padding: 2px; }
.component td:first-child { border-left: 3px solid var(--el-color-primary-light-5); }
.bar { position: sticky; left: 0; width: 100cqw; box-sizing: border-box; padding: 4px 10px; display: flex; align-items: center; flex-wrap: wrap; gap: 6px 14px; color: var(--el-text-color-regular); }
.bar b, .bar strong { color: var(--el-color-primary); }
input { box-sizing: border-box; width: 100%; min-width: 0; height: 27px; padding: 2px; font: inherit; color: inherit; background: var(--el-bg-color); border: 1px solid var(--el-border-color); border-radius: 3px; }
.bar input { width: 80px; margin-left: 4px; }
.number { text-align: right; }
input:focus { outline: 1px solid var(--el-color-primary); }
</style>
