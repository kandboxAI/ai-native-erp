<script setup lang="ts">
import { computed } from "vue";
import ActionButton from "@/components/ActionButton/index.vue";
import type { QuotationAdjustments } from "./api";

const props = defineProps<{
  currency: string;
  editable: boolean;
  busy: boolean;
}>();
const adjustments = defineModel<QuotationAdjustments>({ required: true });

const discountTotal = computed(() => {
  const discount = adjustments.value.discount;
  if (!discount) return "—";
  if (!props.editable && discount.amount != null) return discount.amount;
  const { quantity, unit_price } = discount;
  if (quantity == null || unit_price == null || !Number.isFinite(quantity) || !Number.isFinite(unit_price)) return "—";
  const quantityThousandths = BigInt(Math.round(quantity * 1000));
  const unitPriceCents = BigInt(Math.round(unit_price * 100));
  const totalCents = (quantityThousandths * unitPriceCents + 500n) / 1000n;
  return `${totalCents / 100n}.${String(totalCents % 100n).padStart(2, "0")}`;
});
</script>

<template>
  <section class="quotation-adjustment-panel" aria-label="折扣">
    <header class="adjustment-heading">
      <h3>折扣</h3>
      <ActionButton
        v-if="editable && !adjustments.discount"
        intent="create"
        size="small"
        :disabled="busy"
        @click="adjustments.discount = { quantity: null, unit_price: null }"
      >
        添加折扣
      </ActionButton>
    </header>
    <el-form
      v-if="editable && adjustments.discount"
      class="discount-fields"
      label-position="top"
      :disabled="busy"
      @submit.prevent
    >
      <el-form-item label="折扣数量" required>
        <el-input-number v-model="adjustments.discount.quantity" :min="0.001" :max="1000000" :precision="3" :controls="false" />
      </el-form-item>
      <el-form-item :label="`折扣单价（${currency}）`" required>
        <el-input-number v-model="adjustments.discount.unit_price" :min="0" :max="100000000" :precision="2" :controls="false" />
      </el-form-item>
      <el-form-item :label="`折扣总额（${currency}）`">
        <output>{{ discountTotal }}</output>
      </el-form-item>
      <el-form-item>
        <el-button link type="danger" @click="adjustments.discount = null">移除折扣</el-button>
      </el-form-item>
    </el-form>
    <dl v-else-if="adjustments.discount" class="discount-fields discount-values">
      <div>
        <dt>折扣数量</dt>
        <dd>{{ adjustments.discount.quantity }}</dd>
      </div>
      <div>
        <dt>折扣单价（{{ currency }}）</dt>
        <dd>{{ adjustments.discount.unit_price?.toFixed(2) ?? '—' }}</dd>
      </div>
      <div>
        <dt>折扣总额（{{ currency }}）</dt>
        <dd>{{ discountTotal }}</dd>
      </div>
    </dl>
    <p v-else class="discount-empty">暂无折扣</p>
  </section>
</template>

<style scoped>
.adjustment-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
}

.adjustment-heading h3 {
  margin: 0;
}

.discount-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 24px;
  align-items: flex-end;
}

.discount-fields .el-form-item,
.discount-values,
.discount-empty {
  margin: 0;
}

.discount-values,
.discount-empty {
  font-size: var(--el-font-size-base);
}

.discount-values dt,
.discount-empty {
  color: var(--el-text-color-secondary);
}

.discount-values dd {
  margin: 4px 0 0;
}
</style>
