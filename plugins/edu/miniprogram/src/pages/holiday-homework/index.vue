<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  listBatches,
  openAssignmentAttachment,
  tracking,
  type Batch,
  type Student,
} from "@plugins/edu/miniprogram/src/api/eduHolidayHomework";
const batches = ref<Batch[]>([]),
  batchId = ref("");
const rows = ref<Student[]>([]),
  loading = ref(false),
  error = ref("");
const onlyAlerts = ref(false),
  classId = ref("");
const batch = computed(() => batches.value.find((b) => b.id === batchId.value));
const classes = computed(() => batch.value?.classes || []);
const visible = computed(() =>
  rows.value.filter(
    (r) =>
      (!classId.value || r.class_id === classId.value) &&
      (!onlyAlerts.value || r.alert),
  ),
);
let serial = 0;
async function loadBoard() {
  const ticket = ++serial;
  loading.value = true;
  error.value = "";
  rows.value = [];
  try {
    if (batchId.value) {
      const data = await tracking("teacher", batchId.value);
      if (ticket === serial) rows.value = data.items;
    }
  } catch (e) {
    if (ticket === serial) error.value = (e as Error).message;
  } finally {
    if (ticket === serial) loading.value = false;
  }
}
async function reload() {
  loading.value = true;
  error.value = "";
  rows.value = [];
  try {
    batches.value = await listBatches("teacher");
    if (!batches.value.some((b) => b.id === batchId.value))
      batchId.value = batches.value[0]?.id || "";
    classId.value = "";
    await loadBoard();
  } catch (e) {
    error.value = (e as Error).message;
    loading.value = false;
    batches.value = [];
  }
}
function batchChange(e: { detail: { value: string | number } }) {
  batchId.value = batches.value[Number(e.detail.value)]?.id || "";
  classId.value = "";
  void loadBoard();
}
function classChange(e: { detail: { value: string | number } }) {
  classId.value = classes.value[Number(e.detail.value) - 1]?.value || "";
}
function openStudent(row: Student) {
  uni.navigateTo({
    url: `/pages/holiday-homework-detail/index?batch_id=${batchId.value}&student_id=${row.student_id}&mode=teacher`,
  });
}
onShow(reload);
</script>
<template>
  <view class="page-shell">
    <view v-if="error" class="card"
      ><text class="danger">{{ error }}</text
      ><button size="mini" @tap="reload">重新加载</button></view
    >
    <view v-if="loading" class="card">加载中…</view>
    <view v-else-if="!error && !batches.length" class="card"
      >暂无布置给任职班级的假期作业</view
    >
    <template v-if="batch && !error">
      <view class="card">
        <picker
          :range="batches"
          range-key="title"
          :value="batches.findIndex((b) => b.id === batchId)"
          :disabled="loading"
          @change="batchChange"
          ><view class="heading">{{ batch.title }} ▾</view></picker
        >
        <view class="muted"
          >{{ batch.start_date }} 至 {{ batch.end_date }} · 每日
          {{ batch.deadline }} 截止</view
        >
        <view v-if="batch.assignment" class="assignment">{{ batch.assignment }}</view>
        <button
          v-for="file in batch.attachments"
          :key="file.id"
          size="mini"
          @tap="openAssignmentAttachment(file)"
        >{{ file.name }}</button>
      </view>
      <view class="card">
        <picker
          :range="['全部班级', ...classes.map((c) => c.label)]"
          @change="classChange"
          ><view
            >{{
              classes.find((c) => c.value === classId)?.label || "全部班级"
            }}
            ▾</view
          ></picker
        >
        <view class="filter" @tap="onlyAlerts = !onlyAlerts"
          >{{ onlyAlerts ? "☑" : "☐" }} 仅看连续未交达到
          {{ batch.alert_days }} 天</view
        >
        <view class="muted"
          >共 {{ visible.length }} 人 · 按连续未交天数排序</view
        >
        <view
          v-for="row in visible"
          :key="row.student_id"
          class="row"
          @tap="openStudent(row)"
        >
          <view
            ><text class="heading">{{ row.student_name }}</text
            ><view class="muted"
              >{{ row.class_name }} · {{ row.student_no }}</view
            ><view class="muted"
              >已交 {{ row.submitted_count }} 天 · 未交
              {{ row.missed_count }} 天</view
            ></view
          >
          <text :class="row.alert ? 'danger' : 'muted'"
            >连续未交 {{ row.streak }} 天 ›</text
          >
        </view>
        <view v-if="!loading && !visible.length" class="muted"
          >暂无符合条件的学生</view
        >
      </view>
    </template>
  </view>
</template>
<style scoped>
.heading {
  font-size: 32rpx;
  font-weight: 600;
}
.muted {
  color: #8793a4;
  font-size: 25rpx;
  margin-top: 12rpx;
}
.danger {
  color: #e34d59;
}
.assignment {
  white-space: pre-wrap;
  margin-top: 24rpx;
  line-height: 1.6;
}
.row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 24rpx 0;
  border-bottom: 1rpx solid #edf0f5;
}
.filter {
  padding: 24rpx 0;
}
</style>
