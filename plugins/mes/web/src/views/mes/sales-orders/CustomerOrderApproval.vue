<script setup lang="ts">
import { DocumentChecked } from "@element-plus/icons-vue";
import type { CustomerOrder } from "./api";

defineProps<{
  order?: CustomerOrder;
  orderNo?: string;
  customerName?: string;
  busy: boolean;
  unavailableReason: string;
}>();

const open = defineModel<boolean>({ required: true });
const autoGenerate = defineModel<boolean>("autoGenerate", { required: true });
const emit = defineEmits<{ approve: [] }>();
</script>

<template>
  <el-dialog
    v-model="open"
    class="mes-customer-order-approval"
    title="客户订单终审"
    width="min(780px, calc(100vw - 32px))"
    align-center
    :show-close="!busy"
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
  >
    <template #header="{ titleId, titleClass }">
      <div class="approval-heading">
        <span class="approval-icon" aria-hidden="true">
          <el-icon><DocumentChecked /></el-icon>
        </span>
        <div class="approval-heading-text">
          <h2 :id="titleId" :class="titleClass">客户订单终审</h2>
          <p v-if="orderNo || customerName" class="approval-order">
            <span v-if="orderNo">{{ orderNo }}</span>
            <span v-if="orderNo && customerName" aria-hidden="true">·</span>
            <span v-if="customerName">{{ customerName }}</span>
          </p>
        </div>
      </div>
    </template>

    <p class="approval-reminder">请核对客户、货品、数量、成交单价和承诺交期。</p>
    <template v-if="order">
      <el-table :data="order.lines" max-height="240" size="small" border>
        <el-table-column label="图号 / 货品" min-width="180">
          <template #default="{ row }">
            <strong>{{ row.drawing_no_snapshot }}</strong>
            <span v-if="row.drawing_revision_snapshot"> · {{ row.drawing_revision_snapshot }}</span>
            <div>{{ row.description_snapshot }}</div>
          </template>
        </el-table-column>
        <el-table-column label="数量" min-width="110" align="right">
          <template #default="{ row }">{{ row.quantity }} {{ row.unit_name_snapshot }}</template>
        </el-table-column>
        <el-table-column prop="unit_price" :label="`成交单价（${order.currency}）`" min-width="145" align="right" />
        <el-table-column prop="due_date" label="承诺交期" width="112" />
      </el-table>
      <div class="approval-summary">
        <span>货品金额 {{ order.goods_amount }}</span>
        <span>项目金额 {{ order.additional_amount }}</span>
        <span>折扣 {{ order.discount_amount }}</span>
        <strong>订单金额 {{ order.amount }} {{ order.currency }}</strong>
      </div>
    </template>
    <div class="approval-field">
      <p class="approval-label">生产安排</p>
      <el-radio-group
        v-model="autoGenerate"
        aria-label="生产安排"
        :disabled="busy"
        class="approval-options"
      >
        <el-radio
          :value="true"
          :disabled="!!unavailableReason"
          class="approval-option"
        >
          <span class="approval-option-title">整单自动生成工单</span>
          <span class="approval-option-description">
            {{ unavailableReason || "终审通过后按待安排数量生成工单，交由工程复核。" }}
          </span>
        </el-radio>
        <el-radio :value="false" class="approval-option">
          <span class="approval-option-title">终审后手动安排</span>
          <span class="approval-option-description">
            适用于分批生产，或需要手动选择货品和生产方式的订单。
          </span>
        </el-radio>
      </el-radio-group>
    </div>

    <template #footer>
      <div class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <el-button :disabled="busy" @click="open = false">取消</el-button>
          <el-button
            type="primary"
            :loading="busy"
            :disabled="autoGenerate && !!unavailableReason"
            @click="emit('approve')"
          >终审通过</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.mes-customer-order-approval.el-dialog) {
  --el-dialog-padding-primary: 0;
  --el-dialog-border-radius: 16px;
  --approval-inline-space: clamp(18px, 5vw, 28px);
  max-height: calc(100dvh - 32px);
  overflow: auto;
  border-radius: var(--el-dialog-border-radius);
  box-shadow: 0 20px 64px rgb(15 23 42 / 22%);
}

:global(.mes-customer-order-approval > .el-dialog__header) {
  padding: 24px 56px 0 var(--approval-inline-space);
  margin: 0;
}

:global(.mes-customer-order-approval > .el-dialog__body) {
  padding: 16px var(--approval-inline-space) 0;
}

:global(.mes-customer-order-approval > .el-dialog__footer) {
  padding: 0;
}

:global(.mes-customer-order-approval .el-dialog__headerbtn) {
  top: 12px;
  right: 12px;
  width: 36px;
  height: 36px;
}

.approval-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  justify-content: flex-end;
  margin: 12px 0 20px;
  font-variant-numeric: tabular-nums;
}

.approval-heading {
  display: flex;
  gap: 12px;
  align-items: center;
}

.approval-icon {
  display: grid;
  flex: 0 0 44px;
  height: 44px;
  place-items: center;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 12px;
  font-size: 22px;
}

.approval-heading-text {
  min-width: 0;
}

.approval-heading h2 {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 20px;
  font-weight: 650;
  line-height: 1.35;
}

.approval-order {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 7px;
  margin: 5px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}

.approval-reminder {
  margin: 0;
  color: var(--el-text-color-regular);
  font-size: 14px;
  line-height: 1.65;
}

.approval-field {
  margin-top: 20px;
}

.approval-label {
  margin: 0 0 8px;
  color: var(--el-text-color-primary);
  font-size: 13px;
  font-weight: 600;
}

.approval-options {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}

.approval-option.el-radio {
  box-sizing: border-box;
  align-items: flex-start;
  width: 100%;
  height: auto;
  min-width: 0;
  padding: 13px 14px;
  margin: 0;
  white-space: normal;
  border: 1px solid var(--el-border-color);
  border-radius: 10px;
  transition: border-color 150ms ease, background-color 150ms ease;
}

.approval-option:not(.is-disabled, .is-checked):hover {
  border-color: var(--el-color-primary-light-5);
  background: var(--el-fill-color-lighter);
}

.approval-option.is-checked {
  border-color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.approval-option:has(:deep(.el-radio__original:focus-visible)) {
  outline: 2px solid var(--el-color-primary-light-5);
  outline-offset: 2px;
}

.approval-option.is-disabled:not(.is-checked) {
  background: var(--el-fill-color-lighter);
}

.approval-option :deep(.el-radio__input) {
  margin-top: 3px;
}

.approval-option :deep(.el-radio__label) {
  min-width: 0;
  padding-left: 11px;
}

.approval-option-title,
.approval-option-description {
  display: block;
  line-height: 1.5;
}

.approval-option-title {
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}

.approval-option.is-checked .approval-option-title {
  color: var(--el-color-primary);
}

.approval-option.is-disabled:not(.is-checked) .approval-option-title {
  color: var(--el-text-color-secondary);
}

.approval-option-description {
  margin-top: 4px;
  color: var(--el-text-color-regular);
  font-size: 13px;
}

.erp-form-actions {
  padding: 14px var(--approval-inline-space);
  background: var(--el-fill-color-lighter);
  border-top: 1px solid var(--el-border-color-lighter);
}

.erp-form-actions .el-button {
  min-width: 74px;
  height: 36px;
  padding-inline: 14px;
}

@media (prefers-reduced-motion: reduce) {
  .approval-option.el-radio {
    transition: none;
  }
}
</style>
