<script setup lang="ts">
import { ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import DutyReviewTasks from "@plugins/edu/miniprogram/src/components/DutyReviewTasks.vue";
import {
  dutyOptions,
  dutyBoard,
  type DutyBoard,
  type DutyClass,
  type SlotView,
} from "@plugins/edu/miniprogram/src/api/eduDutyEight";

const board = ref<DutyBoard | null>(null);
const classes = ref<DutyClass[]>([]);
const classId = ref("");
const reviewTaskId = ref("");
const loading = ref(false);
const error = ref("");
const refreshVersion = ref(0);
onLoad((options) => {
  classId.value = String(options?.class_id || "");
  reviewTaskId.value = String(options?.review_task_id || "");
});
let requestNo = 0;
async function refresh() {
  const no = ++requestNo;
  loading.value = true;
  error.value = "";
  try {
    const options = await dutyOptions();
    if (no !== requestNo) return;
    classes.value = options.classes;
    if (!classes.value.some((c) => c.value === classId.value))
      classId.value = classes.value[0]?.value || "";
    if (!classId.value) throw new Error("暂无有效班主任任职班级");
    // 单项详情只读取本人待办，不依赖今日看板的数据加载。
    const data = reviewTaskId.value ? null : await dutyBoard(classId.value);
    if (no === requestNo) {
      board.value = data;
      refreshVersion.value++;
    }
  } catch (e) {
    if (no === requestNo) {
      board.value = null;
      error.value = e instanceof Error ? e.message : "八到记录加载失败";
    }
  } finally {
    if (no === requestNo) loading.value = false;
  }
}
onShow(refresh);
function changeClass(e: { detail: { value: string | number } }) {
  classId.value = classes.value[Number(e.detail.value)]?.value || "";
  board.value = null;
  refresh();
}
function tone(status: SlotView["status"]) {
  return status === "done"
    ? "ok"
    : status === "late"
      ? "late"
      : status === "missed"
        ? "miss"
        : status === "open"
          ? "open"
          : "wait";
}
function openSlot(slot: SlotView) {
  if (!board.value || loading.value) return;
  if (slot.mode === "biz") {
    if (slot.linkUrl)
      uni.navigateTo({
        url:
          slot.key === "dorm"
            ? `${slot.linkUrl}?class_id=${board.value.class_id}`
            : slot.linkUrl,
      });
    else uni.showToast({ title: "该事项暂未配置入口", icon: "none" });
    return;
  }
  uni.navigateTo({
    url: `/pages/duty-eight-punch/index?slot=${slot.key}&class_id=${board.value.class_id}`,
  });
}
</script>

<template>
  <view class="page-shell">
    <picker
      v-if="classes.length > 1"
      :range="classes"
      range-key="label"
      @change="changeClass"
    >
      <view class="card"
        >班级：{{ classes.find((c) => c.value === classId)?.label }} ▾</view
      >
    </picker>
    <view v-if="loading" class="card">正在加载…</view>
    <view v-if="error" class="card" @tap="refresh">{{ error }} · 点击重试</view>
    <view v-if="board" class="card hero">
      <text class="kicker">一天八到</text>
      <text class="title-md">{{ board.class_name }} · {{ board.teacher }}</text>
      <view class="progress">
        <text class="num">{{ board.done }}/{{ board.total }}</text>
        <text>今日已完成</text>
      </view>
    </view>
    <view
      v-for="slot in board?.slots || []"
      :key="slot.key"
      class="card slot pressable"
      :class="tone(slot.status)"
      @tap="openSlot(slot)"
    >
      <view class="row between">
        <text class="seq">{{ slot.seq }}</text>
        <view class="grow">
          <text class="name">{{ slot.title }}</text>
          <text class="meta">{{ slot.time }} · {{ slot.place }}</text>
        </view>
        <text class="state">{{ slot.statusText }}</text>
      </view>
      <text class="desc">{{ slot.desc }}</text>
      <text class="desc">{{ slot.evidence }}</text>
    </view>
    <DutyReviewTasks
      v-if="classId"
      :class-id="classId"
      :refresh-version="refreshVersion"
      :task-id="reviewTaskId"
    />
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
.progress {
  display: flex;
  align-items: baseline;
  gap: 12rpx;
  margin-top: 18rpx;
  color: #7a8699;
  font-size: 22rpx;
}
.num {
  color: #1769e0;
  font-size: 40rpx;
  font-weight: 700;
}
.slot {
  margin-top: 16rpx;
  border: 2rpx solid transparent;
}
.slot.open {
  border-color: #cfe2fa;
}
.slot.ok {
  border-color: #c8ead8;
}
.slot.late {
  border-color: #f0d2a0;
}
.slot.miss {
  border-color: #f3c4c1;
}
.seq {
  display: flex;
  width: 48rpx;
  height: 48rpx;
  margin-right: 14rpx;
  align-items: center;
  justify-content: center;
  color: #39485f;
  background: #eef2f7;
  border-radius: 14rpx;
  font-size: 22rpx;
  font-weight: 700;
}
.name {
  display: block;
  font-size: 30rpx;
  font-weight: 700;
}
.meta,
.desc {
  display: block;
  color: #7a8699;
  font-size: 22rpx;
}
.meta {
  margin-top: 4rpx;
}
.desc {
  margin-top: 10rpx;
  line-height: 1.45;
}
.state {
  margin-left: 12rpx;
  font-size: 22rpx;
  font-weight: 650;
  white-space: nowrap;
}
.slot.ok .state {
  color: #15945f;
}
.slot.late .state {
  color: #d37b0c;
}
.slot.miss .state {
  color: #d4534b;
}
.slot.open .state {
  color: #1769e0;
}
</style>
