<script setup lang="ts">
import { getCurrentInstance, ref } from "vue";
import { onHide, onLoad, onShow } from "@dcloudio/uni-app";
import InterviewGuide from "@plugins/edu/miniprogram/src/components/InterviewGuide.vue";
import InterviewPortrait from "@plugins/edu/miniprogram/src/components/InterviewPortrait.vue";
import InterviewRecorder, { type LocalRecording } from "@plugins/edu/miniprogram/src/components/InterviewRecorder.vue";

const page = getCurrentInstance()?.proxy as {
  getOpenerEventChannel?: () => { emit: (event: string, value: LocalRecording) => void };
} | null | undefined;
const studentId = ref("");
const classId = ref("");
const day = ref("");
const active = ref(true);
const ready = ref(false);
const recordings = ref<LocalRecording[]>([]);

onLoad((options) => {
  studentId.value = options?.student_id || "";
  classId.value = options?.class_id || "";
  day.value = options?.day || "";
  ready.value = !!(studentId.value && classId.value && day.value);
});
onShow(() => { active.value = true; });
onHide(() => { active.value = false; });

function finish(items: LocalRecording[]) {
  const recording = items[0];
  if (!recording || recordings.value.length) return;
  recordings.value = items;
  page?.getOpenerEventChannel?.()?.emit("interviewRecorded", recording);
  uni.navigateBack();
}
</script>

<template>
  <view class="page-shell recording-session">
    <view class="reference-panels">
      <view class="reference-panel">
        <InterviewPortrait :student-id="studentId" in-session />
      </view>
      <view class="reference-panel">
        <InterviewGuide :student-id="studentId" :class-id="classId" :day="day" in-session />
      </view>
    </view>
    <InterviewRecorder
      v-if="ready"
      :model-value="recordings"
      :active="active"
      :disabled="recordings.length > 0"
      session
      @update:model-value="finish"
    />
  </view>
</template>

<style scoped>
.recording-session {
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  height: calc(100vh - var(--window-top, 0px) - var(--window-bottom, 0px));
  min-height: 0;
  padding: 0;
  overflow: hidden;
  background: #f2f6fb;
}
.reference-panels {
  display: grid;
  grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
  flex: 1;
  min-height: 0;
  gap: 16rpx;
  padding: 20rpx 24rpx;
}
.reference-panel { min-height: 0; }
</style>
