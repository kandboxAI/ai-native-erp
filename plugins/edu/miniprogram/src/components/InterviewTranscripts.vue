<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  listRecordings,
  transcribeRecording,
  recordingTime,
  type InterviewRecording,
  SPEAKER_ROLES,
} from "@plugins/edu/miniprogram/src/api/classLogRecording";
import { fileUrl } from "@plugins/edu/miniprogram/src/api/eduFile";
import { hasPermission, showApiError } from "@/utils/permissions";

import { retryInterviewSummary } from "@plugins/edu/miniprogram/src/api/eduClassLog";
const emit = defineEmits<{
  reviewed: [];
  summarized: [];
  "auto-transcription-started": [];
  "summary-state": [
    { ready: boolean; hasRecordings: boolean; busy: boolean; hint: string },
  ];
}>();
const props = defineProps<{ logId: string; active: boolean; autoTranscribe?: boolean }>();
const rows = ref<InterviewRecording[]>([]);
const canSummarize = ref(false),
  summaryHint = ref("");
const configured = ref(false),
  loading = ref(false),
  error = ref("");
const busyId = ref("");
const canEdit = computed(() => hasPermission("class_log:update"));
const transcribing = computed(() =>
  busyId.value === "auto-transcribe" || rows.value.some(row => row.status_code === "processing"),
);
const openWhenReady = ref(false);
const states = {
  ready: "待转写",
  processing: "转写中",
  succeeded: "转写完成",
  failed: "转写失败",
};
let timer: ReturnType<typeof setTimeout> | undefined;
let visible = props.active,
  generation = 0;
let player: UniApp.InnerAudioContext | undefined;

function schedule() {
  clearTimeout(timer);
  if (
    visible &&
    canEdit.value &&
    configured.value &&
    rows.value.some((r) => r.status_code === "processing")
  ) {
    timer = setTimeout(() => void poll(), 5000);
  }
}
function replaceRow(value: InterviewRecording) {
  rows.value = rows.value.map((row) => (row.id === value.id ? value : row));
}
async function load() {
  if (!props.logId) return;
  const seq = ++generation;
  loading.value = true;
  canSummarize.value = false;
  error.value = "";
  try {
    const result = await listRecordings(props.logId);
    if (seq !== generation) return;
    rows.value = result.items;
    configured.value = result.configured;
    canSummarize.value = result.can_summarize;
    summaryHint.value = result.summary_hint;
    if (visible && props.autoTranscribe && canEdit.value && configured.value && !busyId.value) {
      openWhenReady.value = true;
      emit("auto-transcription-started");
      void startReadyRecordings(props.logId, result.items);
    }
    if (transcribing.value) openWhenReady.value = true;
    schedule();
  } catch (e) {
    if (seq === generation)
      error.value = e instanceof Error ? e.message : "录音加载失败";
  } finally {
    if (seq === generation) loading.value = false;
  }
}
async function poll() {
  if (!visible || busyId.value) {
    schedule();
    return;
  }
  const seq = generation;
  try {
    for (const row of rows.value.filter(
      (r) => r.status_code === "processing",
    )) {
      if (!visible || seq !== generation) return;
      const result = await transcribeRecording(props.logId, row.id, true);
      if (seq === generation) replaceRow(result);
    }
  } catch {
    // 临时网络失败保留持久任务，下次刷新继续查询。
  } finally {
    schedule();
  }
}
async function refresh(row: InterviewRecording) {
  if (busyId.value) return;
  busyId.value = row.id;
  try {
    replaceRow(await transcribeRecording(props.logId, row.id, true));
  } catch (e) {
    showApiError(e);
  } finally {
    busyId.value = "";
    schedule();
  }
}
async function start(row: InterviewRecording) {
  if (busyId.value || !configured.value) return;
  busyId.value = row.id;
  try {
    replaceRow(await transcribeRecording(props.logId, row.id));
    openWhenReady.value = true;
    schedule();
  } catch (e) {
    showApiError(e);
  } finally {
    busyId.value = "";
  }
}
async function startReadyRecordings(logId: string, recordings: InterviewRecording[]) {
  const ready = recordings.filter(row => row.status_code === "ready");
  if (!ready.length) return;
  busyId.value = "auto-transcribe";
  try {
    for (const row of ready) {
      try {
        const result = await transcribeRecording(logId, row.id);
        if (visible && logId === props.logId) replaceRow(result);
      } catch (error) {
        if (visible && logId === props.logId) showApiError(error);
      }
    }
  } finally {
    busyId.value = "";
    if (visible && logId === props.logId) await load();
  }
}
async function summarize() {
  if (!canSummarize.value || busyId.value || !canEdit.value) return;
  const logId = props.logId;
  busyId.value = "summary";
  try {
    await retryInterviewSummary({ id: logId });
    if (!visible || logId !== props.logId) return;
    await load();
    emit("summarized");
  } catch (error) {
    showApiError(error);
  } finally {
    busyId.value = "";
  }
}
function openTranscript(
  row: InterviewRecording,
  mode: "speakers" | "dialogue",
) {
  if (busyId.value) return;
  uni.navigateTo({
    url: `/pages/class-log-transcript/index?logId=${encodeURIComponent(props.logId)}&recordingId=${encodeURIComponent(row.id)}&mode=${mode}`,
    events: { interviewSummarized: () => emit("summarized") },
  });
}
watch([rows, loading, busyId, openWhenReady, () => props.active], () => {
  if (!openWhenReady.value || !visible || !canEdit.value || loading.value || busyId.value
      || !rows.value.length || rows.value.some(row => row.status_code !== "succeeded")) return;
  openWhenReady.value = false;
  const next = rows.value.find(row => row.segments.some(segment => !segment.speaker_role_key));
  if (next) openTranscript(next, "speakers");
});
function identitySummary(row: InterviewRecording) {
  const values = new Map<string, string>();
  for (const segment of row.segments)
    if (!values.has(segment.speaker_key))
      values.set(
        segment.speaker_key,
        SPEAKER_ROLES.find((r) => r.value === segment.speaker_role_key)
          ?.label || "待标注",
      );
  return [...values.values()]
    .map((role, index) => `发言人${index + 1}：${role}`)
    .join("；");
}
function play(row: InterviewRecording, beginMs = 0) {
  if (!row.audio) return;
  player ||= uni.createInnerAudioContext();
  player.stop();
  player.startTime = beginMs / 1000;
  player.src = fileUrl(row.audio.url);
  player.play();
}
watch(
  () => props.logId,
  () => {
    void load();
  },
  { immediate: true },
);
watch(
  () => props.active,
  (active) => {
    visible = active;
    if (active) void load();
    else {
      generation++;
      clearTimeout(timer);
      player?.stop();
    }
  },
);
watch(
  [canSummarize, summaryHint, busyId, loading, () => rows.value.length],
  () => {
    emit("summary-state", {
      ready: canSummarize.value && !busyId.value && !loading.value,
      hasRecordings: rows.value.length > 0,
      busy: busyId.value === "summary",
      hint: summaryHint.value,
    });
  },
  { immediate: true },
);
defineExpose({ summarize });
onBeforeUnmount(() => {
  visible = false;
  generation++;
  clearTimeout(timer);
  player?.destroy();
});
</script>

<template>
  <view class="card interview-transcripts">
    <text class="title-md">访谈录音与转写</text>
    <text class="hint"
      >身份标注必填，文字校对选填。确认发言人身份后即可生成 AI 总结。</text
    >
    <view v-if="transcribing" class="transcribing">
      <view class="transcribing-spinner" aria-hidden="true" />
      <text>录音转写中… 完成后将打开标注发言人页面。</text>
    </view>
    <text v-if="loading" class="hint">正在加载录音…</text>
    <view v-else-if="error"
      ><text class="error">{{ error }}</text
      ><button size="mini" class="interview-secondary" @tap="load">重试</button></view
    >
    <text v-else-if="!rows.length" class="hint">本次访谈未上传录音</text>
    <text v-if="rows.length && !configured" class="hint"
      >语音转写服务未配置，录音可以正常回放；配置后再转写。</text
    >
    <view v-for="(row, index) in rows" :key="row.id" class="recording">
      <view class="toolbar recording-header">
        <text class="recording-label"
          >录音 {{ index + 1 }} · {{ recordingTime(row.duration_ms) }} ·
          {{ states[row.status_code] }}</text
        >
        <button class="recording-icon-button" :aria-label="`播放录音 ${index + 1}`"
          :disabled="!row.audio" @tap="play(row)">
          <view class="play-icon" aria-hidden="true" />
        </button>
        <button class="recording-icon-button" aria-label="停止播放" @tap="player?.stop()">
          <view class="stop-icon" aria-hidden="true" />
        </button>
      </view>
      <button
        v-if="row.status_code === 'processing'"
        size="mini" class="interview-secondary"
        :disabled="!!busyId"
        @tap="canEdit && configured ? refresh(row) : load()"
      >
        刷新结果
      </button>
      <text v-if="row.error_message" class="error">{{
        row.error_message
      }}</text>
      <text v-if="row.status_code === 'processing'" class="hint"
        >可离开页面，稍后回来查看结果。</text
      >
      <view v-if="canEdit && row.status_code !== 'succeeded'" class="toolbar">
        <button
          size="mini" class="interview-secondary"
          :disabled="
            !!busyId || row.status_code === 'processing' || !configured
          "
          @tap="start(row)"
        >
          转写
        </button>
      </view>
      <view v-if="row.status_code === 'succeeded'" class="transcript">
        <text class="hint">{{ identitySummary(row) }}</text>
        <text class="hint">{{
          row.is_reviewed ? "文字已校对" : "文字校对选填"
        }}</text>
        <view class="toolbar">
          <button
            v-if="canEdit"
            size="mini" class="interview-secondary"
            :disabled="!!busyId"
            @tap="openTranscript(row, 'speakers')"
          >
            标注发言人（必填）
          </button>
          <button
            size="mini" class="interview-secondary"
            :disabled="!!busyId"
            @tap="openTranscript(row, 'dialogue')"
          >
            查看对话 / 校对（选填）
          </button>
        </view>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
@use "./interview-secondary-button.scss";
.transcribing {
  display: flex;
  align-items: center;
  gap: 12rpx;
  margin: 16rpx 0;
  color: #1768c3;
  font-size: 24rpx;
}
.transcribing-spinner {
  flex: none;
  width: 24rpx;
  height: 24rpx;
  border: 3rpx solid #dce8fa;
  border-top-color: currentColor;
  border-radius: 50%;
  animation: transcribing-spin 0.8s linear infinite;
}
@keyframes transcribing-spin {
  to { transform: rotate(360deg); }
}
.hint,
.error {
  display: block;
  font-size: 24rpx;
  line-height: 1.6;
  margin: 14rpx 0;
  color: #7b8798;
}
.error {
  color: #c0392b;
}
.recording {
  padding-top: 24rpx;
  margin-top: 24rpx;
  border-top: 1rpx solid #e8edf4;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 16rpx;
  align-items: center;
  font-size: 24rpx;
}
.recording-header {
  flex-wrap: nowrap;
  gap: 12rpx;
}
.recording-label {
  flex: 1;
  min-width: 0;
}
.recording-icon-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 64rpx;
  height: 64rpx;
  padding: 0;
  border: 1px solid #dce5f1;
  border-radius: 12rpx;
  background: #fff;
  color: #1768c3;
}
.recording-icon-button::after {
  border: 0;
}
.recording-icon-button[disabled] {
  opacity: 0.5;
}
.play-icon {
  border-top: 9rpx solid transparent;
  border-bottom: 9rpx solid transparent;
  border-left: 14rpx solid currentColor;
}
.stop-icon {
  width: 16rpx;
  height: 16rpx;
  border-radius: 2rpx;
  background: currentColor;
}
button {
  margin: 0;
}
.segment {
  padding: 20rpx 0;
  border-bottom: 1rpx solid #edf1f6;
}
.time {
  color: #1769e0;
  font-size: 24rpx;
}
.text {
  display: block;
  white-space: pre-wrap;
  font-size: 28rpx;
  line-height: 1.7;
  margin-top: 12rpx;
}
.speaker {
  margin: 20rpx 0;
  font-size: 24rpx;
}
.input,
.textarea {
  box-sizing: border-box;
  width: 100%;
  margin-top: 12rpx;
  padding: 18rpx;
  background: #f6f8fb;
  border-radius: 12rpx;
}
</style>
