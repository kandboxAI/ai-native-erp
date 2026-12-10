<script setup lang="ts">
import { computed, ref } from "vue";
import dayjs from "dayjs";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  completeRefund,
  voidRefund,
} from "@plugins/edu/web/src/api/educationFee";

const emit = defineEmits<{ (e: "done"): void }>();
const visible = ref(false),
  busy = ref(false);
const kind = ref("paymentRecord"),
  action = ref("view");
const record = ref<Record<string, any>>({});
const isRefund = computed(() => kind.value === "refundRecord");
const fmt = (v: unknown) => Number(v || 0).toFixed(2);
const payMethods: Record<string, string> = {
  wechat: "微信",
  alipay: "支付宝",
  bank_transfer: "银行转账",
  cash: "现金",
  pos: "刷卡",
};
const time = (v: string) => (v ? dayjs(v).format("YYYY-MM-DD HH:mm") : "—");
const title = computed(() =>
  action.value === "complete"
    ? "确认已退款"
    : action.value === "void"
      ? "作废退费申请"
      : isRefund.value
        ? "退费详情"
        : "收款详情",
);
const canAct = computed(
  () =>
    isRefund.value &&
    hasPerms("ar_refund:manage") &&
    ["pending_approval", "approved"].includes(record.value.status_code),
);
function open(row: Record<string, any>, entity: string, mode = "view") {
  record.value = { ...row };
  kind.value = entity;
  action.value = mode;
  visible.value = true;
}
async function submit() {
  if (
    !canAct.value ||
    busy.value ||
    !["complete", "void"].includes(action.value)
  )
    return;
  busy.value = true;
  try {
    await (action.value === "complete" ? completeRefund : voidRefund)(
      String(record.value.id),
    );
    message(action.value === "complete" ? "已确认退款完成" : "退费申请已作废", {
      type: "success",
    });
    visible.value = false;
    emit("done");
  } catch (error) {
    message(getHttpErrorMessage(error, "退费处理失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="min(720px, 94vw)"
    append-to-body
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    :show-close="!busy"
  >
    <div class="record-identity">
      <div>
        <strong>{{
          record.student_name || record.account_no || "收费账户"
        }}</strong
        ><span>{{ record.student_no || record.account_no || "—" }}</span>
      </div>
      <el-tag
        :type="
          record.status_code === 'refunded'
            ? 'success'
            : record.status_code === 'rejected'
              ? 'info'
              : 'warning'
        "
        v-if="isRefund"
        >{{ record.status }}</el-tag
      >
    </div>
    <div class="record-amounts">
      <div>
        <span>{{ isRefund ? "退费金额" : "收款金额" }}（元）</span
        ><strong>{{ fmt(record.amount) }}</strong>
      </div>
      <div v-if="!isRefund">
        <span>未分配余额（元）</span
        ><strong>{{ fmt(record.unallocated_amount) }}</strong>
      </div>
      <div v-else>
        <span>退费后</span
        ><b>{{
          !record.bill_line_id
            ? "退还预收余额"
            : record.is_receivable_reduced
              ? "不再缴纳 · 减少应收"
              : "仍需缴纳 · 转回未收"
        }}</b>
      </div>
    </div>
    <el-descriptions :column="2" border>
      <el-descriptions-item
        :label="isRefund ? '退费单号' : '收款单号'"
        :span="2"
        >{{
          record.refund_no || record.payment_no || record.name || "—"
        }}</el-descriptions-item
      >
      <el-descriptions-item v-if="isRefund" label="原收款单号" :span="2">{{
        record.payment_no || "—"
      }}</el-descriptions-item>
      <el-descriptions-item label="收费户号">{{
        record.account_no || "—"
      }}</el-descriptions-item>
      <el-descriptions-item :label="isRefund ? '退款方式' : '收款方式'">{{
        isRefund
          ? record.refund_method_label
          : payMethods[record.mode] || record.mode || "—"
      }}</el-descriptions-item>
      <el-descriptions-item v-if="!isRefund" label="收款渠道" :span="2">{{
        record.pay_channel_label || "—"
      }}</el-descriptions-item>
      <el-descriptions-item
        :label="isRefund ? '申请时间' : '到账时间'"
        :span="2"
        >{{
          time(isRefund ? record.created_at : record.payment_date)
        }}</el-descriptions-item
      >
      <el-descriptions-item v-if="isRefund" label="退款时间" :span="2">{{
        time(record.refunded_at)
      }}</el-descriptions-item>
      <el-descriptions-item v-else label="交易流水号" :span="2">{{
        record.reference || "—"
      }}</el-descriptions-item>
      <el-descriptions-item v-if="isRefund" label="退费原因" :span="2"
        ><div class="record-reason">
          {{ record.reason || "—" }}
        </div></el-descriptions-item
      >
    </el-descriptions>
    <el-alert
      v-if="action === 'complete'"
      title="请确认款项已实际退还，再确认完成。"
      type="warning"
      :closable="false"
      show-icon
      class="mt-4"
    />
    <el-alert
      v-if="action === 'void'"
      title="作废后取消本次退费申请，释放占用的可退金额。"
      type="warning"
      :closable="false"
      show-icon
      class="mt-4"
    />
    <template #footer
      ><el-button :disabled="busy" @click="visible = false">{{
        action === "view" ? "关闭" : "取消"
      }}</el-button
      ><el-button
        v-if="action !== 'view' && canAct"
        :data-action="action === 'complete' ? 'success' : 'danger'"
        :type="action === 'complete' ? 'primary' : 'danger'"
        :loading="busy"
        @click="submit"
        >{{ action === "complete" ? "确认已退款" : "确认作废" }}</el-button
      ></template
    >
  </el-dialog>
</template>

<style scoped>
.record-identity {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}
.record-identity strong {
  font-size: 18px;
}
.record-identity span {
  margin-left: 12px;
  color: var(--el-text-color-secondary);
}
.record-amounts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  padding: 20px;
  margin-bottom: 20px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.record-amounts span,
.record-amounts strong,
.record-amounts b {
  display: block;
}
.record-amounts span {
  color: var(--el-text-color-secondary);
  margin-bottom: 8px;
}
.record-amounts strong {
  font-size: 26px;
  font-variant-numeric: tabular-nums;
}
.record-reason {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
