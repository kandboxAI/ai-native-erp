<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import StatusBadge from "@plugins/edu/miniprogram/src/pages/attendance/shared/components/StatusBadge.vue";
import { listManagedRepairOrders, repairStatusLabel, type RepairOrder } from "@plugins/edu/miniprogram/src/api/eduRepairOrder";

const loading = ref(false);
const rows = ref<RepairOrder[]>([]);
const active = ref("open");
const targetId = ref("");
const targetHandled = ref(false);
const visible = computed(() => rows.value.filter((item) => active.value === "all" || (active.value === "open" ? !["completed", "cancelled", "rejected", "scrapped"].includes(item.status_code) : item.status_code === active.value)));
const pending = computed(() => rows.value.filter((item) => item.status_code === "pending").length);
const overdue = computed(() => rows.value.filter((item) => item.overdue).length);

async function load() { loading.value = true; try { rows.value = (await listManagedRepairOrders({ page: 1, page_size: 100 })).items; if (targetId.value && !targetHandled.value) { targetHandled.value = true; uni.navigateTo({ url: `/pages/repair-detail/index?id=${targetId.value}&mode=handle` }); } } catch (error: any) { uni.showToast({ title: error?.message || "工单加载失败", icon: "none" }); } finally { loading.value = false; } }
function openOrder(item: RepairOrder) { uni.navigateTo({ url: `/pages/repair-detail/index?id=${item.id}&mode=handle` }); }
onLoad((options) => { targetId.value = String(options?.id || ""); });
onShow(load);

function open(id: string) {
  uni.navigateTo({ url: `/pages/repair-detail/index?id=${id}&mode=handle` });
}
</script>

<template>
  <view class="page">
    <view class="hero"><view><text class="title">报修处理</text><text class="sub">后勤科维修工作台</text></view><view class="metrics"><view><strong>{{ pending }}</strong><text>待受理</text></view><view><strong>{{ overdue }}</strong><text>已逾期</text></view></view></view>
    <view class="tabs"><text v-for="item in [{v:'open',l:'待处理'},{v:'pending_acceptance',l:'待验收'},{v:'completed',l:'已完成'},{v:'all',l:'全部'}]" :key="item.v" :class="{active:active===item.v}" @tap="active=item.v">{{ item.l }}</text></view>
    <view class="content">
      <view v-if="loading" class="empty">正在加载…</view>
      <view v-for="item in visible" v-else :key="item.id" class="card" @tap="open(item.id)">
        <view class="head"><view class="grow"><text class="device">{{ item.device_name }}</text><text class="no">{{ item.order_no }} · {{ item.reporter_name_snapshot }}</text></view><StatusBadge :status="repairStatusLabel(item.status_code)" /></view>
        <text class="location">{{ [item.campus_name,item.building_name,item.room_name,item.location_detail].filter(Boolean).join(' · ') }}</text>
        <text class="desc">{{ item.fault_description }}</text>
        <view class="foot"><text>{{ item.handler_name || '待受理' }}</text><text :class="{danger:item.overdue}">{{ item.overdue ? '已逾期' : '处理工单 ›' }}</text></view>
      </view>
      <view v-if="!loading && !visible.length" class="empty">暂无相关工单</view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.page{min-height:100vh;color:#20364d;background:#f3f6fa}.hero{display:flex;align-items:center;justify-content:space-between;padding:36rpx 30rpx;color:#fff;background:linear-gradient(145deg,#174f9f,#237bd1)}.title,.sub{display:block}.title{font-size:40rpx;font-weight:750}.sub{margin-top:8rpx;font-size:21rpx;opacity:.78}.metrics{display:flex;gap:14rpx}.metrics view{display:flex;width:86rpx;height:86rpx;align-items:center;justify-content:center;border:1rpx solid rgba(255,255,255,.28);border-radius:20rpx;background:rgba(255,255,255,.12);flex-direction:column}.metrics strong{font-size:30rpx}.metrics text{font-size:17rpx;opacity:.78}.tabs{display:flex;padding:14rpx;background:#fff}.tabs text{flex:1;padding:15rpx 4rpx;color:#748397;text-align:center;border-radius:14rpx;font-size:21rpx}.tabs .active{color:#1769d2;background:#eaf3ff;font-weight:650}.content{padding:22rpx}.card{margin-bottom:18rpx;padding:24rpx;border:1rpx solid #e5ebf2;border-radius:22rpx;background:#fff}.head{display:flex;align-items:center}.grow{flex:1}.device,.no,.location,.desc{display:block}.device{font-size:28rpx;font-weight:680}.no{margin-top:5rpx;color:#98a2af;font-size:18rpx}.location{margin-top:17rpx;color:#42627e;font-size:22rpx}.desc{margin-top:10rpx;color:#738195;font-size:21rpx;line-height:1.5}.foot{display:flex;justify-content:space-between;margin-top:17rpx;padding-top:15rpx;color:#8996a6;border-top:1rpx solid #edf1f5;font-size:19rpx}.danger{color:#d34a4a}.empty{display:flex;min-height:400rpx;align-items:center;justify-content:center;color:#8793a2}
</style>
