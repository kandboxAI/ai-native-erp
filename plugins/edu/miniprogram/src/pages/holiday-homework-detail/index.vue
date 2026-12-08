<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  tracking,
  dayRecord,
  statusText,
  type Student,
  type RecordDetail,
  type Mode,
} from "@plugins/edu/miniprogram/src/api/eduHolidayHomework";
const batchId = ref(""),
  studentId = ref(""),
  mode = ref<Mode>("teacher");
const student = ref<Student>(),
  day = ref(""),
  detail = ref<RecordDetail>();
const loading = ref(false),
  error = ref("");
const days = computed(() =>
  Object.keys(student.value?.days || {})
    .sort()
    .reverse(),
);
let serial = 0;
async function selectDay(value: string) {
  day.value = value;
  detail.value = undefined;
  error.value = "";
  const ticket = ++serial;
  loading.value = true;
  try {
    const data = await dayRecord(
      mode.value,
      batchId.value,
      studentId.value,
      value,
    );
    if (ticket === serial) detail.value = data;
  } catch (e) {
    if (ticket === serial) error.value = (e as Error).message;
  } finally {
    if (ticket === serial) loading.value = false;
  }
}
async function reload() {
  loading.value = true;
  error.value = "";
  student.value = undefined;
  detail.value = undefined;
  try {
    const data = await tracking(mode.value, batchId.value);
    student.value = data.items.find((r) => r.student_id === studentId.value);
    if (!student.value) throw Error("学生不存在或无权查看");
    const available = days.value.filter(
      (d) => student.value?.days[d]?.status !== "future",
    );
    if (available.length) await selectDay(available[0]!);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
function callGuardian() {
  if (detail.value?.mobile)
    uni.makePhoneCall({ phoneNumber: detail.value.mobile });
}
onLoad((options) => {
  batchId.value = String(options?.batch_id || "");
  studentId.value = String(options?.student_id || "");
  mode.value = options?.mode === "family" ? "family" : "teacher";
  void reload();
});
</script>
<template>
  <view class="page-shell">
    <view v-if="error" class="card"
      ><text class="danger">{{ error }}</text
      ><button size="mini" @tap="reload">重新加载</button></view
    >
    <view v-if="student" class="card"
      ><view class="heading">{{ student.student_name }}</view
      ><view class="muted"
        >{{ student.class_name }} · {{ student.student_no }}</view
      ><view :class="student.alert ? 'danger' : 'muted'"
        >连续未交 {{ student.streak }} 天 · 已交
        {{ student.submitted_count }} 天</view
      ><view v-if="detail?.guardian_name" class="muted" @tap="callGuardian"
        >{{ detail.guardian_name }}（{{ detail.relation }}）{{
          detail.mobile
        }}
        ☎</view
      ></view
    >
    <view v-if="student" class="card"
      ><view class="heading">每日记录</view
      ><scroll-view scroll-y class="history"
        ><view
          v-for="date in days"
          :key="date"
          class="row"
          @tap="student.days[date]?.status !== 'future' && selectDay(date)"
          ><text>{{ date }} {{ date === day ? "●" : "" }}</text
          ><text
            :class="
              student.days[date]?.status === 'missed' ? 'danger' : 'muted'
            "
            >{{ statusText(student.days[date]?.status) }}
            {{ student.days[date]?.photo_count || "" }}</text
          ></view
        ></scroll-view
      ></view
    >
    <view v-if="loading" class="card">加载中…</view>
    <view v-else-if="detail && !error" class="card"
      ><view class="heading">{{ day }}</view
      ><template v-if="detail.record"
        ><view class="muted">上传时间 {{ detail.record.submitted_at }}</view
        ><view class="muted">{{
          detail.record.source === "parent"
            ? "家长代传"
            : detail.record.source === "student"
              ? "学生上传"
              : "教师代传"
        }}</view
        ><view class="note">{{ detail.record.note }}</view
        ><image
          v-for="(photo, i) in detail.record.photos"
          :key="i"
          :src="photo"
          mode="widthFix"
          class="photo" /></template
      ><view v-else class="muted">当日尚未上传</view></view
    >
  </view>
</template>
<style scoped>
.primary {
  background: #2563aa;
  color: #fff;
}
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
.row {
  display: flex;
  justify-content: space-between;
  padding: 24rpx 0;
  border-bottom: 1rpx solid #edf0f5;
}
.history {
  max-height: 520rpx;
}
.photo {
  width: 100%;
  margin-top: 20rpx;
}
.note {
  white-space: pre-wrap;
  margin-top: 20rpx;
}
</style>
