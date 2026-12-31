<script setup lang="ts">
import { nextTick, ref } from "vue";
import type { AdditionalMaterial, ProcessCostRow } from "./api";
import { purchaseCents, purchaseTotalCents, type MaterialOption } from "./manualCost";

const props = defineProps<{
  items: AdditionalMaterial[];
  rows: ProcessCostRow[];
  cols: number;
  currency: string;
  unit: string;
  library?: MaterialOption[];
  disabled?: boolean;
  readonly?: boolean;
}>();
defineEmits<{ activate: [] }>();
const panel = ref<HTMLElement>();
function search(query: string, done: (options: MaterialOption[]) => void) {
  const key = query.trim().toLowerCase();
  done((props.library ?? []).filter(m =>
    [m.name, ...m.aliases, m.condition].some(v => v.toLowerCase().includes(key))));
}
const collapsed = ref(false);
async function add() {
  if (props.disabled || props.readonly || props.items.length >= 100) return;
  collapsed.value = false;
  props.items.push({
    name: "", unit_name: "个", usage: 1,
    tier_prices: props.rows.slice(1).map(({ quantity }) => ({ quantity })),
  });
  await nextTick();
  const names = panel.value?.querySelectorAll<HTMLInputElement>(".part-name input");
  names?.[names.length - 1]?.focus();
}
function subtotal(cents?: number) {
  return cents == null ? "—" : (cents / 100).toFixed(2);
}
defineExpose({ add });
</script>

<template>
  <tbody ref="panel" class="parts" @focusin="$emit('activate')" @click="$emit('activate')" @copy.stop>
    <tr v-if="items.length">
      <td :colspan="cols">
        <div class="part-panel">
          <div class="part-heading">
            <el-button link @click="collapsed = !collapsed">{{ collapsed ? "展开" : "收起" }} {{ items.length }} 项附加材料</el-button>
            <template v-if="!collapsed">
              <span>单件合计（{{ currency }}）</span>
              <strong v-for="row in rows" :key="row.quantity">
                {{ row.quantity }} {{ unit }}档　{{ subtotal(purchaseTotalCents(items, row.quantity)) }}
              </strong>
              <span v-if="!readonly">分档价留空沿用默认价，填 0 免收</span>
            </template>
          </div>
          <div v-for="(item, i) in (collapsed ? [] : items)" :key="i" class="part">
            <b>{{ i + 1 }}</b>
            <label>材料名称 / 型号
              <span v-if="readonly">{{ item.name }}</span>
              <el-autocomplete v-else v-model="item.name" class="part-name" value-key="name"
                :fetch-suggestions="search" :disabled="disabled" :maxlength="128" :debounce="100"
                placeholder="搜索材料库或直接输入" aria-label="附加材料名称" />
            </label>
            <label>单件用量
              <span v-if="readonly">{{ item.usage }}</span>
              <el-input-number v-else v-model="item.usage" :min="0.001" :max="1000000" :precision="3"
                :controls="false" :disabled="disabled" aria-label="附加材料单件用量" />
            </label>
            <label>单位
              <span v-if="readonly">{{ item.unit_name }}</span>
              <el-input v-else v-model="item.unit_name" class="part-unit" :maxlength="16"
                :disabled="disabled" aria-label="附加材料单位" />
            </label>
            <label>默认采购单价
              <span v-if="readonly">{{ item.unit_price?.toFixed(2) }}</span>
              <el-input-number v-else v-model="item.unit_price" :min="0" :max="1e8" :precision="2"
                :controls="false" :disabled="disabled" placeholder="必填" aria-label="默认采购单价" />
            </label>
            <label v-for="p in item.tier_prices" :key="p.quantity">{{ p.quantity }} {{ unit }}采购单价
              <span v-if="readonly">{{ (p.unit_price ?? item.unit_price)?.toFixed(2) }}</span>
              <el-input-number v-else v-model="p.unit_price" :min="0" :max="1e8" :precision="2"
                :controls="false" :disabled="disabled" :placeholder="item.unit_price?.toFixed(2) ?? '同默认价'"
                :aria-label="p.quantity + unit + '采购单价'" />
            </label>
            <div class="part-summary">
              <span v-for="row in rows" :key="row.quantity">
                {{ row.quantity }} {{ unit }} · 共需 {{ Number(((item.usage || 0) * row.quantity).toFixed(6)) }}{{ item.unit_name }}
                · <strong>{{ subtotal(purchaseCents(item, row.quantity)) }} / {{ unit }}</strong>
              </span>
            </div>
            <el-button v-if="!readonly" type="danger" link :disabled="disabled"
              @click="items.splice(i, 1)">移除</el-button>
          </div>
        </div>
      </td>
    </tr>
  </tbody>
</template>

<style scoped>
.parts td { padding: 0; border-bottom: 1px solid var(--el-border-color); background: var(--el-fill-color-extra-light); }
.part-panel { position: sticky; left: 0; width: 100cqw; box-sizing: border-box; padding: 5px 12px; text-align: left; font-size: 12px; white-space: normal; }
.part-heading, .part { display: flex; align-items: center; gap: 8px 14px; flex-wrap: wrap; color: var(--el-text-color-secondary); }
.part { padding: 8px 0; border-top: 1px solid var(--el-border-color-lighter); margin-top: 4px; }
.part label, .part-summary { display: grid; gap: 4px; overflow-wrap: anywhere; }
.part label span { color: var(--el-text-color-primary); }
.part-summary { color: var(--el-text-color-regular); font-variant-numeric: tabular-nums; }
.part-heading strong, .part-summary strong { color: var(--el-color-primary); }
.part .part-name { width: 224px; }
.part .part-unit { width: 68px; }
.part-panel .part .el-input-number { width: 106px; }
</style>
