<script setup lang="ts">
import StudentAvatar from "@plugins/edu/miniprogram/src/components/StudentAvatar.vue";
import { computed, ref } from "vue";
import { onShow, onReachBottom } from "@dcloudio/uni-app";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import {
  leaveStatusLabel,
  listStudentLeaves,
  type StudentLeaveRow,
} from "@plugins/edu/miniprogram/src/api/eduStudentLeave";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { hasPermission } from "@/utils/permissions";

bootstrapStore();
const leaves = ref<StudentLeaveRow[]>([]);
const leaveTotal = ref(0),
  loading = ref(false);
const statusFilter = ref("");
const loadError = ref("");
const page = ref(1);
let listRequest = 0;
const canCreate = computed(() => hasPermission("student_leave:create"));
const statusOptions = [
  { label: "全部状态", value: "" },
  { label: "待审批", value: "submitted" },
  { label: "已批准", value: "approved" },
  { label: "已驳回", value: "rejected" },
  { label: "已撤销", value: "cancelled" },
  { label: "已销假", value: "returned" },
];
const statusIndex = computed(() =>
  Math.max(
    0,
    statusOptions.findIndex((item) => item.value === statusFilter.value),
  ),
);
onShow(() => {
  uni.setNavigationBarTitle({ title: "请假记录" });
  loadLeaves(true);
});
onReachBottom(() => {
  if (leaves.value.length < leaveTotal.value) loadLeaves();
});

async function loadLeaves(reset = false) {
  if (loading.value && !reset) return;
  const request = ++listRequest;
  if (reset) page.value = 1;
  loadError.value = "";
  loading.value = true;
  try {
    const data = await listStudentLeaves({
      page: page.value,
      page_size: 50,
      status: statusFilter.value || undefined,
    });
    if (request !== listRequest) return;
    leaves.value = reset ? data.items : [...leaves.value, ...data.items];
    page.value += 1;
    leaveTotal.value = data.total || 0;
  } catch (error) {
    if (request !== listRequest) return;
    if (reset) {
      leaves.value = [];
      leaveTotal.value = 0;
    }
    loadError.value = (error as Error).message || "请假列表加载失败";
  } finally {
    if (request === listRequest) loading.value = false;
  }
}

function onStatusChange(event: { detail: { value: string } }) {
  statusFilter.value = statusOptions[Number(event.detail.value)]?.value || "";
  loadLeaves(true);
}

function openLeave(id: string) {
  uni.navigateTo({ url: `/pages/leave-detail/index?id=${id}` });
}

function newRequest() {
  if (!canCreate.value) return;
  uni.navigateTo({ url: "/pages/leave-form/index?kind=leave" });
}
</script>

<template>
  <view class="page-shell apply-page" :class="{ 'apply-page--with-footer': canCreate }">
    <view class="row between section-heading">
      <text class="title-md">请假记录</text>
      <text class="muted text-sm">共 {{ leaveTotal }} 条</text>
    </view>
    <picker
      :range="statusOptions.map((item) => item.label)"
      :value="statusIndex"
      @change="onStatusChange"
    >
      <view class="status-chip"
        >{{ statusOptions[statusIndex]?.label || "全部状态" }} ▾</view
      >
    </picker>
    <view v-if="loading && !leaves.length" class="empty-state"
      ><text>加载中...</text></view
    >
    <view v-else-if="leaves.length" class="request-list">
      <view
        v-for="item in leaves"
        :key="item.id"
        class="request-card card pressable"
        @tap="openLeave(item.id)"
      >
        <view class="request-head">
          <StudentAvatar :url="item.student_avatar_url" :name="item.student_name" />
          <view class="grow">
            <text class="request-title"
              >{{ item.leave_type }} · {{ item.student_name }}</text
            >
            <text class="request-id"
              >{{ item.request_no }} · {{ item.created_at }}</text
            >
          </view>
          <StatusBadge :status="leaveStatusLabel(item.status)" />
        </view>
        <view class="request-info">
          <view
            ><text>班级</text
            ><text class="info-value">{{ item.class_name }}</text></view
          >
          <view
            ><text>请假时间</text
            ><text class="info-value"
              >{{ item.from_at }} 至 {{ item.to_at }}（{{
                item.leave_days
              }}天）</text
            ></view
          >
          <view
            ><text>发起人</text
            ><text class="info-value">{{ item.applicant_name }}</text></view
          >
        </view>
        <view class="request-foot"
          ><text class="ellipsis">{{ item.reason }}</text
          ><text class="chevron">›</text></view
        >
      </view>
    </view>
    <view v-else-if="!loadError" class="empty-state"
      ><view class="empty-icon">◇</view><text>暂无请假记录</text></view
    >
    <view v-if="loadError" class="empty-state">
      <text>{{ loadError }}</text>
      <button size="mini" @tap="loadLeaves(true)">重新加载</button>
    </view>
    <view v-if="canCreate" class="leave-create-footer">
      <button class="leave-create-button" @tap="newRequest">发起请假</button>
    </view>
  </view>
</template>

<style scoped lang="scss">
.leave-create-footer {
  position: fixed;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 10;
  padding: 16rpx 24rpx calc(16rpx + env(safe-area-inset-bottom));
  background: #fff;
  border-top: 1px solid #e8ecf1;
}
.leave-create-button {
  margin: 0;
  height: 88rpx;
  line-height: 88rpx;
  background: #1966d8;
  color: #fff;
}

.apply-page {
  padding-bottom: 50rpx;
}
.apply-page--with-footer {
  padding-bottom: calc(140rpx + env(safe-area-inset-bottom));
}
.apply-stats {
  display: flex;
  align-items: center;
  justify-content: space-around;
  margin-top: 20rpx;
  padding: 22rpx;
}
.apply-stats .apply-stat {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: #8b95a4;
  font-size: 19rpx;
}
.apply-stats .stat-divider {
  width: 1rpx;
  height: 45rpx;
  background: #e8ecf1;
}
.stat-number {
  margin-bottom: 4rpx;
  color: #1d2b3f;
  font-size: 32rpx;
  font-weight: 700;
}
.stat-number.orange {
  color: #df8511;
}
.stat-number.green {
  color: #14935d;
}
.section-heading {
  margin-top: 35rpx;
}
.status-chip {
  display: inline-flex;
  margin: 16rpx 0 18rpx;
  padding: 12rpx 22rpx;
  color: #41536b;
  background: #fff;
  border-radius: 99rpx;
  font-size: 22rpx;
}
.filter-tabs {
  display: flex;
  gap: 15rpx;
  margin: 20rpx 0;
}
.filter-tabs text {
  padding: 12rpx 24rpx;
  color: #758196;
  background: #e9edf3;
  border-radius: 99rpx;
  font-size: 22rpx;
}
.filter-tabs text.active {
  color: #fff;
  background: #1769e0;
}
.request-card {
  padding: 24rpx;
}
.request-card + .request-card {
  margin-top: 16rpx;
}
.request-head {
  display: flex;
  align-items: center;
  gap: 15rpx;
}
.request-title {
  display: block;
  font-size: 26rpx;
  font-weight: 650;
}
.request-id {
  display: block;
  margin-top: 5rpx;
  color: #9aa3af;
  font-size: 17rpx;
}
.request-info {
  display: flex;
  flex-direction: column;
  gap: 13rpx;
  margin-top: 21rpx;
  padding: 19rpx 20rpx;
  background: #f6f8fb;
  border-radius: 17rpx;
}
.request-info view {
  display: flex;
  font-size: 20rpx;
}
.request-info > view > text:first-child {
  width: 120rpx;
  color: #8a95a5;
}
.request-info .info-value {
  flex: 1;
  width: auto;
  color: #526075;
  font-weight: 500;
}
.request-foot {
  display: flex;
  align-items: center;
  margin-top: 18rpx;
  color: #7d8899;
  font-size: 21rpx;
}
.request-foot .ellipsis {
  flex: 1;
}
.request-foot .chevron {
  font-size: 30rpx;
}
</style>
