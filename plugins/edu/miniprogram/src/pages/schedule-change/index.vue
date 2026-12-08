<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  getMobileScheduleChanges,
  listMobileScheduleChangeReviews,
  withdrawMobileScheduleChange,
} from "@plugins/edu/miniprogram/src/api/eduMobile";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import type { ScheduleChangeItem } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

import { confirmScheduleChange } from "./confirm";

bootstrapStore();
const loading = ref(false);
const rows = ref<ScheduleChangeItem[]>([]);
type Tab = "review" | "all" | "mine" | "confirm";
const tab = ref<Tab>("all");
const teacherCode = computed(
  () => appStore.currentProfile.value.teacherCode || "",
);
const canView = computed(() => appStore.state.account?.permissions.includes("education:schedule-change:view"));
const canApply = computed(() => appStore.state.account?.permissions.includes("education:schedule-change:apply"));
const canApprove = computed(() => appStore.state.account?.permissions.includes("education:schedule-change:approve"));
const useReviewList = computed(() => canApprove.value && (tab.value === "review" || tab.value === "all"));
const page = ref(1);
const total = ref(0);
const errorText = ref("");
let request = 0;
let initialized = false;
const confirming = ref(false);
const visibleRows = computed(() => {
  if (tab.value === "mine") return rows.value.filter(row => row.isApplicant);
  if (tab.value === "confirm") return rows.value.filter(row => row.canConfirm);
  return rows.value;
});
const pendingCount = computed(() => rows.value.filter(row => row.canConfirm).length);

function statusTone(status: string) {
  if (status === "approved") return "success";
  if (["rejected", "counterpart_rejected"].includes(status)) return "danger";
  if (status === "withdrawn") return "muted";
  return "pending";
}

async function loadData() {
  if (!canView.value) return;
  const token = ++request;
  loading.value = true;
  errorText.value = "";
  rows.value = [];
  try {
    const result = useReviewList.value
      ? await listMobileScheduleChangeReviews(page.value, tab.value === "review")
      : await getMobileScheduleChanges();
    if (token !== request) return;
    rows.value = result.list;
    total.value = "total" in result ? result.total : result.list.length;
    if (useReviewList.value && page.value > 1 && !result.list.length) {
      page.value--;
      await loadData();
    }
  } catch (error) {
    if (token === request) errorText.value = error instanceof Error ? error.message : "读取申请失败";
  } finally {
    if (token === request) loading.value = false;
  }
}

function chooseTab(value: Tab) {
  if (tab.value === value) return;
  tab.value = value;
  page.value = 1;
  void loadData();
}

function createRequest() {
  if (!teacherCode.value) {
    uni.showToast({
      title: "请先在PC端教师管理中绑定当前账号",
      icon: "none",
    });
    return;
  }
  uni.navigateTo({ url: "/pages/schedule-change-form/index" });
}

function openDetail(item: ScheduleChangeItem) {
  uni.navigateTo({ url: `/pages/schedule-change-detail/index?id=${item.id}` });
}

async function decide(item: ScheduleChangeItem, approved: boolean) {
  if (!item.canConfirm || confirming.value) return;
  confirming.value = true;
  try {
    if (await confirmScheduleChange(item.id, approved)) await loadData();
  } catch (error: any) {
    uni.showToast({ title: error?.message || "处理失败", icon: "none" });
  } finally {
    confirming.value = false;
  }
}

async function withdraw(item: ScheduleChangeItem) {
  const result = await new Promise<boolean>((resolve) => {
    uni.showModal({
      title: "撤回申请",
      content: "撤回后本次流程终止，是否继续？",
      success: (value) => resolve(Boolean(value.confirm)),
      fail: () => resolve(false),
    });
  });
  if (!result) return;
  try {
    await withdrawMobileScheduleChange(
      teacherCode.value,
      item.id,
      "申请人主动撤回",
    );
    uni.showToast({ title: "已撤回", icon: "success" });
    await loadData();
  } catch (error: any) {
    uni.showToast({ title: error?.message || "撤回失败", icon: "none" });
  }
}

onShow(() => {
  if (!initialized && canView.value) {
    tab.value = canApprove.value ? "review" : "all";
    initialized = true;
  }
  void loadData();
});
</script>

<template>
  <view class="page-shell">
    <template v-if="canView">
      <view class="hero">
        <view>
          <text class="eyebrow">TEACHING ADJUSTMENT</text>
          <text class="title">调代课申请</text>
          <text class="subtitle">按具体日期调整，不修改固定周课表</text>
        </view>
        <view v-if="!canApprove || tab === 'review'" class="pending-orb"
          ><text>{{ tab === 'review' ? total : pendingCount }}</text
          ><small>{{ tab === 'review' ? '待审批' : '待确认' }}</small></view
        >
      </view>

      <view class="content">
        <button class="new-button" v-if="canApply && teacherCode" @tap="createRequest">
          ＋ 发起调（代）课申请
        </button>
        <view class="tabs card">
          <text v-if="canApprove" :class="{ active: tab === 'review' }" @tap="chooseTab('review')">待审批</text>
          <text :class="{ active: tab === 'all' }" @tap="chooseTab('all')"
            >全部</text
          >
          <text v-if="canApply && teacherCode" :class="{ active: tab === 'mine' }" @tap="chooseTab('mine')"
            >我发起的</text
          >
          <text v-if="canApply && teacherCode" :class="{ active: tab === 'confirm' }" @tap="chooseTab('confirm')"
            >待我确认{{ pendingCount ? ` ${pendingCount}` : "" }}</text
          >
        </view>

        <view v-if="errorText" class="state-card card" @tap="loadData">{{ errorText }} · 点击重试</view>
        <view v-else-if="loading" class="state-card card">正在读取申请…</view>
        <view v-else-if="visibleRows.length" class="request-list">
          <view
            v-for="item in visibleRows"
            :key="item.id"
            class="request-card card"
          >
            <view class="request-head" @tap="openDetail(item)">
              <view class="type-icon" :class="item.changeType">{{
                item.changeTypeLabel.slice(0, 1)
              }}</view>
              <view class="grow">
                <text class="request-title"
                  >{{ item.changeTypeLabel }} ·
                  {{ item.originalEntry.courseName }}</text
                >
                <text class="request-no">{{ item.requestNo }}</text>
              </view>
              <text class="status" :class="statusTone(item.status)">{{
                item.statusLabel
              }}</text>
            </view>
            <view class="schedule-box" @tap="openDetail(item)">
              <text>{{ item.originalEntry.className }}</text>
              <text
                >{{ item.originalDate }} ·
                {{ item.originalEntry.slotName }}</text
              >
              <text v-if="item.changeType === 'swap'"
                >与 {{ item.targetEntry?.courseName }}（{{ item.targetDate }} ·
                {{ item.targetEntry?.slotName }}）互换</text
              >
              <text v-else-if="item.changeType === 'substitute'"
                >代课教师：{{ item.counterpartInstructorName }}</text
              >
              <text v-else>调整为班级自习 · 固定教室</text>
            </view>
            <view class="reason" @tap="openDetail(item)">{{
              item.reason
            }}</view>
            <view class="card-foot">
              <text
                >{{ item.applicantInstructorName }} ·
                {{ item.submittedAt?.replace("T", " ").slice(0, 16) }}</text
              >
              <view class="actions">
                <text v-if="canApprove && item.status === 'pending_approval'" class="detail-link" @tap="openDetail(item)">去审批 ›</text>
                <template
                  v-else-if="
                    item.canConfirm
                  "
                >
                  <button class="mini-button reject" :disabled="confirming" @tap="decide(item, false)">
                    拒绝
                  </button>
                  <button class="mini-button confirm" :disabled="confirming" @tap="decide(item, true)">
                    确认
                  </button>
                </template>
                <button
                  v-else-if="
                    item.canWithdraw
                  "
                  class="mini-button plain"
                  @tap="withdraw(item)"
                >
                  撤回
                </button>
                <text v-else class="detail-link" @tap="openDetail(item)"
                  >查看详情 ›</text
                >
              </view>
            </view>
          </view>
        </view>
        <view v-else class="state-card card"
          ><text class="empty-icon">✓</text><text>暂无相关申请</text></view
        >
        <view v-if="useReviewList && total > 20" class="review-pager">
          <button size="mini" :disabled="page <= 1 || loading" @tap="page--; loadData()">上一页</button>
          <text>第 {{ page }} 页 · 共 {{ total }} 条</text>
          <button size="mini" :disabled="page * 20 >= total || loading" @tap="page++; loadData()">下一页</button>
        </view>
      </view>
    </template>
    <view v-else class="content"
      ><view class="state-card card"
        >当前账号无权查看调代课申请。</view
      ></view
    >
  </view>
</template>

<style scoped lang="scss">
.review-pager { display: flex; align-items: center; justify-content: space-between; margin-top: 24rpx; }
.review-pager button { margin: 0; }
.page-shell {
  min-height: 100vh;
  color: #19344d;
  background: #f3f6fa;
}
.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 38rpx 34rpx 42rpx;
  color: #fff;
  background: linear-gradient(145deg, #125bbb, #2386da);
}
.eyebrow,
.title,
.subtitle {
  display: block;
}
.eyebrow {
  font-size: 18rpx;
  opacity: 0.68;
  letter-spacing: 3rpx;
}
.title {
  margin-top: 8rpx;
  font-size: 42rpx;
  font-weight: 750;
}
.subtitle {
  margin-top: 10rpx;
  font-size: 21rpx;
  opacity: 0.78;
}
.pending-orb {
  display: flex;
  width: 100rpx;
  height: 100rpx;
  align-items: center;
  justify-content: center;
  border: 1rpx solid rgba(255, 255, 255, 0.3);
  border-radius: 32rpx;
  background: rgba(255, 255, 255, 0.13);
  flex-direction: column;
}
.pending-orb text {
  font-size: 36rpx;
  font-weight: 700;
}
.pending-orb small {
  margin-top: 2rpx;
  font-size: 18rpx;
  opacity: 0.75;
}
.content {
  padding: 24rpx;
}
.card {
  border: 1rpx solid #e5ebf2;
  border-radius: 22rpx;
  background: #fff;
  box-shadow: 0 8rpx 28rpx rgba(28, 68, 105, 0.06);
}
.demo-tip {
  margin-bottom: 18rpx;
  padding: 15rpx 18rpx;
  color: #8b6517;
  border-radius: 14rpx;
  background: #fff6df;
  font-size: 20rpx;
}
.new-button {
  height: 86rpx;
  color: #fff;
  border: 0;
  border-radius: 22rpx;
  background: linear-gradient(135deg, #1769d2, #2c88e3);
  font-size: 27rpx;
  line-height: 86rpx;
  box-shadow: 0 12rpx 24rpx rgba(23, 105, 210, 0.18);
}
.tabs {
  display: flex;
  margin: 20rpx 0;
  padding: 8rpx;
}
.tabs text {
  flex: 1;
  padding: 18rpx 6rpx;
  color: #748397;
  text-align: center;
  border-radius: 16rpx;
  font-size: 22rpx;
}
.tabs text.active {
  color: #1769d2;
  font-weight: 650;
  background: #eaf3ff;
}
.request-card {
  padding: 24rpx;
}
.request-card + .request-card {
  margin-top: 18rpx;
}
.request-head {
  display: flex;
  align-items: center;
  gap: 14rpx;
}
.grow {
  flex: 1;
  min-width: 0;
}
.type-icon {
  display: flex;
  width: 58rpx;
  height: 58rpx;
  align-items: center;
  justify-content: center;
  color: #1769d2;
  border-radius: 17rpx;
  background: #eaf3ff;
  font-size: 23rpx;
  font-weight: 700;
}
.type-icon.swap {
  color: #7050ba;
  background: #f0ebff;
}
.type-icon.self_study {
  color: #9a6a16;
  background: #fff1d2;
}
.request-title,
.request-no {
  display: block;
}
.request-title {
  font-size: 27rpx;
  font-weight: 680;
}
.request-no {
  margin-top: 5rpx;
  color: #98a2af;
  font-size: 17rpx;
}
.status {
  padding: 7rpx 12rpx;
  border-radius: 14rpx;
  font-size: 18rpx;
}
.status.pending {
  color: #b06d0a;
  background: #fff1d6;
}
.status.success {
  color: #14815a;
  background: #e8f8f1;
}
.status.danger {
  color: #c84b4b;
  background: #ffeded;
}
.status.muted {
  color: #7d8793;
  background: #eef1f4;
}
.schedule-box {
  display: flex;
  gap: 9rpx;
  margin-top: 20rpx;
  padding: 18rpx 20rpx;
  color: #596c80;
  border-radius: 16rpx;
  background: #f6f8fb;
  flex-direction: column;
  font-size: 21rpx;
}
.schedule-box text:first-child {
  color: #274661;
  font-weight: 600;
}
.reason {
  margin-top: 17rpx;
  color: #69798b;
  font-size: 21rpx;
  line-height: 1.6;
}
.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
  margin-top: 18rpx;
  padding-top: 17rpx;
  color: #98a2ae;
  border-top: 1rpx solid #edf0f4;
  font-size: 17rpx;
}
.actions {
  display: flex;
  gap: 10rpx;
  align-items: center;
}
.mini-button {
  height: 54rpx;
  padding: 0 20rpx;
  border-radius: 14rpx;
  font-size: 20rpx;
  line-height: 54rpx;
}
.mini-button.confirm {
  color: #fff;
  background: #1769d2;
}
.mini-button.reject {
  color: #c74c4c;
  background: #ffeded;
}
.mini-button.plain {
  color: #5f7082;
  background: #eef2f6;
}
.detail-link {
  color: #1769d2;
  font-size: 20rpx;
}
.state-card {
  display: flex;
  min-height: 320rpx;
  align-items: center;
  justify-content: center;
  color: #7f8c9a;
  text-align: center;
  flex-direction: column;
}
.empty-icon {
  margin-bottom: 15rpx;
  color: #22a271;
  font-size: 48rpx;
}
</style>
