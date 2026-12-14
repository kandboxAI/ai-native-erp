<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { bootstrapStore } from "@/store/app";
import { hasPermission } from "@/utils/permissions";
import {
  listClaims,
  statuses,
  paymentStatuses,
  money,
  type Claim,
} from "@plugins/edu/miniprogram/src/api/eduReimbursement";
bootstrapStore();
const mode = ref("mine"),
  keyword = ref(""),
  status = ref(""),
  page = ref(1),
  total = ref(0),
  rows = ref<Claim[]>([]),
  loading = ref(false),
  error = ref("");
const modes = computed(() => [
  { value: "mine", label: "我的报销" },
  ...(hasPermission("workflow_task:complete") &&
  ["review", "final_review", "leader_review"].some((k) =>
    hasPermission(`finance_reimbursement:${k}`),
  )
    ? [{ value: "review", label: "待我审批" }]
    : []),
  ...(hasPermission("finance_reimbursement:pay")
    ? [{ value: "payment", label: "待付款" }]
    : []),
]);
const statusOptions = [
  { value: "", label: "全部审批状态" },
  ...Object.entries(statuses).map(([value, label]) => ({ value, label })),
];
const statusIndex = computed(() =>
  Math.max(
    0,
    statusOptions.findIndex((s) => s.value === status.value),
  ),
);
let sequence = 0;
async function load() {
  const request = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const data = await listClaims({
      page: page.value,
      page_size: 10,
      keyword: keyword.value.trim(),
      status_code: mode.value === "payment" ? "approved" : status.value,
      only_mine: mode.value === "mine",
      only_pending_review: mode.value === "review",
      ...(mode.value === "payment" ? { payment_status: "outstanding" } : {}),
    });
    if (request === sequence) {
      rows.value = data.list;
      total.value = data.total;
    }
  } catch (e) {
    if (request === sequence)
      error.value = e instanceof Error ? e.message : "报销记录加载失败";
  } finally {
    if (request === sequence) loading.value = false;
  }
}
function changeStatus(event: { detail: { value: string | number } }) {
  status.value = statusOptions[Number(event.detail.value)]?.value || "";
  search();
}
function search() {
  page.value = 1;
  void load();
}
function selectMode(value: string) {
  mode.value = value;
  status.value = "";
  search();
}
function reset() {
  keyword.value = "";
  status.value = "";
  search();
}
function create() {
  uni.navigateTo({ url: "/pages/reimbursement-form/index" });
}
function open(id: string) {
  uni.navigateTo({
    url: `/pages/reimbursement-detail/index?id=${encodeURIComponent(id)}`,
  });
}
onLoad((options) => {
  if (
    !hasPermission("finance_reimbursement:create") &&
    modes.value.some((m) => m.value === "review")
  )
    mode.value = "review";
  if (modes.value.some((m) => m.value === options?.mode))
    mode.value = String(options?.mode);
});
onShow(() => {
  void load();
});
</script>
<template>
  <view class="page">
    <view class="heading">费用报销</view
    ><text class="muted">申请、审批与付款进度，随时查看</text>
    <view class="tabs"
      ><view
        v-for="item in modes"
        :key="item.value"
        class="tab"
        :class="{ active: mode === item.value }"
        @tap="selectMode(item.value)"
        >{{ item.label }}</view
      ></view
    >
    <view class="search"
      ><input
        v-model="keyword"
        placeholder="搜索报销事项、申请人"
        confirm-type="search"
        @confirm="search"
      /><button class="button primary" @tap="search">查询</button></view
    >
    <view class="filters"
      ><picker
        v-if="mode === 'mine'"
        :range="statusOptions"
        range-key="label"
        :value="statusIndex"
        @change="changeStatus"
        ><text>{{ statusOptions[statusIndex]?.label }} ﹀</text></picker
      ><text v-else class="muted">{{
        mode === "review" ? "等待您办理的审批" : "审批通过、尚未付清的报销"
      }}</text
      ><text class="link" @tap="reset">重置</text></view
    >
    <view v-if="error" class="error" @tap="load">{{ error }}，点击重试</view>
    <view v-if="loading && !rows.length" class="empty">正在加载…</view>
    <view v-else-if="!rows.length && !error" class="empty">{{
      mode === "mine"
        ? "暂无报销记录"
        : mode === "review"
          ? "暂无待审批报销"
          : "暂无待付款报销"
    }}</view>
    <view v-for="row in rows" :key="row.id" class="card" @tap="open(row.id)"
      ><view class="row"
        ><text class="title">{{ row.title }}</text
        ><text class="tag" :class="row.status_code">{{
          statuses[row.status_code]
        }}</text></view
      ><view class="muted" style="margin-top: 18rpx"
        >{{ row.applicant_name_snapshot
        }}
        · {{ row.expense_date }}</view
      ><view class="rule" /><view class="row"
        ><text class="amount" style="font-size: 38rpx"
          >¥{{ money(row.amount) }}</text
        ><text class="link"
          >{{
            mode === "review"
              ? "办理审批"
              : mode === "payment"
                ? "登记付款"
                : "查看详情"
          }}
          ›</text
        ></view
      ><view
        v-if="row.status_code === 'approved'"
        class="row"
        style="margin-top: 16rpx"
        ><text class="muted">{{ paymentStatuses[row.payment_status] }}</text
        ><text class="muted">待付 ¥{{ money(row.unpaid_amount) }}</text></view
      ></view
    >
    <view v-if="total > 10" class="pager"
      ><button
        class="button ghost"
        :disabled="page === 1 || loading"
        @tap="
          page--;
          load();
        "
      >
        上一页</button
      ><text class="muted">{{ page }} / {{ Math.ceil(total / 10) }}</text
      ><button
        class="button ghost"
        :disabled="page * 10 >= total || loading"
        @tap="
          page++;
          load();
        "
      >
        下一页
      </button></view
    >
    <view
      v-if="hasPermission('finance_reimbursement:create')"
      class="bottom-actions"
      ><button class="button primary" @tap="create">＋ 申请报销</button></view
    >
  </view>
</template>
<style lang="scss" scoped>
@use "./mobile.scss";
</style>
