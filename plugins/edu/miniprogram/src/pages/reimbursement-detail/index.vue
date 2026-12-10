<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { bootstrapStore } from "@/store/app";
import { confirmAction, hasPermission } from "@/utils/permissions";
import {
  getClaim,
  claimAction,
  statuses,
  paymentStatuses,
  money,
  today,
  amountError,
  paymentRequestNo,
  type Claim,
  type Receipt,
} from "@plugins/edu/miniprogram/src/api/eduReimbursement";
bootstrapStore();
const id = ref(""),
  row = ref<Claim>(),
  error = ref(""),
  loading = ref(false),
  busy = ref(false),
  sheet = ref<"" | "review" | "payment">("");
const approve = ref(true),
  comment = ref("");
const payment = reactive({
  request_no: "",
  paid_date: today(),
  amount: "",
  remark: "",
});
const canPay = computed(
  () =>
    row.value?.status_code === "approved" &&
    Number(row.value.unpaid_amount) > 0 &&
    hasPermission("finance_reimbursement:pay"),
);
let sequence = 0;
function fail(e: unknown, fallback: string) {
  error.value = e instanceof Error ? e.message : fallback;
}
async function load() {
  if (!id.value) return;
  const req = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const data = await getClaim(id.value);
    if (req === sequence) row.value = data;
  } catch (e) {
    if (req === sequence) fail(e, "报销详情加载失败");
  } finally {
    if (req === sequence) loading.value = false;
  }
}
async function simple(action: "submit" | "withdraw") {
  if (busy.value) return;
  if (
    !(await confirmAction(
      action === "submit" ? "提交审批" : "撤回申请",
      action === "submit"
        ? "确认单据和报销金额无误后提交？"
        : "撤回后可修改并重新提交。",
    ))
  )
    return;
  busy.value = true;
  error.value = "";
  try {
    await claimAction(id.value, action);
    uni.showToast({
      title: action === "submit" ? "已提交审批" : "已撤回",
      icon: "success",
    });
    await load();
  } catch (e) {
    fail(e, "操作失败，请重试");
  } finally {
    busy.value = false;
  }
}
function edit() {
  uni.navigateTo({
    url: `/pages/reimbursement-form/index?id=${encodeURIComponent(id.value)}`,
  });
}
function startReview(value: boolean) {
  approve.value = value;
  comment.value = "";
  error.value = "";
  sheet.value = "review";
}
async function startPayment() {
  if (busy.value || loading.value) return;
  await load();
  if (error.value || !canPay.value) return;
  Object.assign(payment, {
    request_no: paymentRequestNo(),
    paid_date: today(),
    amount: String(row.value?.unpaid_amount || ""),
    remark: "",
  });
  error.value = "";
  sheet.value = "payment";
}
async function handle() {
  if (busy.value || !row.value) return;
  const action = sheet.value;
  error.value =
    action === "payment"
      ? amountError(payment.amount, row.value.unpaid_amount)
      : !approve.value && !comment.value.trim()
        ? "请填写驳回原因"
        : "";
  if (action === "payment" && !payment.paid_date)
    error.value = "请选择实际付款日期";
  if (error.value) return;
  busy.value = true;
  try {
    if (action === "payment") await claimAction(id.value, "payments", payment);
    else {
      const task = row.value.tasks[0];
      if (!task) throw new Error("审批状态已变化，请刷新");
      await claimAction(id.value, `review/${encodeURIComponent(task.id)}`, {
        approve: approve.value,
        comment: comment.value.trim(),
      });
    }
    sheet.value = "";
    uni.showToast({
      title:
        action === "payment"
          ? "付款已登记"
          : approve.value
            ? "审批已通过"
            : "已驳回修改",
      icon: "success",
    });
    await load();
  } catch (e) {
    fail(e, "办理失败，请重试");
  } finally {
    busy.value = false;
  }
}
function attachment(file: Receipt) {
  if (file.file_kind === "image") {
    uni.previewImage({
      current: file.url,
      urls: row
        .value!.files.filter((f) => f.file_kind === "image")
        .map((f) => f.url),
    });
    return;
  }
  // #ifdef H5
  window.open(file.url, "_blank");
  return;
  // #endif
  // #ifndef H5
  uni.downloadFile({
    url: file.url,
    success: (result) => {
      if (result.statusCode === 200)
        uni.openDocument({
          filePath: result.tempFilePath,
          showMenu: true,
          fail: () =>
            uni.showToast({ title: "单据无法打开，请重试", icon: "none" }),
        });
      else uni.showToast({ title: "单据下载失败，请重试", icon: "none" });
    },
    fail: () => uni.showToast({ title: "单据下载失败，请重试", icon: "none" }),
  });
  // #endif
}
onLoad((options) => {
  id.value = String(options?.id || "");
  if (!id.value) error.value = "缺少报销信息，请从列表重新进入";
});
onShow(() => {
  void load();
});
</script>
<template>
  <view class="page">
    <view v-if="error && !sheet" class="error" @tap="load">{{ error }}</view
    ><view v-if="loading && !row" class="empty">正在加载…</view>
    <template v-if="row"
      ><view class="card"
        ><view class="row"
          ><text class="muted">报销金额</text
          ><text class="tag" :class="row.status_code">{{
            statuses[row.status_code]
          }}</text></view
        ><view class="amount" style="margin: 20rpx 0"
          >¥{{ money(row.amount) }}</view
        ><text class="title">{{ row.title }}</text
        ><view v-if="row.status_code === 'approved'" class="paid-grid"
          ><view
            ><text class="muted">已付款</text
            ><text class="number">¥{{ money(row.paid_amount) }}</text></view
          ><view
            ><text class="muted">待付款</text
            ><text class="number">¥{{ money(row.unpaid_amount) }}</text></view
          ></view
        ><text
          v-if="row.status_code === 'approved'"
          class="tag"
          style="display: inline-block; margin-top: 22rpx"
          >{{ paymentStatuses[row.payment_status] }}</text
        ></view
      >
      <view class="card"
        ><view class="section-title">申请信息</view
        ><view class="info-row"
          ><text class="muted">申请人</text
          ><text class="value">{{ row.applicant_name_snapshot }}</text></view
        ><view class="info-row"
          ><text class="muted">发生日期</text
          ><text class="value">{{ row.expense_date }}</text></view
        ><template v-if="row.description"
          ><view class="rule" /><text class="muted">事项说明</text
          ><view class="note" style="margin-top: 16rpx">{{
            row.description
          }}</view></template
        ></view
      >
      <view class="card"
        ><view class="section-title"
          >报销单据 <text class="muted">{{ row.files.length }}份</text></view
        ><view v-if="row.files.length" class="receipts"
          ><view
            v-for="file in row.files"
            :key="file.id"
            class="receipt"
            @tap="attachment(file)"
            ><image
              v-if="file.file_kind === 'image'"
              :src="file.url"
              mode="aspectFill"
            /><text v-else class="file-label"
              >附件 · {{ file.file_name }}</text
            ></view
          ></view
        ><text v-else class="muted">尚未上传单据</text></view
      >
      <view v-if="row.timeline.length" class="card"
        ><view class="section-title">审批进度</view
        ><view
          v-for="(item, index) in row.timeline"
          :key="index"
          class="timeline-item"
          ><view class="title" style="font-size: 28rpx">{{
            item.task_name || item.action_label
          }}</view
          ><text class="muted"
            >{{ item.action_label
            }}<text v-if="item.actor_name"> · {{ item.actor_name }}</text></text
          ><view v-if="item.assignee_names?.length" class="muted">{{
            item.assignee_names.join("、")
          }}</view
          ><view v-if="item.comment" class="note" style="margin-top: 12rpx">{{
            item.comment
          }}</view
          ><view v-if="item.occurred_at" class="muted">{{
            item.occurred_at.replace("T", " ").slice(0, 16)
          }}</view></view
        ></view
      >
      <view v-if="row.payments.length" class="card"
        ><view class="section-title">付款记录</view
        ><view v-for="p in row.payments" :key="p.id" style="margin-top: 22rpx"
          ><view class="row"
            ><text>{{ p.paid_date }}</text
            ><text style="font-weight: 650">¥{{ money(p.amount) }}</text></view
          ><view v-if="p.remark" class="muted" style="margin-top: 10rpx">{{
            p.remark
          }}</view></view
        ></view
      >
      <view v-if="row.tasks.length" class="bottom-actions"
        ><button
          class="button danger"
          :disabled="busy"
          @tap="startReview(false)"
        >
          驳回修改</button
        ><button
          class="button primary"
          :disabled="busy"
          @tap="startReview(true)"
        >
          同意报销
        </button></view
      >
      <view v-else-if="canPay" class="bottom-actions"
        ><button class="button primary" @tap="startPayment">
          登记付款 · ¥{{ money(row.unpaid_amount) }}
        </button></view
      >
      <view v-else-if="row.can_edit" class="bottom-actions"
        ><button class="button ghost" @tap="edit">修改申请</button
        ><button
          class="button primary"
          :disabled="busy"
          @tap="simple('submit')"
        >
          提交审批
        </button></view
      >
      <view v-else-if="row.can_withdraw" class="bottom-actions"
        ><button
          class="button ghost"
          :disabled="busy"
          @tap="simple('withdraw')"
        >
          撤回申请
        </button></view
      >
    </template>
    <view v-if="sheet" class="sheet-mask" @tap.self="!busy && (sheet = '')"
      ><view class="sheet"
        ><view class="row"
          ><text class="section-title" style="margin: 0">{{
            sheet === "payment" ? "登记付款" : approve ? "同意报销" : "驳回修改"
          }}</text
          ><text v-if="!busy" class="link" @tap="sheet = ''">关闭</text></view
        ><view v-if="error" class="error">{{ error }}</view
        ><template v-if="sheet === 'payment'"
          ><view class="row" style="margin-top: 28rpx"
            ><text class="muted">当前待付款</text
            ><text>¥{{ money(row?.unpaid_amount) }}</text></view
          ><text class="label">本次付款金额（元）</text
          ><view class="field"
            ><input
              v-model="payment.amount"
              type="digit"
              class="money-input"
              maxlength="19"
              placeholder="0.00" /></view
          ><text class="label">实际付款日期</text
          ><picker
            mode="date"
            :value="payment.paid_date"
            :end="today()"
            @change="payment.paid_date = $event.detail.value"
            ><view class="field row"
              ><text>{{ payment.paid_date }}</text
              ><text class="muted">选择 ›</text></view
            ></picker
          ><text class="label">付款备注 / 流水参考</text
          ><input
            v-model="payment.remark"
            class="field"
            maxlength="500"
            placeholder="选填" /></template
        ><template v-else
          ><view class="muted" style="margin-top: 24rpx"
            >{{ row?.title }} · ¥{{ money(row?.amount) }}</view
          ><text class="label">{{
            approve ? "审批意见（选填）" : "驳回原因 *"
          }}</text
          ><textarea
            v-model="comment"
            class="field textarea"
            maxlength="500"
            :placeholder="approve ? '填写审批意见' : '请说明需要修改的内容'"
          /></template
        ><view class="actions"
          ><button class="button ghost" :disabled="busy" @tap="sheet = ''">
            取消</button
          ><button
            class="button primary"
            :loading="busy"
            :disabled="busy"
            @tap="handle"
          >
            {{
              sheet === "payment"
                ? "确认已付款"
                : approve
                  ? "确认同意"
                  : "确认驳回"
            }}
          </button></view
        ></view
      ></view
    >
  </view>
</template>
<style lang="scss" scoped>
@use "../reimbursement/mobile.scss";
</style>
