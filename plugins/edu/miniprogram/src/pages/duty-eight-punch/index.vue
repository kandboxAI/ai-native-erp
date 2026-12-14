<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onShow } from "@dcloudio/uni-app";
import {
  dutyBoard,
  savePunch,
  type SlotView,
} from "@plugins/edu/miniprogram/src/api/eduDutyEight";
import { fileUrl, uploadPhoto } from "@plugins/edu/miniprogram/src/api/eduFile";
const slot = ref<SlotView | null>(null);
const classId = ref("");
const photo = ref("");
const saving = ref(false);
const error = ref("");
const loading = ref(false);
const slotKey = ref("");
let loadedDay = "";
const locked = computed(
  () => !slot.value || ["done", "late", "upcoming"].includes(slot.value.status),
);
async function refresh() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const board = await dutyBoard(classId.value);
    if (loadedDay && loadedDay !== board.date) photo.value = "";
    loadedDay = board.date;
    const found = board.slots.find(
      (s) => s.key === slotKey.value && s.mode === "punch",
    );
    if (!found) throw new Error("到岗项不存在");
    slot.value = found;
    if (found.photo) photo.value = fileUrl(found.photo.url);
    uni.setNavigationBarTitle({ title: found.title });
  } catch (e) {
    error.value = e instanceof Error ? e.message : "到岗记录加载失败";
  } finally {
    loading.value = false;
  }
}
onLoad((options) => {
  classId.value = String(options?.class_id || "");
  slotKey.value = String(options?.slot || "");
  if (!classId.value || !slotKey.value) {
    error.value = "缺少班级或到岗项，请从一天八到页面进入";
    return;
  }
  refresh();
});
onShow(() => {
  if (classId.value && slotKey.value) refresh();
});
function takePhoto() {
  if (locked.value || saving.value) return;
  uni.chooseImage({
    count: 1,
    sizeType: ["compressed"],
    sourceType: ["camera"],
    success: (res) => {
      photo.value = res.tempFilePaths[0] || "";
    },
    fail: () =>
      uni.showToast({ title: "请用手机摄像头现场拍照", icon: "none" }),
  });
}
async function submit() {
  if (saving.value || locked.value || !slot.value) return;
  if (!photo.value) {
    uni.showToast({ title: "请先拍摄到岗现场照片", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    const result = await savePunch({
      class_id: classId.value,
      slot_key: slot.value.key,
      photo_id: await uploadPhoto(photo.value, "duty_punch_photo"),
    });
    uni.showToast({
      title: result.late ? "已记录迟到到岗" : "已完成",
      icon: "success",
    });
    if (slot.value) {
      slot.value.status = result.late ? "late" : "done";
      slot.value.statusText = result.late ? "迟到完成" : "已完成";
    }
    await refresh();
  } catch (e) {
    uni.showToast({
      title: e instanceof Error ? e.message : "提交失败，请重试",
      icon: "none",
    });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view v-if="loading" class="card">正在加载…</view>
    <view v-if="error" class="card" @tap="refresh">{{ error }} · 点击重试</view>
    <view v-if="slot" class="card">
      <text class="kicker">{{ slot.time }} · {{ slot.place }}</text>
      <text class="title-md">{{ slot.title }}</text>
      <text class="hint">{{ slot.desc }}</text>
      <text class="status" @tap="refresh"
        >{{ slot.statusText }} {{ slot.punched_at }} · 点击刷新</text
      >
    </view>

    <view v-if="slot" class="card">
      <text class="field-label field-required">到岗现场照片</text>
      <view v-if="photo" class="shot-wrap">
        <image :src="photo" class="shot" mode="aspectFill" />
        <button v-if="!locked" class="btn-ghost" @tap="takePhoto">重拍</button>
      </view>
      <view v-else-if="!locked" class="shutter pressable" @tap="takePhoto">
        <text class="cam">拍照</text>
        <text class="shutter-title">打开摄像头</text>
        <text class="shutter-hint">请拍摄现场照片</text>
      </view>
    </view>

    <button
      v-if="slot && !locked"
      class="btn-primary"
      :loading="saving"
      :disabled="saving"
      @tap="submit"
    >
      提交到岗
    </button>
  </view>
</template>

<style scoped lang="scss">
.kicker,
.hint,
.status {
  display: block;
  color: #7a8699;
  font-size: 22rpx;
}
.title-md {
  display: block;
  margin: 8rpx 0;
}
.status {
  margin-top: 10rpx;
  color: #1769e0;
  font-weight: 650;
}
.field-label {
  display: block;
  margin-bottom: 12rpx;
}
.shutter {
  display: flex;
  height: 260rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: linear-gradient(160deg, #2c3a4f, #1a2433);
  border-radius: 24rpx;
}
.cam {
  display: flex;
  width: 88rpx;
  height: 88rpx;
  align-items: center;
  justify-content: center;
  margin-bottom: 12rpx;
  border: 6rpx solid #fff;
  border-radius: 50%;
  font-size: 22rpx;
  font-weight: 700;
}
.shutter-title {
  font-size: 30rpx;
  font-weight: 700;
}
.shutter-hint {
  margin-top: 8rpx;
  color: rgba(255, 255, 255, 0.7);
  font-size: 22rpx;
}
.shot {
  width: 100%;
  height: 320rpx;
  border-radius: 20rpx;
  background: #eef1f5;
}
.btn-ghost {
  margin-top: 16rpx;
}
.btn-primary {
  margin-top: 24rpx;
}
</style>
