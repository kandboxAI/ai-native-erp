<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import FeeCheckout from "../finance/FeeCheckout.vue";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { registerFeePayment } from "@plugins/edu/web/src/api/educationFee";

/** 需求 87：财务在学费单上登记缴费（线下/线上），仅 `ar_payment:manage` 可见入口。 */

defineOptions({ name: "FeePaymentDialog" });

const emit = defineEmits<{ (e: "done"): void }>();

const PAY_METHODS = [
  { label: "微信", value: "wechat" },
  { label: "支付宝", value: "alipay" },
  { label: "银行转账", value: "bank_transfer" },
  { label: "现金", value: "cash" },
  { label: "刷卡", value: "pos" }
];

const visible = ref(false);
const checkout = ref<InstanceType<typeof FeeCheckout>>();
const submitting = ref(false);
const bill = ref<Record<string, any>>({});
const form = reactive({
  amount: 0,
  pay_method_code: "wechat",
  paid_at: "",
  channel_trade_no: "",
  payer_name: "",
  auto_allocate: true
});

const outstanding = computed(() =>
  Number(bill.value.outstanding_amount ?? 0)
);
const afterAmount = computed(() =>
  Math.max(0, outstanding.value - Number(form.amount || 0))
);

function reset() {
  Object.assign(form, {
    amount: Number(outstanding.value.toFixed(2)),
    pay_method_code: "wechat",
    paid_at: dayjs().format("YYYY-MM-DD HH:mm:ss"),
    channel_trade_no: "",
    payer_name: "",
    auto_allocate: true
  });
}

async function open(row: Record<string, any>) {
  if (row.student_id) { await checkout.value?.open(row, false, String(row.id)); return; }
  bill.value = { ...row };
  reset();
  visible.value = true;
}

async function submit() {
  if (!bill.value.student_id && !bill.value.id) {
    message("该账单无法登记缴费", { type: "warning" });
    return;
  }
  const amount = Number(form.amount);
  if (!(amount > 0)) {
    message("缴费金额必须大于 0", { type: "warning" });
    return;
  }
  if (amount > outstanding.value) {
    message(`缴费金额不能超过未收金额 ${outstanding.value.toFixed(2)}`, {
      type: "warning"
    });
    return;
  }
  submitting.value = true;
  try {
    await registerFeePayment({
      student_id: bill.value.student_id
        ? String(bill.value.student_id)
        : undefined,
      bill_id: bill.value.student_id ? undefined : String(bill.value.id),
      amount,
      pay_method_code: form.pay_method_code,
      paid_at: form.paid_at ? dayjs(form.paid_at).toISOString() : null,
      payer_name: form.payer_name || null,
      channel_trade_no: form.channel_trade_no || null,
      auto_allocate: form.auto_allocate
    });
    message("缴费登记成功", { type: "success" });
    visible.value = false;
    emit("done");
  } catch (error) {
    message(getHttpErrorMessage(error, "缴费登记失败"), { type: "error" });
  } finally {
    submitting.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <FeeCheckout ref="checkout" @done="emit('done')" />
  <el-dialog v-model="visible" title="登记缴费" width="520px" append-to-body>
    <el-descriptions :column="2" border size="small" class="mb-4">
      <el-descriptions-item label="账单号">{{
        bill.name || "-"
      }}</el-descriptions-item>
      <el-descriptions-item :label="bill.student_id ? '学生' : '申请人'">{{
        bill.student_name || "-"
      }}</el-descriptions-item>
      <el-descriptions-item label="班级">{{
        bill.class_name || "-"
      }}</el-descriptions-item>
      <el-descriptions-item label="学期">{{
        bill.term_name || "-"
      }}</el-descriptions-item>
      <el-descriptions-item label="应收">{{
        Number(bill.grand_total ?? 0).toFixed(2)
      }}</el-descriptions-item>
      <el-descriptions-item label="未收">
        <span class="text-[var(--el-color-danger)]">
          {{ outstanding.toFixed(2) }}
        </span>
      </el-descriptions-item>
    </el-descriptions>

    <el-form label-width="110px">
      <el-form-item label="缴费金额" required>
        <el-input-number
          v-model="form.amount"
          :min="0.01"
          :max="outstanding"
          :precision="2"
          :step="100"
          class="w-full"
        />
      </el-form-item>
      <el-form-item label="缴费方式" required>
        <el-select v-model="form.pay_method_code" class="w-full">
          <el-option
            v-for="item in PAY_METHODS"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="到账时间">
        <el-date-picker
          v-model="form.paid_at"
          type="datetime"
          value-format="YYYY-MM-DD HH:mm:ss"
          class="w-full"
        />
      </el-form-item>
      <el-form-item label="流水号">
        <el-input
          v-model="form.channel_trade_no"
          placeholder="第三方交易号，用于防重复入账（可空）"
        />
      </el-form-item>
      <el-form-item label="付款人">
        <el-input v-model="form.payer_name" placeholder="如家长代付（可空）" />
      </el-form-item>
      <el-alert
        v-if="form.amount > 0 && form.auto_allocate"
        type="info"
        :closable="false"
        show-icon
        :title="`登记后该账单未收金额约为 ${afterAmount.toFixed(2)}`"
      />
    </el-form>

    <template #footer>
      <el-button data-action="neutral" @click="visible = false">取消</el-button>
      <el-button data-action="primary" type="primary" :loading="submitting" @click="submit">
        确认登记
      </el-button>
    </template>
  </el-dialog>
</template>
