<script setup lang="ts">
import ProcessCostGrid from "./ProcessCostGrid.vue";
import CostDrawingPreview from "./CostDrawingPreview.vue";
import { computed, ref, watch } from "vue";
import { request, type ManualCost, type QuoteLine } from "./api";

import ManualMaterial from "./ManualMaterial.vue";
import {
  costInputs,
  commonCosts,
  materialLines,
  hasLegacyPricing,
  hasTimedSnapshot,
  processRows,
  costForm,
  manualChanges,
  type MaterialOption,
} from "./manualCost";
import { ElMessage } from "element-plus";
const library = ref<MaterialOption[]>([]);
const loadingLibrary = ref(false);
const props = defineProps<{
  quoteId: string;
  line: QuoteLine;
  currency: string;
  editable: boolean;
  disabled: boolean;
}>();
const emit = defineEmits<{ apply: [changes: Partial<QuoteLine>] }>();
const visible = ref(false);
const material = ref("");
const weight = ref<number | null>(null);
const form = ref<Partial<ManualCost>>({});
const common = computed(() => commonCosts(form.value, materialLines(props.line.manual_cost, processRows(props.line))));
const result = ref<{
  blank_kg: string;
  material: string;
  processing: string;
  unit_price: string;
}>();
const error = ref("");
const retry = ref(0);

function open() {
  const line = props.line;
  material.value = line.quoted_material || line.customer_material;
  weight.value = line.weight_kg;
  form.value = costForm(line);
  visible.value = true;
  library.value = [];
  const current = library.value;
  if (!props.editable) return;
  loadingLibrary.value = true;
  request<MaterialOption[]>("/" + props.quoteId + "/manual-materials")
    .then((items) => {
      if (library.value === current) library.value = items;
    })
    .catch((e) => ElMessage.warning(e.message))
    .finally(() => (loadingLibrary.value = false));
}
const inputs = computed(() => costInputs(form.value));

watch(
  [visible, inputs, retry],
  ([show, data], _, onCleanup) => {
    result.value = undefined;
    error.value = "";
    if (!show || !data) return;
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const value = await request<NonNullable<typeof result.value>>(
          "/manual-cost/preview",
          "post",
          data,
        );
        if (current) result.value = value;
      } catch (e) {
        if (current)
          error.value = e instanceof Error ? e.message : "核价失败，请重试";
      }
    }, 250);
    onCleanup(() => {
      current = false;
      clearTimeout(timer);
    });
  },
  { flush: "sync" },
);

function apply() {
  if (
    !props.editable ||
    props.disabled ||
    !result.value ||
    !inputs.value ||
    !material.value.trim()
  )
    return;
  const amount = Number(result.value.unit_price);
  emit("apply", {
    ...manualChanges(props.line, inputs.value, material.value, amount),
    weight_kg: weight.value ?? null,
  });
  visible.value = false;
}
</script>

<template>
  <el-button link type="primary" :disabled="disabled" @click="open">
    {{
      line.manual_cost
        ? editable
          ? "编辑人工核价"
          : "查看人工核价"
        : "人工核价"
    }}
  </el-button>
  <el-dialog
    v-model="visible"
    append-to-body
    destroy-on-close
    width="min(1400px, 94vw)"
    :close-on-click-modal="false"
    :title="'人工核价 · ' + line.drawing_no"
  >
    <template v-if="line.manual_cost && 'mode' in line.manual_cost">
      <p>报价采用材料　{{ line.quoted_material }}　·　单件净重 {{ line.weight_kg ?? "—" }} kg</p>
      <p v-if="form.surface_area_mm2">单件计费面积 {{ form.surface_area_mm2 }} mm²
        <template v-if="form.surface_rate_per_m2 != null"> · {{ form.surface_rate_per_m2 }} {{ currency }}/m² · 自动表面处理费 {{ common.surface?.toFixed(2) }} {{ currency }}/件，各档手填优先</template>
      </p>
      <p v-if="hasTimedSnapshot(line)">历史单价含原工时费，原记录为 {{ form.minutes }} 分钟/件，{{ form.hourly_rate }} {{ currency }}/小时。</p>
      <ProcessCostGrid :fields="line.manual_cost.fields_snapshot" :use-stored-prices="hasLegacyPricing(line)" :line="line" :form="form" :common="common" :tooling="Number(line.manual_cost.tooling_amount || 0)" :rows="processRows(line)" :currency="currency" :unit="line.unit_name" readonly />
    </template>
    <div v-else class="manual-workspace">
      <CostDrawingPreview :line="line" :quote-id="quoteId" />
      <div>
        <el-form
          label-position="top"
          :disabled="!editable || disabled"
          class="cost-grid"
        >
          <el-form-item label="报价采用材料" required
            ><ManualMaterial
              v-model="material"
              :loading="loadingLibrary"
              :library="library"
              :form="form"
              :currency="currency"
              :quote-id="quoteId"
              :disabled="!editable || disabled"
          /></el-form-item>
          <el-form-item label="毛坯类型">
            <el-radio-group v-model="form.shape"
              ><el-radio-button value="block">方料</el-radio-button
              ><el-radio-button value="round"
                >圆棒</el-radio-button
              ></el-radio-group
            >
          </el-form-item>
          <el-form-item label="毛坯长度 (mm)" required
            ><el-input-number
              v-model="form.length_mm"
              :precision="3"
              :min="0"
              :max="1000000"
              :controls="false"
          /></el-form-item>
          <template v-if="form.shape === 'block'">
            <el-form-item label="毛坯宽度 (mm)" required
              ><el-input-number
                v-model="form.width_mm"
                :precision="3"
                :min="0"
                :max="1000000"
                :controls="false"
            /></el-form-item>
            <el-form-item label="毛坯高度 (mm)" required
              ><el-input-number
                v-model="form.height_mm"
                :precision="3"
                :min="0"
                :max="1000000"
                :controls="false"
            /></el-form-item>
          </template>
          <el-form-item v-else label="毛坯直径 (mm)" required
            ><el-input-number
              v-model="form.diameter_mm"
              :precision="3"
              :min="0"
              :max="1000000"
              :controls="false"
          /></el-form-item>
          <el-form-item label="材料密度 (g/cm³)" required
            ><el-input-number
              v-model="form.density"
              :precision="6"
              :min="0"
              :max="100"
              :controls="false"
              placeholder="例如铝合金 2.7"
          /></el-form-item>
          <el-form-item :label="'材料单价 (' + currency + '/kg)'" required
            ><el-input-number
              v-model="form.price_per_kg"
              :precision="2"
              :min="0"
              :max="100000000"
              :controls="false"
          /></el-form-item>
          <el-form-item label="单件净重 (kg)"
            ><el-input-number
              v-model="weight"
              :precision="6"
              :min="0"
              :max="1000000"
              :controls="false"
              placeholder="提交前必填，按成品填写"
          /></el-form-item>
          <p v-if="hasTimedSnapshot(line)">历史记录为 {{ form.minutes }} 分钟/件，{{ form.hourly_rate }} {{ currency }}/小时。</p>
        </el-form>
        <div class="cost-summary" aria-live="polite">
          <template v-if="result">
            <div>单件毛坯重 {{ result.blank_kg }} kg</div>
            材料费 {{ result.material }} + 加工费 {{ result.processing }} =
            <strong
              >工程原价 {{ result.unit_price }}
              {{ currency }}/件（未税）</strong
            >
          </template>
          <template v-else-if="error"
            >{{ error }}
            <el-button link type="primary" @click="retry++"
              >重试</el-button
            ></template
          >
          <template v-else>{{
            inputs
              ? "正在计算…"
              : "历史核价参数不完整。"
          }}</template>
        </div>
        <p v-if="editable">
          应用后请保存报价进度或提交初审。仅补齐空白数量档，已有档位单价请单独核对。工序在生产工单中配置。
        </p>
        <el-alert
          v-if="line.adopted_cnc_quote_id || line.historical_route_line_id"
          type="warning"
          :closable="false"
          title="应用人工核价将取消当前采用的工艺路线。"
        />
      </div>
    </div>
    <template #footer>
      <div class="erp-form-actions">
        <el-button
          v-if="editable && line.manual_cost && !line.tooling_in_unit_price"
          link
          :disabled="disabled"
          @click="
            emit('apply', { manual_cost: null });
            visible = false;
          "
          >保留价格，改为直接填价</el-button
        >
        <el-button @click="visible = false">{{
          editable ? "取消" : "关闭"
        }}</el-button>
        <el-button
          v-if="editable"
          type="primary"
          :disabled="disabled || !result || !material.trim()"
          @click="apply"
          >应用核价</el-button
        >
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.manual-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}
.manual-workspace > div {
  min-width: 0;
}
@media (max-width: 900px) {
  .manual-workspace {
    grid-template-columns: minmax(0, 1fr);
  }
}
.cost-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(250px, 100%), 1fr));
  column-gap: 20px;
}
.cost-grid .el-input-number {
  width: 100%;
}
.cost-summary {
  padding: 12px;
  background: var(--el-fill-color-light);
  line-height: 1.8;
}
.cost-summary strong {
  color: var(--el-color-primary);
}
p {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  margin-top: 10px;
}
</style>
