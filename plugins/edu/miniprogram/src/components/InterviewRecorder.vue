<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { recordingTime } from "@plugins/edu/miniprogram/src/api/classLogRecording";

import {
  chooseInterviewAudio,
  recordingDurationMs,
  type LocalAudio,
} from "@plugins/edu/miniprogram/src/api/interviewAudio";
export type LocalRecording = LocalAudio;
const props = defineProps<{
  modelValue: LocalRecording[];
  disabled: boolean;
  active: boolean;
  session?: boolean;
}>();
const emit = defineEmits<{
  "update:modelValue": [LocalRecording[]];
  busy: [boolean];
  start: [];
}>();
const state = ref<"idle" | "starting" | "recording" | "paused" | "stopping">(
  "idle",
);
const selecting = ref(false);
const busy = computed(() => state.value !== "idle" || selecting.value);
const elapsed = ref(0);
let timer: ReturnType<typeof setInterval> | undefined;
type InterviewManager = UniApp.RecorderManager & {
  onResume(callback: () => void): void;
};
let manager: InterviewManager | undefined;
let disposed = false;
let player: UniApp.InnerAudioContext | undefined;

function setState(value: typeof state.value) {
  state.value = value;
  emit("busy", value !== "idle");
  clearInterval(timer);
  if (value === "recording")
    timer = setInterval(() => (elapsed.value += 1000), 1000);
}
function getManager() {
  if (manager) return manager;
  manager = uni.getRecorderManager() as InterviewManager;
  manager.onStart(() => {
    if (disposed) return;
    setState("recording");
  });
  manager.onPause(() => {
    if (!disposed) setState("paused");
  });
  manager.onResume(() => {
    if (!disposed) setState("recording");
  });
  manager.onError(() => {
    if (disposed) return;
    setState("idle");
    uni.showToast({ title: "录音失败，请检查麦克风授权", icon: "none" });
  });
  manager.onStop((result) => {
    if (disposed) return;
    const duration = result.duration || elapsed.value;
    setState("idle");
    if (result.tempFilePath) {
      let duration_ms: number;
      try {
        duration_ms = recordingDurationMs(duration, 600000);
      } catch {
        uni.showToast({ title: "无法读取录音时长，请重新录制", icon: "none" });
        return;
      }
      emit("update:modelValue", [
        ...props.modelValue,
        { path: result.tempFilePath, duration_ms },
      ]);
    }
  });
  return manager;
}
function start() {
  if (
    busy.value ||
    props.disabled ||
    !props.active ||
    props.modelValue.length >= 3
  )
    return;
  uni.showModal({
    title: "开始访谈录音",
    content:
      "请先告知参与者并取得同意。每段最长10分钟，可录3段；录音仅供内部查看。",
    confirmText: "开始录音",
    success: (result) => {
      if (
        !result.confirm ||
        disposed ||
        busy.value ||
        props.disabled ||
        !props.active
      )
        return;
      player?.stop();
      emit("start");
    },
  });
}
function beginRecording() {
  if (!props.active || props.disabled || disposed || busy.value) return;
  try {
    elapsed.value = 0;
    setState("starting");
    getManager().start({
      duration: 600000,
      sampleRate: 16000,
      numberOfChannels: 1,
      encodeBitRate: 48000,
      format: "mp3",
    });
  } catch {
    setState("idle");
    uni.showToast({ title: "请在微信小程序中使用录音", icon: "none" });
  }
}
onMounted(() => {
  if (props.session) beginRecording();
});
async function uploadAudio() {
  if (
    busy.value ||
    props.disabled ||
    !props.active ||
    props.modelValue.length >= 3
  )
    return;
  selecting.value = true;
  emit("busy", true);
  try {
    const audio = await chooseInterviewAudio();
    if (audio && !disposed && props.active)
      emit("update:modelValue", [...props.modelValue, audio]);
  } catch (error) {
    uni.showToast({
      title: error instanceof Error ? error.message : "选择录音失败",
      icon: "none",
    });
  } finally {
    selecting.value = false;
    emit("busy", state.value !== "idle");
  }
}
function stop() {
  if (!manager || state.value === "idle" || state.value === "stopping") return;
  setState("stopping");
  manager.stop();
}
function play(path: string) {
  if (busy.value) return;
  player ||= uni.createInnerAudioContext();
  player.stop();
  player.src = path;
  player.play();
}
function remove(index: number) {
  player?.stop();
  emit(
    "update:modelValue",
    props.modelValue.filter((_, i) => i !== index),
  );
}
watch(
  () => props.active,
  (active) => {
    if (!active) {
      stop();
      player?.stop();
    }
  },
);
onBeforeUnmount(() => {
  disposed = true;
  clearInterval(timer);
  if (state.value !== "idle" && state.value !== "stopping") manager?.stop();
  player?.destroy();
});
</script>

<template>
  <view
    v-if="session"
    class="controls recording-dock"
  >
    <text>{{ state === "paused" ? "已暂停" : state === "starting" ? "正在开启麦克风" : state === "stopping" ? "正在保存录音" : state === "recording" ? "录音中" : "未录音" }} {{ recordingTime(elapsed) }}</text>
    <button v-if="state === 'recording'" size="mini" class="interview-secondary" @tap="manager?.pause()">暂停</button>
    <button v-if="state === 'paused'" size="mini" class="interview-secondary" @tap="manager?.resume()">继续</button>
    <button v-if="state === 'recording' || state === 'paused'" size="mini" class="recording-action start-button" @tap="stop">结束录音</button>
    <button v-if="state === 'idle'" size="mini" class="recording-action start-button" :disabled="disabled" @tap="beginRecording">重新录音</button>
  </view>
  <view v-else class="interview-recorder">
    <text class="heading required">访谈录音（至少一段）</text>
    <text class="hint"
      >单声道录音，保存日志后可转写并区分说话人。录制每段最多10分钟，上传每段最多60分钟/50MB，共3段。</text
    >
    <view
      v-for="(item, index) in modelValue"
      :key="item.path"
      class="recording-row"
    >
      <text class="recording-label">录音 {{ index + 1 }} · {{ recordingTime(item.duration_ms) }}</text>
      <button class="recording-icon-button" :aria-label="`播放录音 ${index + 1}`"
        :disabled="busy || disabled" @tap="play(item.path)">
        <view class="recording-icon icon-play" aria-hidden="true" />
      </button>
      <button class="recording-icon-button remove-button" :aria-label="`移除录音 ${index + 1}`"
        :disabled="busy || disabled" @tap="remove(index)">
        <view class="recording-icon icon-trash" aria-hidden="true" />
      </button>
    </view>
    <view v-if="modelValue.length < 3" class="recording-actions">
      <button class="interview-secondary" :disabled="disabled || selecting" @tap="uploadAudio">
        <view class="recording-icon icon-upload" aria-hidden="true" />
        <text>上传录音</text>
      </button>
      <button class="recording-action start-button" :disabled="disabled || selecting" @tap="start">
        <view class="recording-icon icon-mic" aria-hidden="true" />
        <text>开始录音</text>
      </button>
    </view>
  </view>
</template>

<style scoped lang="scss">
@use "./interview-secondary-button.scss";
.controls.recording-dock {
  flex: none;
  min-height: 110rpx;
  box-sizing: border-box;
  padding: 18rpx 24rpx calc(18rpx + env(safe-area-inset-bottom));
  margin: 0;
  background: #fff;
  border-top: 1rpx solid #dce5f1;
  box-shadow: 0 -4rpx 24rpx #1c3d6412;
  justify-content: space-between;
}

.interview-recorder {
  padding: 24rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
  margin-bottom: 24rpx;
}
.heading.required::before {
  content: "* ";
  color: #ef4444;
}
.heading {
  display: block;
  font-size: 28rpx;
  font-weight: 600;
}
.hint {
  display: block;
  color: #7b8798;
  font-size: 23rpx;
  line-height: 1.6;
  margin: 12rpx 0 20rpx;
}
.recording-row,
.controls {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  align-items: center;
  margin-bottom: 16rpx;
}
.recording-row {
  flex-wrap: nowrap;
}
.recording-label {
  flex: 1;
  min-width: 0;
  font-size: 24rpx;
}
.recording-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 16rpx;
  padding-top: 8rpx;
}
.recording-icon-button,
.recording-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 10rpx;
  height: 64rpx;
  padding: 0 20rpx;
  border: 1px solid #dce5f1;
  border-radius: 12rpx;
  background: #fff;
  color: #1768c3;
  font-size: 24rpx;
  line-height: 1;
}
.recording-icon-button::after,
.recording-action::after {
  border: 0;
}
.recording-icon-button {
  flex: none;
  width: 64rpx;
  padding: 0;
}
.remove-button {
  color: #64748b;
}
.start-button {
  background: #1768c3;
  border-color: #1768c3;
  color: #fff;
}
.recording-icon-button[disabled],
.recording-action[disabled] {
  opacity: 0.5;
}
.recording-icon {
  position: relative;
  flex: none;
  width: 24rpx;
  height: 24rpx;
  box-sizing: border-box;
}
.recording-icon::before,
.recording-icon::after {
  position: absolute;
  box-sizing: border-box;
  content: "";
}
.icon-play::before {
  top: 3rpx;
  left: 7rpx;
  border-block: 9rpx solid transparent;
  border-left: 14rpx solid currentColor;
}
.icon-trash::before {
  inset: 8rpx 5rpx 1rpx;
  border: 2rpx solid currentColor;
  border-top: 0;
  border-radius: 0 0 4rpx 4rpx;
}
.icon-trash::after {
  inset: 3rpx 3rpx auto;
  height: 3rpx;
  background: currentColor;
}
.icon-upload {
  border-bottom: 2rpx solid currentColor;
}
.icon-upload::before {
  top: 2rpx;
  left: 8rpx;
  width: 9rpx;
  height: 9rpx;
  border: solid currentColor;
  border-width: 2rpx 0 0 2rpx;
  transform: rotate(45deg);
}
.icon-upload::after {
  top: 4rpx;
  left: 11rpx;
  height: 13rpx;
  border-left: 2rpx solid currentColor;
}
.icon-mic::before {
  inset: 0 8rpx 8rpx;
  border-radius: 6rpx;
  background: currentColor;
}
.icon-mic::after {
  inset: 7rpx 4rpx 3rpx;
  border: 2rpx solid currentColor;
  border-top: 0;
  border-radius: 0 0 12rpx 12rpx;
}
button {
  margin: 0;
}
</style>
