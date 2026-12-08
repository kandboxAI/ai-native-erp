<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import {
  listMyRepairOrders,
  repairStatusLabel,
  type RepairOrder,
} from "@plugins/edu/miniprogram/src/api/eduRepairOrder";

const loading = ref(false);
const rows = ref<RepairOrder[]>([]);
const status = ref("");
const tabs = [
  { value: "", label: "全部" },
  { value: "pending", label: "待受理" },
  { value: "processing", label: "维修中" },
  { value: "pending_acceptance", label: "待验收" },
  { value: "completed", label: "已完成" },
  { value: "scrapped", label: "已转报废" },
];
const visibleRows = computed(() =>
  status.value
    ? rows.value.filter((item) =>
        status.value === "processing"
          ? ["processing", "outsourced"].includes(item.status_code)
          : item.status_code === status.value,
      )
    : rows.value,
);

async function load() {
  loading.value = true;
  try {
    rows.value = (await listMyRepairOrders({ page: 1, page_size: 100 })).items;
  } catch (error: any) {
    uni.showToast({ title: error?.message || "报修记录加载失败", icon: "none" });
  } finally {
    loading.value = false;
  }
}

function location(item: RepairOrder) {
  return [item.campus_name, item.building_name, item.room_name, item.location_detail]
    .filter(Boolean)
    .join(" · ");
}

function createRepair() {
  uni.navigateTo({ url: "/pages/repair-form/index" });
}

function openOrder(item: RepairOrder) {
  uni.navigateTo({ url: `/pages/repair-detail/index?id=${item.id}` });
}

onShow(load);

function open(url: string) {
  uni.navigateTo({ url });
}
</script>

<template>
  <view class="page">
    <view class="hero">
      <view><text class="eyebrow">PUBLIC SERVICE</text><text class="title">我的报修</text><text class="subtitle">提交本人报修，跟进进度并验收结果</text></view>
      <button class="create" @tap="open('/pages/repair-form/index')">＋ 新报修</button>
    </view>
    <scroll-view scroll-x class="tabs"><view class="tab-row"><text v-for="item in tabs" :key="item.value" :class="{ active: status === item.value }" @tap="status = item.value">{{ item.label }}</text></view></scroll-view>
    <view class="content">
      <view v-if="loading" class="empty">正在加载…</view>
      <view v-else-if="visibleRows.length">
        <view v-for="item in visibleRows" :key="item.id" class="card order" @tap="open(`/pages/repair-detail/index?id=${item.id}`)">
          <view class="head"><view class="device-icon">修</view><view class="grow"><text class="device">{{ item.device_name }}</text><text class="no">{{ item.order_no }}</text></view><StatusBadge :status="repairStatusLabel(item.status_code)" /></view>
          <text class="location">{{ location(item) }}</text>
          <text class="description">{{ item.fault_description }}</text>
          <view class="foot"><text>{{ item.created_at }}</text><text v-if="item.overdue" class="overdue">已逾期</text><text v-else>查看进度 ›</text></view>
        </view>
      </view>
      <view v-else class="empty"><text class="empty-icon">✓</text><text>暂无报修记录</text></view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.page { min-height: 100vh; color: #20364d; background: #f3f6fa; }
.hero { display: flex; align-items: center; justify-content: space-between; padding: 38rpx 30rpx; color: #fff; background: linear-gradient(145deg, #165bb9, #2787df); }
.eyebrow, .title, .subtitle { display: block; }
.eyebrow { font-size: 17rpx; opacity: .65; letter-spacing: 3rpx; }
.title { margin-top: 8rpx; font-size: 42rpx; font-weight: 750; }
.subtitle { margin-top: 8rpx; font-size: 21rpx; opacity: .8; }
.create { margin: 0; padding: 0 23rpx; color: #1769d2; border: 0; border-radius: 18rpx; background: #fff; font-size: 22rpx; }
.tabs { white-space: nowrap; background: #fff; }
.tab-row { display: flex; padding: 18rpx 22rpx; gap: 12rpx; }
.tab-row text { padding: 12rpx 22rpx; color: #718197; border-radius: 99rpx; background: #f1f4f8; font-size: 21rpx; }
.tab-row text.active { color: #1769d2; background: #e8f2ff; font-weight: 650; }
.content { padding: 22rpx; }
.card { border: 1rpx solid #e5ebf2; border-radius: 22rpx; background: #fff; box-shadow: 0 8rpx 26rpx rgba(28, 68, 105, .05); }
.order { margin-bottom: 18rpx; padding: 24rpx; }
.head { display: flex; align-items: center; gap: 14rpx; }
.device-icon { display: flex; width: 58rpx; height: 58rpx; align-items: center; justify-content: center; color: #1769d2; border-radius: 17rpx; background: #eaf3ff; font-weight: 700; }
.grow { flex: 1; min-width: 0; }
.device, .no, .location, .description { display: block; }
.device { font-size: 28rpx; font-weight: 680; }
.no { margin-top: 4rpx; color: #9aa5b2; font-size: 18rpx; }
.location { margin-top: 18rpx; color: #42627e; font-size: 22rpx; }
.description { margin-top: 12rpx; color: #748294; font-size: 21rpx; line-height: 1.55; }
.foot { display: flex; justify-content: space-between; margin-top: 18rpx; padding-top: 15rpx; color: #98a2af; border-top: 1rpx solid #edf1f5; font-size: 18rpx; }
.overdue { color: #d34a4a; }
.empty { display: flex; min-height: 420rpx; align-items: center; justify-content: center; color: #8793a2; flex-direction: column; }
.empty-icon { margin-bottom: 12rpx; color: #20a472; font-size: 48rpx; }
</style>

