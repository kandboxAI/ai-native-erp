<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import { appStore, bootstrapStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
import { isHomeroomTeacher } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";
import {
  hygieneOptions,
  hygieneStudents,
  todayHygiene,
  saveHygiene,
  dateKey,
  type HygieneSlotKey,
  type HygieneSlot,
  type HygieneRecord,
  type Option,
} from "@plugins/edu/miniprogram/src/api/eduHygiene";
import { fileUrl, uploadPhotos } from "@plugins/edu/miniprogram/src/api/eduFile";
bootstrapStore();
const classes = ref<Option[]>([]);
const classId = ref("");
const className = computed(
  () => classes.value.find((c) => c.value === classId.value)?.label || "",
);
const area = computed(
  () =>
    classes.value.find((c) => c.value === classId.value)?.area ||
    "未分配责任区域",
);
const students = ref<Option[]>([]);
const dutyStudentId = ref("");
const studentIndex = computed(() =>
  Math.max(
    0,
    students.value.findIndex((s) => s.value === dutyStudentId.value) + 1,
  ),
);
const studentNames = computed(() => [
  "不指定",
  ...students.value.map((s) => s.label),
]);
const remark = ref("");
const photos = ref<string[]>([]);
const slotKey = ref<HygieneSlotKey>("am");
const HYGIENE_SLOTS = ref<HygieneSlot[]>([]);
const todayRows = ref<HygieneRecord[]>([]);
const day = ref("");
const clock = ref("");
const loading = ref(false);
const saving = ref(false);
const ready = ref(false);
const error = ref("");
let requestedSlot: HygieneSlotKey | "" = "";
let requestedDate = "";
const slot = computed(
  () =>
    HYGIENE_SLOTS.value.find((s) => s.key === slotKey.value) || {
      key: "am",
      label: "早查",
      time: "07:50",
      deadline: "08:30",
    },
);
const currentRecord = computed(
  () => todayRows.value.find((r) => r.slot_key === slotKey.value) || null,
);
const morningLate = computed(
  () =>
    slot.value.key === "am" &&
    (currentRecord.value
      ? currentRecord.value.status === "迟到报备"
      : clock.value > slot.value.deadline),
);
const doneCount = computed(
  () => HYGIENE_SLOTS.value.filter((s) => recordOfSlot(s.key)).length,
);
const recordOfSlot = (key: HygieneSlotKey) =>
  todayRows.value.find((r) => r.slot_key === key) || null;
const studentChange = (e: { detail: { value: string | number } }) => {
  dutyStudentId.value = students.value[Number(e.detail.value) - 1]?.value || "";
};
const classChange = async (e: { detail: { value: string | number } }) => {
  classId.value = classes.value[Number(e.detail.value)]?.value || "";
  remark.value = "";
  photos.value = [];
  dutyStudentId.value = "";
  todayRows.value = [];
  await reloadClass(true);
};
function pickSlot(key: HygieneSlotKey) {
  if (saving.value) return;
  slotKey.value = key;
  const existing = recordOfSlot(key);
  dutyStudentId.value = existing?.duty_student_id || "";
  remark.value = existing?.remark || "";
  photos.value = (existing?.photos || []).map((p) => fileUrl(p.url));
}
async function reloadClass(selectPending = false) {
  if (!classId.value) return;
  loading.value = true;
  error.value = "";
  try {
    const [records, roster] = await Promise.all([
      todayHygiene(classId.value, day.value),
      hygieneStudents(classId.value, day.value),
    ]);
    todayRows.value = records.items;
    students.value = roster;
    if (selectPending) {
      const suggested: HygieneSlotKey =
        clock.value < "12:00" ? "am" : clock.value < "16:00" ? "noon" : "eve";
      const pending = HYGIENE_SLOTS.value.filter((s) => !recordOfSlot(s.key));
      pickSlot(
        pending.find((s) => s.key === suggested)?.key ||
          pending[0]?.key ||
          suggested,
      );
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : "加载失败，请重试";
  } finally {
    loading.value = false;
  }
}
async function reload() {
  if (saving.value || loading.value) return;
  if (appStore.state.currentRole !== "teacher" || !isHomeroomTeacher()) {
    error.value = "仅班主任可使用公共区卫生报备";
    uni.showToast({ title: error.value, icon: "none" });
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    const data = await hygieneOptions();
    classes.value = data.classes;
    HYGIENE_SLOTS.value = data.slots;
    day.value = requestedDate || data.today;
    clock.value = data.server_time;
    if (!classes.value.some((c) => c.value === classId.value))
      classId.value = classes.value[0]?.value || "";
    ready.value = true;
  } catch (e) {
    ready.value = false;
    error.value = e instanceof Error ? e.message : "加载失败，请重试";
  } finally {
    loading.value = false;
  }
  if (ready.value) {
    await reloadClass(!requestedSlot);
    if (requestedSlot) {
      pickSlot(requestedSlot);
      requestedSlot = "";
    }
  }
}
onLoad((options) => {
  classId.value = String(options?.class_id || "");
  requestedDate = String(options?.date || "");
  const key = String(options?.slot_key || "");
  if (key === "am" || key === "noon" || key === "eve") requestedSlot = key;
  void reload();
});
onShow(() => {
  bootstrapStore();
  if (appStore.state.currentRole !== "teacher" || !isHomeroomTeacher()) {
    ready.value = false;
    error.value = "仅班主任可使用公共区卫生报备";
    return;
  }
  if (ready.value && day.value !== dateKey()) void reload();
});
function choosePhotos() {
  if (currentRecord.value || saving.value || photos.value.length >= 6) return;
  uni.chooseImage({
    count: 6 - photos.value.length,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: (result) => {
      photos.value = [...photos.value, ...result.tempFilePaths].slice(0, 6);
    },
  });
}
function removePhoto(index: number) {
  if (!saving.value && !currentRecord.value) photos.value.splice(index, 1);
}
function slotHint() {
  if (currentRecord.value)
    return `${currentRecord.value.status} ${currentRecord.value.reported_at.slice(11, 16)}`;
  return slot.value.deadline
    ? `${slot.value.deadline} 前报备，超时记迟到`
    : `${slot.value.time} 巡查`;
}
async function submit() {
  if (
    saving.value ||
    loading.value ||
    currentRecord.value ||
    !ready.value ||
    error.value
  )
    return;
  if (!classes.value.find((c) => c.value === classId.value)?.area) {
    uni.showToast({ title: "尚未分配责任区域，请联系管理人员", icon: "none" });
    return;
  }
  if (!photos.value.length) {
    uni.showToast({ title: "请先拍摄现场照片", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    await saveHygiene({
      class_id: classId.value,
      date: day.value,
      slot_key: slotKey.value,
      duty_student_id: dutyStudentId.value || null,
      remark: remark.value.trim(),
      photo_ids: await uploadPhotos(photos.value, "hygiene_photo"),
    });
    uni.showToast({ title: "已报备", icon: "success" });
    saving.value = false;
    await reloadClass(true);
  } catch (e) {
    uni.showToast({
      title: e instanceof Error ? e.message : "报备失败，请重试",
      icon: "none",
    });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell hygiene-page">
    <view v-if="error" class="card" @tap="reload">{{ error }}（点击重试）</view>
    <view v-if="loading" class="card">加载中…</view>
    <view class="hero" :class="{ late: morningLate }">
      <view class="hero-icon">卫</view>
      <view>
        <text class="kicker">公共区卫生</text>
        <text class="title">{{ area }}</text>
        <text class="desc"
          >{{ day }} · 今日 {{ doneCount }}/{{ HYGIENE_SLOTS.length }}</text
        >
      </view>
    </view>

    <view class="slots">
      <view
        v-for="item in HYGIENE_SLOTS"
        :key="item.key"
        class="slot pressable"
        :class="{
          active: slotKey === item.key,
          done: recordOfSlot(item.key)?.status === '已报备',
          late: recordOfSlot(item.key)?.status === '迟到报备',
        }"
        @tap="pickSlot(item.key)"
      >
        <text class="slot-name">{{ item.label }}</text>
        <text class="slot-time">{{ item.time }}</text>
        <text class="slot-state">{{
          recordOfSlot(item.key) ? recordOfSlot(item.key)?.status : "待完成"
        }}</text>
      </view>
    </view>

    <view class="card">
      <view class="deadline">
        <text>服务器时间 {{ clock }}</text>
        <text :class="morningLate ? 'warn' : 'ok'">{{ slotHint() }}</text>
      </view>
      <view class="field">
        <text class="field-label">班级</text>
        <picker
          v-if="classes.length > 1"
          :range="classes.map((c) => c.label)"
          :disabled="saving || loading"
          @change="classChange"
          ><view class="readonly">{{ className }} ▾</view></picker
        >
        <view v-else class="readonly">{{ className }}</view>
      </view>
      <view class="field">
        <text class="field-label">指定区域</text>
        <view class="readonly">{{ area }}</view>
      </view>
      <view class="field">
        <text class="field-label">值日生</text>
        <picker
          :range="studentNames"
          :value="studentIndex"
          :disabled="Boolean(currentRecord) || saving"
          @change="studentChange"
          ><view class="input"
            >{{
              currentRecord?.duty_student || studentNames[studentIndex]
            }}
            ▾</view
          ></picker
        >
      </view>
      <view class="field">
        <text class="field-label field-required">现场照片</text>
        <view class="photo-grid">
          <image
            v-for="(src, index) in photos"
            :key="src"
            :src="src"
            class="photo"
            mode="aspectFill"
            @tap="currentRecord ? undefined : removePhoto(index)"
          />
          <view
            v-if="!currentRecord && photos.length < 6"
            class="upload"
            @tap="choosePhotos"
          >
            <text class="plus">＋</text>
            <text>拍照/相册</text>
          </view>
        </view>
      </view>
      <view class="field no-margin">
        <text class="field-label">备注</text>
        <textarea
          v-model="remark"
          :maxlength="5000"
          class="textarea"
          placeholder="选填，如清扫情况"
          :disabled="
            Boolean(currentRecord) ||
            saving ||
            loading ||
            !ready ||
            Boolean(error)
          "
        />
      </view>
    </view>

    <button
      class="btn-primary submit"
      :loading="saving"
      :disabled="
        Boolean(currentRecord) || saving || loading || !ready || Boolean(error)
      "
      @tap="submit"
    >
      {{ currentRecord ? `${slot.label}已报备` : `提交${slot.label}` }}
    </button>
  </view>
</template>

<style scoped lang="scss">
.hygiene-page {
  padding-bottom: 48rpx;
}
.hero {
  display: flex;
  align-items: center;
  gap: 22rpx;
  padding: 31rpx;
  color: #fff;
  background: linear-gradient(135deg, #1c8f62, #136b49);
  border-radius: 28rpx;
}
.hero.late {
  background: linear-gradient(135deg, #d37b0c, #b45a08);
}
.hero-icon {
  display: flex;
  width: 72rpx;
  height: 72rpx;
  align-items: center;
  justify-content: center;
  background: rgba(255, 255, 255, 0.15);
  border-radius: 21rpx;
  font-size: 28rpx;
  font-weight: 700;
}
.kicker,
.title,
.desc {
  display: block;
}
.kicker {
  font-size: 18rpx;
  opacity: 0.7;
}
.title {
  margin-top: 6rpx;
  font-size: 29rpx;
  font-weight: 700;
}
.desc {
  margin-top: 5rpx;
  font-size: 18rpx;
  opacity: 0.75;
}
.slots {
  display: flex;
  gap: 12rpx;
  margin-top: 18rpx;
}
.slot {
  flex: 1;
  padding: 16rpx 10rpx;
  text-align: center;
  background: #fff;
  border: 2rpx solid transparent;
  border-radius: 18rpx;
}
.slot.active {
  border-color: #1c8f62;
  background: #eef8f2;
}
.slot.done .slot-state {
  color: #15945f;
}
.slot.late .slot-state {
  color: #c46e07;
}
.slot-name {
  display: block;
  font-size: 26rpx;
  font-weight: 700;
}
.slot-time,
.slot-state {
  display: block;
  color: #7a8699;
  font-size: 20rpx;
}
.slot-time {
  margin-top: 4rpx;
}
.card {
  margin-top: 18rpx;
  padding: 28rpx;
  background: #fff;
  border-radius: 24rpx;
}
.deadline {
  display: flex;
  justify-content: space-between;
  margin-bottom: 22rpx;
  padding: 18rpx 20rpx;
  background: #f4faf6;
  border-radius: 16rpx;
  font-size: 22rpx;
}
.ok {
  color: #15945f;
}
.warn {
  color: #c46e07;
}
.field {
  margin-bottom: 22rpx;
}
.no-margin {
  margin-bottom: 0;
}
.field-label {
  display: block;
  margin-bottom: 10rpx;
  color: #607086;
  font-size: 22rpx;
}
.field-required::after {
  content: " *";
  color: #d4534b;
}
.readonly,
.input {
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 14rpx;
  font-size: 26rpx;
}
.textarea {
  width: 100%;
  min-height: 120rpx;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 14rpx;
  font-size: 26rpx;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
}
.photo,
.upload {
  width: 160rpx;
  height: 160rpx;
  border-radius: 16rpx;
}
.upload {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #6e7d91;
  background: #f7f9fc;
  border: 2rpx dashed #ccd6e2;
  font-size: 20rpx;
}
.plus {
  color: #1769e0;
  font-size: 40rpx;
  line-height: 1;
}
.submit {
  margin-top: 28rpx;
}
</style>
