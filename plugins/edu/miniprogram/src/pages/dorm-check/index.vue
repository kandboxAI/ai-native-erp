<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import {
  listDormRooms, getDormContexts, type DormDuty,
  buildingSummaries,
  type BuildingSummary,
} from "@plugins/edu/miniprogram/src/api/eduDormCheck";
import { friendlyDate } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";

const rows = ref<BuildingSummary[]>([]);
const date = ref("");
const classId = ref("");
const dutyId = ref("");
const duties = ref<DormDuty[]>([]);
const selectedDuty = computed(() => duties.value.find(item => item.id === dutyId.value));
const dutyNames = computed(() => selectedDuty.value?.teachers.map(item => item.name).join('、') || '');
const formatTime = (value: string) => value.replace("T", " ").slice(0, 16);
const loading = ref(false);
const error = ref("");
onLoad((options) => {
  classId.value = String(options?.class_id || "");
});

const totals = computed(() =>
  rows.value.reduce(
    (acc, item) => ({
      should: acc.should + item.should,
      checked: acc.checked + item.checked,
      pending: acc.pending + item.pending,
      issue: acc.issue + item.issue,
    }),
    { should: 0, checked: 0, pending: 0, issue: 0 },
  ),
);

async function refresh() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const context = await getDormContexts();
    duties.value = context.duties;
    dutyId.value = context.default_duty_id || "";
    if (!dutyId.value && !context.can_standard) { rows.value = []; throw new Error("暂无查寝任务"); }
    const data = await listDormRooms("", dutyId.value ? "" : classId.value, dutyId.value);
    date.value = data.date;
    rows.value = buildingSummaries(data.items);
  } catch (e) {
    rows.value = [];
    error.value = e instanceof Error ? e.message : "查寝楼栋加载失败";
  } finally {
    loading.value = false;
  }
}
onShow(refresh);

function openBuilding(item: BuildingSummary) {
  uni.navigateTo({
    url: `/pages/dorm-check-rooms/index?building=${encodeURIComponent(item.building)}&class_id=${dutyId.value ? '' : classId.value}&duty_id=${dutyId.value}`,
  });
}

function statusText(item: BuildingSummary) {
  const parts: string[] = [];
  if (item.pending) parts.push(`${item.pending} 间未查`);
  if (item.issue) parts.push(`${item.issue} 间异常`);
  return parts.join(" · ") || "已查完";
}
</script>

<template>
  <view class="page-shell">
    <view v-if="selectedDuty && !loading && !error" class="card">
      <view class="duty-info">
        <text>值班老师：{{ dutyNames }}</text>
        <text>{{ formatTime(selectedDuty.starts_at) }} 至 {{ formatTime(selectedDuty.ends_at) }}</text>
        <text>本校当日应查学生 · 值班老师共享查寝进度</text>
      </view>
    </view>
    <view v-if="loading" class="card">正在加载…</view>
    <view v-if="error" class="card" @tap="refresh">{{ error }} · 点击重试</view>
    <view v-if="!loading && !error && !rows.length" class="card"
      >当前范围内暂无在住宿舍</view
    >
    <view class="card hero">
      <text class="kicker">宿舍查寝</text>
      <text class="title-md"
        >{{ date ? friendlyDate(date) : "今天" }} 按房间登记</text
      >
      <view class="hero-stats">
        <view
          ><text class="num">{{ totals.should }}</text
          ><text>应查</text></view
        >
        <view
          ><text class="num">{{ totals.checked }}</text
          ><text>已查</text></view
        >
        <view
          ><text class="num warn">{{ totals.pending }}</text
          ><text>未查</text></view
        >
        <view
          ><text class="num issue">{{ totals.issue }}</text
          ><text>异常</text></view
        >
      </view>
    </view>

    <view
      v-for="item in rows"
      :key="item.building"
      class="card building pressable"
      @tap="openBuilding(item)"
    >
      <view class="row between">
        <text class="title-md">{{ item.building }}</text>
        <text
          class="status"
          :class="{ pending: item.pending, issue: item.issue }"
          >{{ statusText(item) }}</text
        >
      </view>
      <view class="stats">
        <view
          ><text class="val">{{ item.should }}</text
          ><text>房间</text></view
        >
        <view
          ><text class="val">{{ item.checked }}</text
          ><text>已查</text></view
        >
        <view
          ><text class="val ok">{{ item.ok }}</text
          ><text>正常</text></view
        >
        <view
          ><text class="val issue">{{ item.issue }}</text
          ><text>异常</text></view
        >
      </view>
      <text class="enter">查看房间明细 ›</text>
    </view>
  </view>
</template>

<style scoped lang="scss">
.hero .kicker {
  display: block;
  color: #7a8699;
  font-size: 22rpx;
}
.hero .title-md {
  display: block;
  margin-top: 8rpx;
}
.hero .hint {
  display: block;
  margin-top: 10rpx;
  color: #7a8699;
  font-size: 22rpx;
  line-height: 1.5;
}
.hero-stats {
  display: flex;
  justify-content: space-between;
  margin-top: 22rpx;
  padding: 18rpx 8rpx;
  background: #f6f8fb;
  border-radius: 18rpx;
}
.hero-stats view {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  color: #8b95a4;
  font-size: 20rpx;
}
.num {
  margin-bottom: 4rpx;
  color: #18253a;
  font-size: 34rpx;
  font-weight: 700;
}
.num.warn {
  color: #d37b0c;
}
.num.issue {
  color: #d4534b;
}
.building {
  margin-top: 18rpx;
}
.status {
  color: #15945f;
  font-size: 24rpx;
}
.status.pending {
  color: #d37b0c;
}
.status.issue {
  color: #d4534b;
}
.stats {
  display: flex;
  justify-content: space-between;
  margin-top: 18rpx;
  padding: 16rpx 8rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.stats view {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  color: #8b95a4;
  font-size: 20rpx;
}
.val {
  margin-bottom: 4rpx;
  color: #18253a;
  font-size: 30rpx;
  font-weight: 700;
}
.val.ok {
  color: #15945f;
}
.val.issue {
  color: #d4534b;
}
.enter {
  display: block;
  margin-top: 16rpx;
  color: #1769e0;
  font-size: 24rpx;
  text-align: right;
}
</style>

<style scoped>
.duty-info { display: flex; flex-direction: column; gap: 10rpx; width: 100%; color: #64748b; font-size: 24rpx; line-height: 1.6; }
</style>
