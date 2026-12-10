<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { getPaymentRefundSources } from "@plugins/edu/web/src/api/educationFee";
import { refundFeeBatch } from "@plugins/edu/web/src/api/educationFeeManagement";
import { hasPerms } from "@/utils/auth";

/** 对当前原收款逐项退费，整批提交；预收余额单独退还。 */

defineOptions({ name: "RefundDialog" });

const emit = defineEmits<{ (e: "done"): void }>();

const REFUND_METHODS = [
  { label: "原路退回", value: "original" },
  { label: "微信", value: "wechat" },
  { label: "支付宝", value: "alipay" },
  { label: "银行转账", value: "bank_transfer" },
  { label: "现金", value: "cash" },
  { label: "刷卡", value: "pos" },
];

const visible = ref(false);
const submitting = ref(false);
const payment = ref<Record<string, any>>({});
const sources = ref<any[]>([]);
const loading = ref(false);
const refundKind = ref("fees");
const requestId = ref("");
let requestVersion = 0;
const form = reactive({ refund_method_code: "original", reason: "" });
const availableSources = computed(() =>
  sources.value.filter((row) =>
    refundKind.value === "fees" ? !!row.bill_line_id : !row.bill_line_id,
  ),
);
const selected = computed(() =>
  availableSources.value.filter((row) => row.checked),
);
const pickedTotal = computed(
  () =>
    selected.value.reduce(
      (sum, row) => sum + Math.round(Number(row.amount || 0) * 100),
      0,
    ) / 100,
);
const canSubmit = computed(() => !loading.value && selected.value.length > 0);
function toggleSource(row: any, checked: boolean) {
  if (submitting.value) return;
  row.checked = checked;
  row.amount = checked ? Number(row.refundable_amount) : 0;
  if (!checked) row.is_receivable_reduced = false;
}
function changeKind() {
  for (const row of sources.value) {
    row.checked = false;
    row.amount = 0;
    row.is_receivable_reduced = false;
  }
}
async function open(row: Record<string, any>) {
  if (submitting.value) return;
  const version = ++requestVersion;
  payment.value = { ...row };
  sources.value = [];
  Object.assign(form, { refund_method_code: "original", reason: "" });
  requestId.value = crypto.randomUUID();
  visible.value = true;
  loading.value = true;
  try {
    const { data } = await getPaymentRefundSources(String(row.id));
    if (version !== requestVersion) return;
    sources.value = data.items.map((source) => ({
      ...source,
      checked: false,
      amount: 0,
      is_receivable_reduced: false,
    }));
    refundKind.value = sources.value.some((source) => source.bill_line_id)
      ? "fees"
      : "prepaid";
  } catch (e) {
    if (version !== requestVersion) return;
    message(getHttpErrorMessage(e, "可退费用加载失败"), { type: "error" });
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}
async function submit() {
  if (submitting.value || !canSubmit.value) return;
  if (!payment.value.student_id)
    return message("该收款未关联学生，请先核对收费账户", { type: "warning" });
  if (!form.reason.trim())
    return message("请填写退费原因", { type: "warning" });
  if (
    selected.value.some(
      (row) =>
        !Number.isFinite(row.amount) ||
        row.amount <= 0 ||
        row.amount > Number(row.refundable_amount),
    )
  )
    return message("请逐项填写可退范围内的金额", { type: "warning" });
  submitting.value = true;
  try {
    await refundFeeBatch({
      student_id: payment.value.student_id,
      payment_id: payment.value.id,
      request_id: requestId.value,
      refund_method_code:
        form.refund_method_code === "original" ? null : form.refund_method_code,
      reason: form.reason,
      items: selected.value.map((row) => ({
        bill_line_id: row.bill_line_id || null,
        amount: row.amount,
        is_receivable_reduced: !!row.bill_line_id && row.is_receivable_reduced,
      })),
    });
    message("退费申请已登记，实际退款后请到退费记录确认", { type: "success" });
    visible.value = false;
    emit("done");
  } catch (error) {
    message(getHttpErrorMessage(error, "退费申请失败"), { type: "error" });
  } finally {
    submitting.value = false;
  }
}
defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    title="登记退费申请"
    width="min(1100px, 96vw)"
    append-to-body
    :close-on-click-modal="!submitting"
    :close-on-press-escape="!submitting"
    :show-close="!submitting"
  >
    <div class="finance-dialog-identity">
      <strong>{{ payment.student_name || "收费账户" }}</strong
      ><span>{{ payment.student_no || payment.account_no }}</span
      ><span>{{ payment.payment_no || payment.name }}</span>
    </div>
    <div v-loading="loading">
      <div class="finance-dialog-totals">
        <div>
          <span>原收款金额（元）</span
          ><strong>{{ Number(payment.amount || 0).toFixed(2) }}</strong>
        </div>
        <div>
          <span>本次退费合计（元）</span
          ><strong>{{ pickedTotal.toFixed(2) }}</strong>
        </div>
        <div>
          <span>已选项目</span><strong>{{ selected.length }} 项</strong>
        </div>
      </div>
      <el-radio-group
        v-model="refundKind"
        :disabled="submitting || loading"
        @change="changeKind"
        ><el-radio-button value="fees">退还已缴费用</el-radio-button
        ><el-radio-button value="prepaid"
          >退还预收余额</el-radio-button
        ></el-radio-group
      >
      <el-table :data="availableSources" max-height="360" class="mt-4">
        <el-table-column width="60" label="选择"
          ><template #default="{ row }"
            ><el-checkbox
              :model-value="row.checked"
              :disabled="submitting"
              @change="(value) => toggleSource(row, !!value)" /></template
        ></el-table-column>
        <el-table-column prop="item_name" label="收费项目" min-width="150" />
        <el-table-column label="账单号" min-width="180" show-overflow-tooltip
          ><template #default="{ row }">{{
            row.bill_no || "预收余额"
          }}</template></el-table-column
        >
        <el-table-column label="可退金额（元）" width="140" align="right"
          ><template #default="{ row }">{{
            Number(row.refundable_amount || 0).toFixed(2)
          }}</template></el-table-column
        >
        <el-table-column label="本次退费（元）" width="180"
          ><template #default="{ row }"
            ><el-input-number
              v-model="row.amount"
              :min="0"
              :max="Number(row.refundable_amount)"
              :precision="2"
              controls-position="right"
              :disabled="submitting || !row.checked"
              style="width: 100%" /></template
        ></el-table-column>
        <el-table-column v-if="refundKind === 'fees'" label="退费后" width="230"
          ><template #default="{ row }"
            ><el-select
              v-model="row.is_receivable_reduced"
              :disabled="submitting || !row.checked"
              ><el-option
                :value="false"
                label="仍需缴纳（转回未收）" /><el-option
                :value="true"
                label="不再缴纳（减少应收）"
                :disabled="
                  !hasPerms('ar_adjustment:manage')
                " /></el-select></template
        ></el-table-column>
        <template #empty
          ><el-empty description="本笔收款暂无可退金额" :image-size="60"
        /></template>
      </el-table>
      <el-form
        label-position="top"
        :disabled="loading || submitting"
        class="finance-dialog-form"
      >
        <el-form-item label="退款方式"
          ><el-select v-model="form.refund_method_code"
            ><el-option
              v-for="item in REFUND_METHODS"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="退费原因" required
          ><el-input
            v-model="form.reason"
            type="textarea"
            :rows="3"
            maxlength="1000"
            show-word-limit
            placeholder="填写本次退费原因"
        /></el-form-item>
      </el-form>
    </div>
    <template #footer
      ><el-button :disabled="submitting" @click="visible = false"
        >取消</el-button
      ><el-button
        data-action="primary"
        type="primary"
        :loading="submitting"
        :disabled="!canSubmit"
        @click="submit"
        >登记退费申请</el-button
      ></template
    >
  </el-dialog>
</template>
<style scoped src="./feeRecordDialogs.css"></style>
