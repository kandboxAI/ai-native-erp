<script setup lang="ts">
import { computed, reactive, watch } from "vue";
import type { NewQuoteProcessInput } from "../api";

const props = defineProps<{
  source: string;
  suggestedName?: string;
  saving: boolean;
  error?: string;
}>();
const visible = defineModel<boolean>({ default: false });
const emit = defineEmits<{ confirm: [input: NewQuoteProcessInput] }>();

function initial() {
  return {
    record_no: "",
    record_name: props.suggestedName || "",
    description: "",
    execution_kind_code: "" as NewQuoteProcessInput["execution_kind_code"] | "",
    is_quality_required: false,
    unit_hours: undefined as number | undefined,
    hourly_rate: undefined as number | undefined,
    rate: undefined as number | undefined,
    minimum_unit: 0,
    price_unit_code: "kg" as "kg" | "m2",
    weight_basis_code: "stock" as "stock" | "net",
  };
}
const form = reactive(initial());
const isExternal = computed(() => form.execution_kind_code === "external");
const ready = computed(() =>
  form.record_no.trim() && form.record_name.trim() && form.execution_kind_code && !props.saving,
);

watch(visible, open => {
  if (open) Object.assign(form, initial());
});
function submit() {
  if (!ready.value || !form.execution_kind_code) return;
  const pricing: NewQuoteProcessInput["pricing"] = isExternal.value
    ? {
        mode: "external",
        price_unit_code: form.price_unit_code,
        rate: form.rate,
        minimum_unit: form.minimum_unit ?? 0,
        weight_basis_code: form.weight_basis_code,
      }
    : { mode: "hourly", hourly_rate: form.hourly_rate, unit_hours: form.unit_hours };
  emit("confirm", {
    record_no: form.record_no.trim(),
    record_name: form.record_name.trim(),
    description: form.description.trim(),
    execution_kind_code: form.execution_kind_code,
    is_quality_required: form.is_quality_required,
    pricing,
  });
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="新增工艺档案并绑定"
    width="min(630px, 94vw)"
    append-to-body
    :show-close="!saving"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
  >
    <p v-if="source" class="review-source">当前加工要求 · {{ source }}</p>
    <el-form label-position="top" :disabled="saving" @submit.prevent="submit">
      <div class="process-fields">
        <el-form-item label="工艺编号" required>
          <el-input v-model="form.record_no" maxlength="64" />
        </el-form-item>
        <el-form-item label="工艺名称" required>
          <el-input v-model="form.record_name" maxlength="120" placeholder="填写可复用的工艺名称" />
        </el-form-item>
        <el-form-item label="执行类别" required>
          <el-select v-model="form.execution_kind_code" placeholder="请选择">
            <el-option value="machine" label="机器加工（自制）" />
            <el-option value="manual" label="人工操作（自制）" />
            <el-option value="inspection" label="人工检验（自制）" />
            <el-option value="machine_inspection" label="设备检验（自制）" />
            <el-option value="external" label="委外" />
          </el-select>
        </el-form-item>
        <el-form-item label="质量放行">
          <el-checkbox v-model="form.is_quality_required">工序报工后需检验</el-checkbox>
        </el-form-item>
      </div>
      <el-form-item label="通用工艺说明">
        <el-input v-model="form.description" type="textarea" :rows="2" maxlength="4000" />
      </el-form-item>
      <h4>报价规则</h4>
      <div v-if="isExternal" class="process-fields">
        <el-form-item label="计价单位">
          <el-select v-model="form.price_unit_code" @change="form.rate = undefined">
            <el-option value="kg" label="元 / kg" />
            <el-option value="m2" label="元 / m²" />
          </el-select>
        </el-form-item>
        <el-form-item label="委外单价">
          <el-input-number v-model="form.rate" :min="0" :max="100000000" :controls="false" />
        </el-form-item>
        <el-form-item v-if="form.price_unit_code === 'kg'" label="计费重量">
          <el-select v-model="form.weight_basis_code">
            <el-option value="stock" label="毛坯重量" />
            <el-option value="net" label="零件净重" />
          </el-select>
        </el-form-item>
        <el-form-item label="单件最低费用（元）">
          <el-input-number v-model="form.minimum_unit" :min="0" :max="100000000" :controls="false" />
        </el-form-item>
      </div>
      <div v-else class="process-fields">
        <el-form-item label="小时费率（元 / 小时）">
          <el-input-number v-model="form.hourly_rate" :min="0.01" :max="100000000" :controls="false" />
        </el-form-item>
        <el-form-item label="参考工时（小时 / 件）">
          <el-input-number v-model="form.unit_hours" :min="0" :max="100000000" :controls="false" />
        </el-form-item>
      </div>
      <p class="binding-help">档案和规则保存到当前询价所属组织，并同时保存当前报价草稿。计价参数可留空，核价所需的缺项可稍后补齐。</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <div class="erp-form-actions">
        <el-button :disabled="saving" @click="visible = false">取消</el-button>
        <el-button type="primary" native-type="submit" :loading="saving" :disabled="!ready">
          保存并绑定
        </el-button>
      </div>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.process-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}
.process-fields .el-select,
.process-fields .el-input-number {
  width: 100%;
}
.review-source {
  margin-top: 0;
  overflow-wrap: anywhere;
  color: var(--el-text-color-regular);
}
.binding-help {
  color: var(--el-text-color-secondary);
}
@media (max-width: 540px) {
  .process-fields {
    grid-template-columns: 1fr;
  }
}
</style>
