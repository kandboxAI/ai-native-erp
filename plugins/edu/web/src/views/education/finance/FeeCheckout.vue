<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import dayjs from "dayjs";
import {
  feeStudent,
  checkoutFees,
} from "@plugins/edu/web/src/api/educationFeeManagement";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";

const props = defineProps<{ canReviewCollections?: boolean }>();
const emit = defineEmits<{ done: []; reviewCollections: [batchId?: string] }>();
const visible = ref(false),
  busy = ref(false),
  loading = ref(false);
const error = ref("");
const student = ref<any>({});
const lines = ref<any[]>([]);
const form = reactive({
  amount: 0,
  prepaid_amount: 0,
  pay_method_code: "wechat",
  channel_trade_no: "",
  payer_name: "",
  paid_at: new Date().toISOString(),
});
const prepayOnly = ref(false);
const retainSurplus = ref(false);
const requestId = ref("");
const total = computed(
  () =>
    Math.round(
      lines.value.reduce((s, l) => s + Number(l.selected || 0), 0) * 100,
    ) / 100,
);
const remaining = computed(
  () =>
    Math.round(
      (Number(form.amount || 0) +
        Number(form.prepaid_amount || 0) -
        total.value) *
        100,
    ) / 100,
);
let opening = 0;
async function open(row: any, prepay = false, billId?: string) {
  const version = ++opening;
  visible.value = true;
  loading.value = true;
  error.value = "";
  lines.value = [];
  prepayOnly.value = prepay;
  student.value = {};
  retainSurplus.value = false;
  requestId.value = crypto.randomUUID();
  Object.assign(form, {
    amount: 0,
    prepaid_amount: 0,
    pay_method_code: "wechat",
    channel_trade_no: "",
    payer_name: "",
    paid_at: new Date().toISOString(),
  });
  try {
    const { data } = await feeStudent(row.student_id || row.id);
    if (version !== opening) return;
    student.value = data;
    lines.value = data.lines
      .filter(
        (l: any) =>
          Number(l.outstanding_amount) > 0 && (!billId || l.bill_id === billId),
      )
      .map((l: any) => ({
        ...l,
        is_selected:
          !prepay &&
          Number(l.outstanding_amount) > Number(l.deferred_amount || 0),
        selected: prepay
          ? 0
          : Math.max(
              0,
              Number(l.outstanding_amount) - Number(l.deferred_amount),
            ),
      }));
    form.amount = total.value;
  } catch (e) {
    if (version === opening)
      error.value = getHttpErrorMessage(e, "费用加载失败");
  } finally {
    if (version === opening) loading.value = false;
  }
}
function usePrepaid() {
  const target =
    total.value > 0
      ? total.value
      : lines.value.reduce(
          (sum, row) => sum + Number(row.outstanding_amount),
          0,
        );
  form.prepaid_amount = Math.min(
    target,
    Number(student.value.summary?.prepaid_amount || 0),
  );
  if (total.value > 0)
    form.amount = Math.max(
      0,
      Math.round((total.value - form.prepaid_amount) * 100) / 100,
    );
}
function full() {
  lines.value.forEach((l) => {
    l.is_selected = true;
    l.selected = Number(l.outstanding_amount);
  });
  form.prepaid_amount = Math.min(Number(form.prepaid_amount), total.value);
  form.amount = Math.max(
    0,
    Math.round((total.value - form.prepaid_amount) * 100) / 100,
  );
}
function allocateReceived() {
  let available = Math.round(
    (Number(form.amount || 0) + Number(form.prepaid_amount || 0)) * 100,
  );
  for (const row of lines.value) {
    const due = Math.max(
      0,
      Math.round(
        (Number(row.outstanding_amount) - Number(row.deferred_amount || 0)) *
          100,
      ),
    );
    const amount = Math.min(available, due);
    row.selected = amount / 100;
    row.is_selected = amount > 0;
    available -= amount;
  }
}
function clearAllocation() {
  lines.value.forEach((row) => {
    row.is_selected = false;
    row.selected = 0;
  });
}
function toggleLine(row: any, checked: boolean) {
  row.is_selected = checked;
  const normal = Math.max(
    0,
    Number(row.outstanding_amount) - Number(row.deferred_amount || 0),
  );
  row.selected = checked ? normal || Number(row.outstanding_amount) : 0;
}
const displayEnd = (value: string) =>
  value ? dayjs(value).subtract(1, "day").format("YYYY-MM-DD") : "—";
async function submit() {
  if (prepayOnly.value && Number(form.amount) <= 0)
    return message("请填写本次预收金额", { type: "warning" });
  if (!prepayOnly.value && Number(form.prepaid_amount) > total.value)
    return message("预收抵扣不能超过本次缴费金额，请重新分配", {
      type: "warning",
    });
  if (remaining.value < 0 || (prepayOnly.value && form.prepaid_amount > 0))
    return message("请核对分配金额", { type: "warning" });
  if (!prepayOnly.value && total.value <= 0)
    return message("请选择缴费项目；仅预收请使用登记预收款", {
      type: "warning",
    });
  if (!prepayOnly.value && remaining.value > 0 && !retainSurplus.value)
    return message("请核对新收金额，或明确将剩余款项留为预收", {
      type: "warning",
    });
  busy.value = true;
  try {
    await checkoutFees({
      ...form,
      student_id: student.value.student_id,
      request_id: requestId.value,
      is_surplus_retained: prepayOnly.value || retainSurplus.value,
      channel_trade_no: form.channel_trade_no || null,
      payer_name: form.payer_name || null,
      items: prepayOnly.value
        ? []
        : lines.value
            .filter((l) => l.selected > 0)
            .map((l) => ({ bill_line_id: l.id, amount: l.selected })),
    });
    message("登记成功", { type: "success" });
    visible.value = false;
    emit("done");
  } catch (e) {
    message(getHttpErrorMessage(e, "登记失败，请核对后重试"), {
      type: "error",
    });
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="prepayOnly ? '登记预收款' : '登记缴费'"
    width="min(1100px,96vw)"
    :close-on-click-modal="!busy"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    append-to-body
  >
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <div v-loading="loading" class="checkout-body">
      <div class="student-bar">
        <div>
          <strong>{{ student.student_name || "—" }}</strong
          ><span>学号 {{ student.student_no || "—" }}</span>
        </div>
        <el-tag type="info" effect="plain"
          >可用预收 ¥{{
            Number(student.summary?.prepaid_amount || 0).toFixed(2)
          }}</el-tag
        >
      </div>
      <el-alert
        v-if="Number(student.pending_collection?.amount) > 0"
        type="warning"
        :closable="false"
        class="pending-collection"
        ><template #title
          >班主任已登记待核实 ¥{{
            Number(student.pending_collection.amount).toFixed(2)
          }}，请先核对，避免重复收款。</template
        ><el-button
          v-if="props.canReviewCollections"
          link
          type="primary"
          @click="
            visible = false;
            emit(
              'reviewCollections',
              student.pending_collection.batch_ids?.length === 1
                ? student.pending_collection.batch_ids[0]
                : undefined,
            );
          "
          >查看代收登记</el-button
        ></el-alert
      >
      <el-form
        label-position="top"
        :disabled="busy || loading || !!error"
        class="receipt-form"
      >
        <el-form-item
          :label="prepayOnly ? '本次预收金额（元）' : '本次实际收款（元）'"
          required
          ><el-input-number
            v-model="form.amount"
            :min="0"
            :precision="2"
            :controls="false"
        /></el-form-item>
        <el-form-item v-if="!prepayOnly" label="使用预收余额（元）"
          ><div class="prepaid-control">
            <el-input-number
              v-model="form.prepaid_amount"
              :min="0"
              :max="Number(student.summary?.prepaid_amount || 0)"
              :precision="2"
              :controls="false"
            /><el-button
              v-if="Number(student.summary?.prepaid_amount) > 0"
              @click="usePrepaid"
              >优先用预收</el-button
            >
          </div></el-form-item
        >
      </el-form>
      <template v-if="!prepayOnly">
        <div class="allocation-toolbar">
          <h3>本次缴费项目</h3>
          <div>
            <el-button :disabled="busy || loading" @click="allocateReceived"
              >按收款金额分配</el-button
            ><el-button :disabled="busy || loading" @click="full"
              >全部缴清（含缓缴）</el-button
            ><el-button
              :disabled="busy || loading"
              text
              @click="clearAllocation"
              >清空</el-button
            >
          </div>
        </div>
        <el-table :data="lines" max-height="330" stripe>
          <el-table-column label="缴费" width="58"
            ><template #default="{ row }"
              ><el-checkbox
                :model-value="row.is_selected"
                :disabled="busy || loading"
                @change="
                  (checked) => toggleLine(row, Boolean(checked))
                " /></template
          ></el-table-column>
          <el-table-column label="收费项目" min-width="170"
            ><template #default="{ row }"
              ><strong>{{ row.item_name }}</strong>
              <div class="secondary">
                {{ row.period_start }} 至
                {{ displayEnd(row.period_end) }}
              </div></template
            ></el-table-column
          >
          <el-table-column
            prop="bill_no"
            label="账单号"
            min-width="165"
            show-overflow-tooltip
          />
          <el-table-column label="未收（元）" width="110" align="right"
            ><template #default="{ row }">{{
              Number(row.outstanding_amount).toFixed(2)
            }}</template></el-table-column
          >
          <el-table-column label="其中缓缴" width="110" align="right"
            ><template #default="{ row }"
              ><el-tag
                v-if="Number(row.deferred_amount) > 0"
                type="warning"
                size="small"
                >{{ Number(row.deferred_amount).toFixed(2) }}</el-tag
              ><span v-else>—</span></template
            ></el-table-column
          >
          <el-table-column label="本次缴纳（元）" width="160" fixed="right"
            ><template #default="{ row }"
              ><el-input-number
                v-model="row.selected"
                :min="0"
                :max="Number(row.outstanding_amount)"
                :precision="2"
                :controls="false"
                :disabled="busy || loading || !row.is_selected"
                style="width: 135px" /></template
          ></el-table-column>
          <template #empty
            ><el-empty description="暂无待缴费用" :image-size="60"
          /></template>
        </el-table>
        <div class="allocation-summary">
          <div>
            <span>缴纳费用</span><strong>¥{{ total.toFixed(2) }}</strong>
          </div>
          <div>
            <span>预收抵扣</span
            ><strong>¥{{ Number(form.prepaid_amount || 0).toFixed(2) }}</strong>
          </div>
          <div :class="{ invalid: remaining < 0 }">
            <span>{{
              remaining < 0
                ? "收款不足"
                : Number(form.prepaid_amount) > total
                  ? "待分配金额"
                  : "剩余留存预收"
            }}</span
            ><strong>¥{{ Math.abs(remaining).toFixed(2) }}</strong>
          </div>
        </div>
        <el-alert
          v-if="remaining < 0"
          type="error"
          :closable="false"
          title="收款不足，请调整缴费分配或实际收款金额。"
        />
        <el-checkbox
          v-if="remaining > 0 && Number(form.prepaid_amount) <= total"
          v-model="retainSurplus"
          :disabled="busy"
          >确认将多收的
          {{ remaining.toFixed(2) }} 元存入学生预收余额</el-checkbox
        >
      </template>
      <el-form
        label-position="top"
        :disabled="busy || loading || !!error"
        class="receipt-form payment-form"
      >
        <el-form-item label="收款方式" required
          ><el-select v-model="form.pay_method_code"
            ><el-option
              v-for="m in [
                { value: 'wechat', label: '微信' },
                { value: 'alipay', label: '支付宝' },
                { value: 'bank_transfer', label: '银行转账' },
                { value: 'cash', label: '现金' },
                { value: 'pos', label: '刷卡' },
              ]"
              :key="m.value"
              v-bind="m" /></el-select
        ></el-form-item>
        <el-form-item label="到账时间" required
          ><el-date-picker
            v-model="form.paid_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
        /></el-form-item>
      </el-form>
      <el-collapse
        ><el-collapse-item title="补充收款信息" name="extra"
          ><el-form
            label-position="top"
            :disabled="busy || loading || !!error"
            class="receipt-form"
            ><el-form-item label="交易流水号"
              ><el-input
                v-model="form.channel_trade_no"
                maxlength="128" /></el-form-item
            ><el-form-item label="付款人"
              ><el-input
                v-model="form.payer_name"
                maxlength="128" /></el-form-item></el-form></el-collapse-item
      ></el-collapse>
    </div>
    <template #footer
      ><div class="checkout-footer">
        <span v-if="!loading && !error"
          >{{ prepayOnly ? "存入预收余额" : "本次实际收款" }}
          <strong>¥{{ Number(form.amount || 0).toFixed(2) }}</strong></span
        >
        <div>
          <el-button :disabled="busy" @click="visible = false">取消</el-button
          ><el-button
            type="primary"
            :loading="busy"
            :disabled="
              loading ||
              !!error ||
              remaining < 0 ||
              (prepayOnly && Number(form.amount) <= 0)
            "
            @click="submit"
            >{{ prepayOnly ? "确认预收" : "确认缴费" }}</el-button
          >
        </div>
      </div></template
    >
  </el-dialog>
</template>
<style scoped>
.student-bar,
.student-bar > div,
.allocation-toolbar,
.checkout-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.student-bar {
  margin-bottom: 22px;
}
.student-bar strong {
  font-size: 18px;
}
.student-bar span,
.secondary {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.receipt-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.receipt-form :deep(.el-input-number),
.receipt-form :deep(.el-select),
.receipt-form :deep(.el-date-editor) {
  width: 100%;
}
.prepaid-control {
  display: flex;
  gap: 8px;
  width: 100%;
}
.prepaid-control :deep(.el-input-number) {
  flex: 1;
  min-width: 0;
}
h3 {
  margin: 0;
  font-size: 15px;
}
.allocation-toolbar {
  margin: 4px 0 14px;
}
.allocation-toolbar .el-button {
  margin-left: 0;
}
.allocation-toolbar > div {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.allocation-summary {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 16px 0;
  padding: 16px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}
.allocation-summary > div {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.allocation-summary span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.allocation-summary strong {
  font-size: 19px;
}
.invalid strong {
  color: var(--el-color-danger);
}
.payment-form {
  margin-top: 20px;
}
.checkout-footer > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.checkout-footer strong {
  font-size: 20px;
  color: var(--el-text-color-primary);
  margin-left: 8px;
}
.secondary {
  font-weight: 400;
  line-height: 1.8;
}
@media (max-width: 650px) {
  .receipt-form {
    grid-template-columns: 1fr;
  }
  .allocation-summary {
    grid-template-columns: 1fr;
  }
}
</style>
