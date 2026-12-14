<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import {
  listDormRooms,
  resultTone,
  roomSummary,
  type RoomWithCheck,
} from "@plugins/edu/miniprogram/src/api/eduDormCheck";

const building = ref("");
const classId = ref("");
const dutyId = ref("");
const loading = ref(false);
const error = ref("");
const filter = ref<"all" | "pending" | "issue">("all");
const rows = ref<RoomWithCheck[]>([]);
const filters = [
  { key: "all" as const, label: "全部" },
  { key: "pending" as const, label: "未查" },
  { key: "issue" as const, label: "异常" },
];

const filtered = computed(() => {
  if (filter.value === "pending") return rows.value.filter((row) => !row.check);
  if (filter.value === "issue")
    return rows.value.filter(
      (row) => row.check && row.check.result !== "全部在寝",
    );
  return rows.value;
});

const pendingCount = computed(
  () => rows.value.filter((row) => !row.check).length,
);

onLoad((options) => {
  classId.value = String(options?.class_id || "");
  dutyId.value = String(options?.duty_id || "");
  building.value = decodeURIComponent(String(options?.building || ""));
  uni.setNavigationBarTitle({ title: building.value || "房间列表" });
});

async function refresh() {
  if (!building.value || loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    rows.value = (await listDormRooms(building.value, classId.value, dutyId.value)).items;
  } catch (e) {
    rows.value = [];
    error.value = e instanceof Error ? e.message : "房间加载失败";
  } finally {
    loading.value = false;
  }
}
onShow(refresh);
function openRoom(row: RoomWithCheck) {
  uni.navigateTo({
    url: `/pages/dorm-check-submit/index?room_id=${row.room_id}&class_id=${classId.value}&duty_id=${dutyId.value}`,
  });
}

function roomLabel(row: RoomWithCheck) {
  return roomSummary(row.check);
}
</script>

<template>
  <view class="page-shell">
    <view v-if="loading" class="card">正在加载…</view>
    <view v-if="error" class="card" @tap="refresh">{{ error }} · 点击重试</view>
    <view class="card hero">
      <text class="title-md">{{ building }}</text>
      <text v-if="pendingCount" class="pending"
        >还有 {{ pendingCount }} 间未查</text
      >
    </view>

    <view class="chips">
      <text
        v-for="item in filters"
        :key="item.key"
        class="chip"
        :class="{ active: filter === item.key }"
        @tap="filter = item.key"
        >{{ item.label }}</text
      >
    </view>

    <view class="grid">
      <view
        v-for="row in filtered"
        :key="row.room_id"
        class="room pressable"
        :class="resultTone(row.check?.result)"
        @tap="openRoom(row)"
      >
        <text class="no">{{ row.room }}</text>
        <text class="state">{{ roomLabel(row) }}</text>
        <text class="who">{{
          row.occupants.map((item) => item.student_name).join("、")
        }}</text>
      </view>
    </view>
    <view v-if="!loading && !error && !filtered.length" class="empty muted"
      >没有符合筛选的房间</view
    >
  </view>
</template>

<style scoped lang="scss">
.hero .hint {
  display: block;
  margin-top: 8rpx;
  color: #7a8699;
  font-size: 22rpx;
  line-height: 1.5;
}
.pending {
  display: block;
  margin-top: 10rpx;
  color: #d37b0c;
  font-size: 24rpx;
}
.chips {
  display: flex;
  gap: 12rpx;
  margin: 20rpx 0 8rpx;
}
.chip {
  padding: 10rpx 22rpx;
  color: #607086;
  background: #fff;
  border-radius: 999rpx;
  font-size: 24rpx;
}
.chip.active {
  color: #1769e0;
  background: #eaf2ff;
  font-weight: 650;
}
.grid {
  display: flex;
  flex-wrap: wrap;
  gap: 14rpx;
  margin-top: 16rpx;
}
.room {
  display: flex;
  width: calc((100% - 28rpx) / 3);
  flex-direction: column;
  padding: 18rpx 12rpx;
  background: #fff;
  border: 2rpx solid #edf0f4;
  border-radius: 18rpx;
}
.room.pending {
  border-color: #f0d2a0;
  background: #fff8ee;
}
.room.ok {
  border-color: #c8ead8;
  background: #f3fbf6;
}
.room.issue {
  border-color: #f3c4c1;
  background: #fff5f4;
}
.no {
  font-size: 30rpx;
  font-weight: 700;
}
.state {
  margin-top: 6rpx;
  font-size: 20rpx;
  color: #607086;
}
.room.pending .state {
  color: #d37b0c;
}
.room.ok .state {
  color: #15945f;
}
.room.issue .state {
  color: #d4534b;
}
.who {
  margin-top: 4rpx;
  color: #9ca5b1;
  font-size: 18rpx;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.empty {
  padding: 48rpx 0;
  text-align: center;
}
</style>
