<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import type { QuoteLine } from "./api";
import { savedCostRow, type CostDraft } from "./costSheet";
import CostDrawingWindow from "./CostDrawingWindow.vue";
import ProcessCostGrid from "./ProcessCostGrid.vue";

const props = defineProps<{
  quoteId: string;
  currency: string;
  lines: QuoteLine[];
  disabled: boolean;
}>();
const visible = ref(false);
const continuous = ref(false);
const search = ref("");
const selectedId = ref("");
const hidden = ref<string[]>([]);
const widths = ref<Record<string, number>>({});
const sheet = ref<InstanceType<typeof ProcessCostGrid>>();
const drawing = ref<InstanceType<typeof CostDrawingWindow>>();
// 仅读取当前询价有权查看的已存记录，避免触发可编辑工作台的自动保存和建议回填。
const rows = computed(() => visible.value ? props.lines.filter(line => line.manual_cost).map(savedCostRow) : []);
const filtered = computed(() => {
  const key = search.value.trim().toLowerCase();
  return rows.value.filter(row => row.line.drawing_no.toLowerCase().includes(key));
});
const index = computed(() => Math.max(0, filtered.value.findIndex(row => row.line.id === selectedId.value)));
const current = computed(() => filtered.value[index.value]);
const fields = computed(() => rows.value.find(row => row.fields)?.fields);
const fees = computed(() => current.value?.line.additional_items?.filter(item =>
  item.is_requested && !(item.item_code === "tooling" && current.value?.line.tooling_in_unit_price)
));
function open(id?: string) {
  if (props.disabled) return;
  search.value = "";
  selectedId.value = id ?? props.lines[0]?.id ?? "";
  visible.value = true;
}
function select(row?: CostDraft) {
  if (row) selectedId.value = row.line.id;
}
function preview(row: CostDraft) {
  select(row);
  drawing.value?.open(!continuous.value);
}
function reveal() {
  nextTick(() => sheet.value?.revealCurrent());
}
watch([continuous, search], reveal);
watch(visible, value => { if (!value) drawing.value?.close(); });
defineExpose({ open });
</script>

<template>
  <el-button :disabled="disabled" type="primary" plain @click="open()">查看人工核价（{{ lines.length }}）</el-button>
  <el-dialog v-model="visible" fullscreen append-to-body destroy-on-close class="saved-cost-desk"
    aria-label="人工核价工作台（只读）" @opened="reveal">
    <template #header>
      <div class="tools">
        <strong>人工核价工作台</strong>
        <el-tag type="info">只读</el-tag>
        <el-radio-group v-model="continuous" size="small" aria-label="查看模式">
          <el-radio-button :value="false">单项报价</el-radio-button>
          <el-radio-button :value="true">Excel 连续报价</el-radio-button>
        </el-radio-group>
        <el-input v-model="search" clearable placeholder="搜索图号" style="width: 220px" />
        <span>共 {{ filtered.length }} 项</span>
      </div>
    </template>
    <template v-if="current">
      <div class="tools">
        <el-select v-if="!continuous" :model-value="current.line.id" aria-label="选择货品"
          style="width: min(400px, 85vw)" @change="selectedId = $event">
          <el-option v-for="{ line } in filtered" :key="line.id" :value="line.id"
            :label="[line.drawing_no, line.drawing_revision, line.description].filter(Boolean).join(' · ')" />
        </el-select>
        <el-button link type="primary" @click="preview(current)">{{ current.line.drawing_no }} · 预览图纸 ↗</el-button>
        <span>点击单件价格查看明细，金额以保存的工程原价为准。</span>
      </div>
      <div class="summary">
        <strong>{{ current.line.description }}</strong>
        <span v-if="current.line.customer_material">客户材料　{{ current.line.customer_material }}</span>
        <span v-if="current.line.surface_treatment">表面处理　{{ current.line.surface_treatment }}</span>
        <span v-if="current.line.heat_treatment">热处理　{{ current.line.heat_treatment }}</span>
        <span v-if="current.line.note">客户备注　{{ current.line.note }}</span>
        <span v-if="current.form.length_mm">{{ current.form.shape === 'round' ? '圆棒（宽列为直径）' : '方料' }}</span>
        <span v-if="current.form.surface_area_mm2">计费面积 {{ current.form.surface_area_mm2 }} mm² · {{ current.form.surface_rate_per_m2 ?? '—' }} {{ currency }}/m²</span>
        <span v-if="current.form.minutes != null">历史工时 {{ current.form.minutes }} 分钟/件 · {{ current.form.hourly_rate }} {{ currency }}/小时</span>
        <span v-for="item in fees" :key="item.item_code">{{ item.item_name_snapshot || (item.item_code === 'tooling' ? '模具费' : item.item_code) }}（另计） {{ item.engineering_amount?.toFixed(2) ?? '—' }} {{ currency }}</span>
      </div>
      <ProcessCostGrid ref="sheet" readonly :line="current.line" :rows="current.breakdown"
        :drafts="continuous ? filtered : [current]" :fields="fields" :form="current.form"
        :currency="currency" :unit="current.line.unit_name" :tooling="current.tooling"
        v-model:hidden="hidden" v-model:widths="widths" @activate="select" @preview="preview" />
      <div v-if="current.line.engineering_note" class="summary">工程内部说明　{{ current.line.engineering_note }}</div>
    </template>
    <el-empty v-else description="没有匹配的货品" />
    <CostDrawingWindow ref="drawing" :quote-id="quoteId" :line="current?.line" />
    <template #footer>
      <div class="erp-form-actions">
        <span v-if="current">{{ index + 1 }} / {{ filtered.length }}</span>
        <el-button :disabled="!index" @click="select(filtered[index - 1]); reveal()">上一项</el-button>
        <el-button :disabled="index + 1 >= filtered.length" @click="select(filtered[index + 1]); reveal()">下一项</el-button>
        <el-button type="primary" @click="visible = false">关闭</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.saved-cost-desk.el-dialog) { display: flex; flex-direction: column; }
:global(.saved-cost-desk > .el-dialog__body) { display: flex; flex-direction: column; min-height: 0; flex: 1; overflow: auto; }
.tools, .summary { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 18px; }
.summary { margin-top: 10px; padding: 10px 14px; background: var(--el-fill-color-light); overflow-wrap: anywhere; max-height: 16vh; overflow: auto; flex-shrink: 0; }
.tools span, .summary { font-size: 13px; color: var(--el-text-color-regular); }
</style>
