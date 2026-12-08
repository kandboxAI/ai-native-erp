<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { getMyPatrolRecords, type PatrolRecord } from "@plugins/edu/miniprogram/src/api/eduPatrol";
import { getElevatorCycles, type ElevatorCycle } from "@plugins/edu/miniprogram/src/api/eduPatrol";
import ElevatorHazardPanel from "@plugins/edu/miniprogram/src/components/ElevatorHazardPanel.vue";
import { appStore } from "@/store/app";

const student = ref(false);
onLoad(options => { student.value = options?.student === "1"; });
const loading = ref(false);
const rows = ref<PatrolRecord[]>([]);
const mode = ref("daily"), cycles = ref<ElevatorCycle[]>([]), total = ref(0), page = ref(1);
const canHazards = computed(() => appStore.state.account?.permissions.includes("patrol_hazard:list"));

async function load() {
  if (mode.value === "hazard") return;
  loading.value = true;
  try {
    if (mode.value === "cycle") {
      const data = await getElevatorCycles({ mine: true, page: page.value, page_size: 20 });
      cycles.value = page.value === 1 ? data.list : [...cycles.value, ...data.list]; total.value = data.total;
    } else rows.value = (await getMyPatrolRecords({ page: 1, page_size: 100 }, student.value)).list;
  } catch (error) {
    uni.showToast({
      title: error instanceof Error ? error.message : "巡查记录加载失败",
      icon: "none",
    });
  } finally {
    loading.value = false;
  }
}
function changeMode(value: string) { mode.value = value; page.value = 1; load(); }
async function more() { page.value++; await load(); }
function cycleDetail(id: string) { uni.navigateTo({ url: `/pages/patrol-record-detail/index?id=${encodeURIComponent(id)}&cycle=1` }); }

function openDetail(id: string) {
  uni.navigateTo({ url: `/pages/patrol-record-detail/index?id=${id}${student.value ? "&student=1" : ""}` });
}

onShow(load);
</script>

<template>
  <view class="page-shell records-page">
    <view v-if="!student" class="tabs"><text :class="{active:mode==='daily'}" @click="changeMode('daily')">巡查 / 日管控</text><text :class="{active:mode==='cycle'}" @click="changeMode('cycle')">周 / 月检查</text><text v-if="canHazards" :class="{active:mode==='hazard'}" @click="changeMode('hazard')">隐患登记</text></view>
    <ElevatorHazardPanel v-if="mode==='hazard'" />
    <template v-else-if="mode==='cycle'">
      <view v-for="cycle in cycles" :key="cycle.id" class="card record-card" @click="cycleDetail(cycle.id)"><text class="point">{{ cycle.elevator_name }} · {{ cycle.inspection_type_label }}</text><text class="time">{{ cycle.inspection_date }}　{{ cycle.status_label }}</text><text class="time">查看详情 ›</text></view>
      <view v-if="!cycles.length && !loading" class="empty">暂无周月检查</view><button v-if="cycles.length<total" :loading="loading" @click="more">加载更多</button>
    </template>
    <template v-else>
    <view v-if="loading" class="empty">正在加载…</view>
    <view v-else-if="!rows.length" class="empty">暂无巡查记录</view>
    <view
      v-for="row in rows"
      :key="row.id"
      class="card record-card"
      @click="openDetail(row.id)"
    >
      <view class="row between"
        ><text class="point">{{ row.elevator?.elevator_name || row.point_name }}</text
        ><text
          class="status"
          :class="{ danger: row.result_code === 'abnormal' }"
          >{{ row.elevator?.voided_at ? "已作废" : row.result_label }}</text
        ></view
      >
      <text class="time">{{ row.checked_at }}</text>
      <text v-if="row.elevator" class="time">检查日期 {{ row.elevator.inspection_date }}</text>
      <view class="meta"
        ><text :class="{ warning: row.range_status_code === 'outside' }"
          >{{ row.range_status_label }} · {{ row.distance_m }} 米</text
        ><text>查看详情 ›</text></view
      >
    </view>
    </template>
  </view>
</template>

<style scoped lang="scss">
.tabs{display:flex;gap:24rpx;margin-bottom:24rpx;font-size:24rpx}.tabs text{padding:16rpx 0}.tabs .active{color:#1769c5;border-bottom:3rpx solid #1769c5}
.records-page {
  padding-bottom: 36rpx;
}
.empty {
  padding: 120rpx 0;
  color: #8a96a6;
  text-align: center;
}
.record-card {
  margin-bottom: 18rpx;
}
.point {
  font-size: 27rpx;
  font-weight: 700;
}
.status {
  padding: 6rpx 13rpx;
  color: #13794c;
  background: #e7f8ef;
  border-radius: 99rpx;
  font-size: 18rpx;
}
.status.danger {
  color: #bd2938;
  background: #fff0f1;
}
.time {
  display: block;
  margin-top: 11rpx;
  color: #65758a;
  font-size: 21rpx;
}
.meta {
  display: flex;
  justify-content: space-between;
  margin-top: 16rpx;
  padding-top: 15rpx;
  color: #8491a2;
  border-top: 1rpx solid #edf0f4;
  font-size: 19rpx;
}
.warning {
  color: #b56d08;
}
</style>
