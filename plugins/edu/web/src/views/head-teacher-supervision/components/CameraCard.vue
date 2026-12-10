<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  attachHlsPlayer,
  describeMediaError,
  formatPlaybackSupport,
  probePlaybackSupport,
  type HlsErrorInfo,
  type HlsPlayerHandle,
  type PlaybackSupport,
} from "../hls";
import {
  captureSupervisionSnapshot,
  type SnapshotResult,
  type SupervisionCamera,
} from "@plugins/edu/web/src/api/eduHeadTeacherSupervision";

interface CheckpointPhase {
  key: "waiting" | "upcoming" | "active" | "finished";
  label: string;
  detail: string;
}

const props = defineProps<{
  camera: SupervisionCamera;
  phase: CheckpointPhase;
  currentTime: string;
  /**
   * 打开历史回放时为 true：主动断开本卡片的实时流。
   *
   * 九宫格同时拉 9 路 HLS 直播，回放再叠加一路时浏览器同域连接数与解码线程
   * 都不够用，长时段录像因此常常起不来。回放结束后由父组件置回 false 自动重连。
   */
  paused?: boolean;
}>();

const emit = defineEmits<{
  playback: [camera: SupervisionCamera];
}>();

const stageRef = ref<HTMLElement>();
const videoRef = ref<HTMLVideoElement>();
const refreshing = ref(false);
const videoFailed = ref(false);
/** 播放失败的具体原因：brief 直接显示，detail 放 tooltip 供排查。 */
const failReason = ref<HlsErrorInfo | null>(null);

const hasLiveStream = computed(() =>
  Boolean(props.camera.streamProtocol && props.camera.liveUrl),
);

const connectionLabel = computed(() => {
  if (props.camera.status === "unconfigured") return "未配置";
  if (props.paused) return "已暂停";
  if (videoFailed.value || props.camera.status === "offline") return "离线";
  if (refreshing.value || props.camera.status === "connecting") return "连接中";
  return hasLiveStream.value ? "在线" : "待接入";
});

/** 画面中央的失败说明；后端直接判离线时没有更细的原因，退回通用文案。 */
const failBrief = computed(() => failReason.value?.brief || "视频流不可用");
const failDetail = computed(
  () =>
    failReason.value?.detail ||
    (props.camera.status === "offline" ? "后端标记该通道离线" : ""),
);

/** 鼠标悬停「离线」时给出的完整原因（含原始错误码/细节）。 */
const failTooltip = computed(() =>
  failDetail.value
    ? `离线原因：${failBrief.value}（${failDetail.value}）`
    : `离线原因：${failBrief.value}`,
);

/** 浏览器能力探测：出问题时直接摊出来，一眼看出缺的是解码器还是网络。 */
const playbackSupport: PlaybackSupport = probePlaybackSupport();
const supportText = formatPlaybackSupport(playbackSupport);
const failHint = computed(() =>
  playbackSupport.mode === "unsupported"
    ? "当前浏览器无法解码监控流，请改用 Chrome / Edge 打开"
    : "可点右下角「刷新画面」重试",
);

/** `<video>` 自身的 error 事件（hls.js 已接管后基本走不到，兜底用）。 */
function onVideoError() {
  // 主动销毁旧会话时 <video> 也会报错（src 被撤销），此时已无 player，忽略。
  if (!player) return;
  // detachStream 里清空 src 后调用 load()，浏览器会再报一次「空源」错误，
  // 这不是真故障——没有 src 就直接忽略，避免刷新/切流瞬间误判成「离线」。
  if (!videoRef.value?.getAttribute("src")) return;
  videoFailed.value = true;
  // hls.js 报的原因更具体，别被这里更笼统的兜底文案覆盖掉。
  if (!failReason.value) {
    failReason.value = describeMediaError(videoRef.value?.error);
  }
}

/** 成功出画：清掉上一次的失败状态。 */
function onPlaying() {
  videoFailed.value = false;
  failReason.value = null;
}

let player: HlsPlayerHandle | null = null;

function detachStream() {
  // 先置空再 destroy：销毁过程中 <video> 触发的 error 会被 onVideoError 忽略。
  const current = player;
  player = null;
  current?.destroy();
  // hls.js 的 destroy 自己就会摘掉 src 属性，但**不 load() 的话 `currentSrc`
  // 仍指着已 revoke 的 blob 地址**，媒体元素不会真正回到空状态
  // （E2E 实测：readyState 已归零，currentSrc 还在）。
  // 必须无条件 load() 一次才复位；属性缺失时的「空源」错误由 onVideoError 兜掉。
  const element = videoRef.value;
  if (element) {
    element.removeAttribute("src");
    element.load();
  }
}

/** 把当前点位的 ICC 实时流挂到 video 上；Chrome/Edge 靠 hls.js 解码 m3u8。 */
async function attachStream() {
  detachStream();
  failReason.value = null;
  const url = props.camera.liveUrl;
  if (!url) return;
  // video 元素由 v-if 控制，等 DOM 落地后再取 ref。
  await nextTick();
  const element = videoRef.value;
  if (!element) return;
  player = attachHlsPlayer(element, url, {
    onError: (error) => {
      videoFailed.value = true;
      failReason.value = error;
    },
  });
  void element.play().catch(() => undefined);
}

watch(
  () => [props.camera.id, props.camera.liveUrl, props.paused] as const,
  () => {
    videoFailed.value = false;
    failReason.value = null;
    if (props.paused) {
      // 回放期间把实时流让出去：只是断开，不改状态，回放关闭后原样重连。
      detachStream();
      return;
    }
    void attachStream();
  },
  { immediate: true, flush: "post" },
);

onBeforeUnmount(detachStream);

function downloadSnapshot(result: SnapshotResult) {
  let url = result.downloadUrl;
  let objectUrl = "";
  if (!url && result.imageBase64) {
    const encoded = result.imageBase64.replace(/^data:[^;]+;base64,/, "");
    const binary = window.atob(encoded);
    const bytes = Uint8Array.from(binary, (character) =>
      character.charCodeAt(0),
    );
    objectUrl = URL.createObjectURL(
      new Blob([bytes], { type: result.contentType || "image/jpeg" }),
    );
    url = objectUrl;
  }
  if (!url) throw new Error("设备截图接口未返回图片");
  const link = document.createElement("a");
  link.href = url;
  link.download = result.fileName;
  link.click();
  if (objectUrl) URL.revokeObjectURL(objectUrl);
}

async function captureSnapshot() {
  try {
    const result = await captureSupervisionSnapshot(props.camera.id);
    downloadSnapshot(result.data);
    message("截图已下载", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "设备截图失败"), { type: "error" });
  }
}

async function refreshStream() {
  // 回放期间实时流是「故意断开」的，别在这里偷偷重连抢资源。
  if (props.paused) return;
  refreshing.value = true;
  videoFailed.value = false;
  try {
    // 重新建一次 HLS 会话：直播流断链后 video.load() 拉不回来。
    await attachStream();
    await new Promise((resolve) => window.setTimeout(resolve, 500));
    message("画面已刷新", { type: "success" });
  } finally {
    refreshing.value = false;
  }
}

async function enterFullscreen() {
  if (!stageRef.value?.requestFullscreen) {
    message("当前浏览器不支持全屏播放", { type: "warning" });
    return;
  }
  await stageRef.value.requestFullscreen();
}
</script>

<template>
  <article class="camera-card" :class="[`phase-${phase.key}`]">
    <header class="camera-heading">
      <div class="camera-title">
        <span class="time-badge">{{ camera.checkpointTime }}</span>
        <div>
          <strong>{{ camera.checkpointName }}</strong>
          <span>{{ camera.location }}</span>
        </div>
      </div>
      <span class="phase-tag" :class="phase.key">{{ phase.label }}</span>
    </header>

    <div ref="stageRef" class="camera-stage">
      <video
        v-if="hasLiveStream"
        ref="videoRef"
        muted
        autoplay
        playsinline
        crossorigin="anonymous"
        @error="onVideoError"
        @playing="onPlaying"
      />
      <div v-else class="placeholder-feed" aria-label="监控设备未接入">
        <div class="placeholder-grid" />
        <div class="placeholder-focus">
          <IconifyIconOnline icon="ri:video-on-line" />
          <strong>{{ camera.location }}</strong>
          <span>{{
            camera.status === "unconfigured"
              ? "监控点位尚未绑定设备通道"
              : "等待设备视频流"
          }}</span>
        </div>
        <div class="scan-line" />
      </div>

      <!-- 出流失败时把原因摊开显示，避免只看到「离线」无从判断 -->
      <div
        v-if="hasLiveStream && videoFailed"
        class="stream-error"
        role="alert"
      >
        <IconifyIconOnline icon="ri:error-warning-line" />
        <strong>{{ failBrief }}</strong>
        <span v-if="failDetail" class="stream-error-detail">{{
          failDetail
        }}</span>
        <span class="stream-error-support">{{ supportText }}</span>
        <em>{{ failHint }}</em>
      </div>

      <!-- 回放期间实时流已断开，给个说明，别让用户以为画面挂了 -->
      <div v-if="paused && hasLiveStream" class="stream-paused">
        <IconifyIconOnline icon="ri:pause-circle-line" />
        <span>回放中 · 实时画面已暂停</span>
      </div>

      <div class="stage-topline">
        <el-tooltip
          :content="failTooltip"
          placement="top"
          :disabled="!videoFailed"
        >
          <span class="signal" :class="{ offline: videoFailed, paused }">
            <i />{{ connectionLabel }}
          </span>
        </el-tooltip>
        <span>{{ currentTime }}</span>
      </div>
      <div class="stage-bottomline">
        <span>{{ camera.deviceCode || "未绑定设备" }}</span>
      </div>
    </div>

    <footer class="camera-footer">
      <span class="phase-detail">{{ phase.detail }}</span>
      <div class="camera-actions">
        <el-tooltip content="刷新画面" placement="top">
          <el-button
            data-action="neutral"
            circle
            size="small"
            :loading="refreshing"
            aria-label="刷新画面"
            @click="refreshStream"
          >
            <IconifyIconOnline icon="ri:refresh-line" />
          </el-button>
        </el-tooltip>
        <el-tooltip content="下载截图" placement="top">
          <el-button
            data-action="neutral"
            circle
            size="small"
            aria-label="下载截图"
            @click="captureSnapshot"
          >
            <IconifyIconOnline icon="ri:camera-line" />
          </el-button>
        </el-tooltip>
        <el-tooltip content="历史回放" placement="top">
          <el-button
            data-action="neutral"
            circle
            size="small"
            aria-label="历史回放"
            @click="emit('playback', camera)"
          >
            <IconifyIconOnline icon="ri:history-line" />
          </el-button>
        </el-tooltip>
        <el-tooltip content="全屏" placement="top">
          <el-button
            data-action="neutral"
            circle
            size="small"
            aria-label="全屏"
            @click="enterFullscreen"
          >
            <IconifyIconOnline icon="ri:fullscreen-line" />
          </el-button>
        </el-tooltip>
      </div>
    </footer>
  </article>
</template>

<style scoped>
.camera-card {
  min-width: 0;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  box-shadow: 0 7px 24px rgb(15 42 67 / 6%);
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease,
    transform 0.2s ease;
}

.camera-card.phase-upcoming {
  border-color: var(--el-color-warning-light-3);
  box-shadow: 0 8px 28px rgb(230 162 60 / 14%);
}

.camera-card.phase-active {
  border-color: var(--el-color-success);
  box-shadow: 0 9px 30px rgb(41 173 125 / 20%);
  transform: translateY(-2px);
}

.camera-heading,
.camera-title,
.camera-footer,
.camera-actions,
.stage-topline,
.stage-bottomline {
  display: flex;
  align-items: center;
}

.camera-heading {
  justify-content: space-between;
  padding: 12px 13px 10px;
}

.camera-title {
  gap: 9px;
  min-width: 0;
}

.camera-title > div {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.camera-title strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 14px;
  white-space: nowrap;
}

.camera-title span:not(.time-badge) {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.time-badge {
  padding: 5px 7px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  font-weight: 700;
  color: #2368b5;
  background: #eaf3ff;
  border-radius: 7px;
}

.phase-tag {
  flex: 0 0 auto;
  padding: 3px 7px;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-radius: 10px;
}

.phase-tag.upcoming {
  color: var(--el-color-warning-dark-2);
  background: var(--el-color-warning-light-9);
}

.phase-tag.active {
  color: var(--el-color-success-dark-2);
  background: var(--el-color-success-light-9);
}

.camera-stage {
  position: relative;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  color: rgb(255 255 255 / 82%);
  background: #07131e;
}

.camera-stage:fullscreen {
  display: grid;
  place-items: center;
  background: #000;
}

.camera-stage:fullscreen video,
.camera-stage:fullscreen .placeholder-feed {
  width: 100vw;
  height: 100vh;
}

.camera-stage video,
.placeholder-feed {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.placeholder-feed {
  position: relative;
  display: grid;
  place-items: center;
  background:
    radial-gradient(circle at 24% 25%, rgb(46 117 135 / 30%), transparent 28%),
    linear-gradient(145deg, #102b3b 0%, #0b1d2a 55%, #07131d 100%);
}

.placeholder-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgb(118 202 212 / 35%) 1px, transparent 1px),
    linear-gradient(90deg, rgb(118 202 212 / 35%) 1px, transparent 1px);
  background-size: 44px 44px;
  opacity: 0.18;
}

.placeholder-focus {
  z-index: 1;
  display: grid;
  gap: 5px;
  place-items: center;
  text-align: center;
}

.placeholder-focus > svg {
  font-size: clamp(26px, 3vw, 38px);
  color: #78c7d2;
  opacity: 0.72;
}

.placeholder-focus strong {
  font-size: 14px;
}

.placeholder-focus span {
  font-size: 11px;
  color: rgb(255 255 255 / 52%);
}

.scan-line {
  position: absolute;
  right: 0;
  left: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, #78c7d2, transparent);
  box-shadow: 0 0 8px #78c7d2;
  opacity: 0.55;
  animation: scan 4s linear infinite;
}

/* 出流失败的说明层：压在视频之上、状态角标之下（角标 z-index: 2）。 */
.stream-error {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: grid;
  gap: 4px;
  padding: 12px;
  place-content: center;
  justify-items: center;
  text-align: center;
  background: rgb(7 19 30 / 82%);
}

.stream-error > svg {
  font-size: clamp(20px, 2.4vw, 30px);
  color: #f8b739;
}

.stream-error strong {
  font-size: 13px;
  color: #ffd9a0;
}

.stream-error-detail {
  max-width: 92%;
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10px;
  color: rgb(255 255 255 / 58%);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stream-error-support {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10px;
  letter-spacing: 0.02em;
  color: #78c7d2;
}

.stream-error em {
  font-size: 10px;
  font-style: normal;
  color: rgb(255 255 255 / 42%);
}

/* 回放期间实时流的暂停提示：同层覆盖，压住视频但不吃点击。 */
.stream-paused {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: grid;
  gap: 6px;
  place-content: center;
  justify-items: center;
  font-size: 12px;
  color: rgb(255 255 255 / 62%);
  pointer-events: none;
  background: rgb(7 19 30 / 74%);
}

.stream-paused > svg {
  font-size: clamp(22px, 2.4vw, 30px);
  color: #78c7d2;
  opacity: 0.8;
}

.stage-topline,
.stage-bottomline {
  position: absolute;
  right: 9px;
  left: 9px;
  z-index: 2;
  justify-content: space-between;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10px;
  text-shadow: 0 1px 3px #000;
}

.stage-topline {
  top: 8px;
}

.stage-bottomline {
  bottom: 7px;
}

.signal {
  display: inline-flex;
  gap: 5px;
  align-items: center;
}

.signal i {
  width: 6px;
  height: 6px;
  background: #3bd39f;
  border-radius: 50%;
  box-shadow: 0 0 6px #3bd39f;
}

.signal.offline i {
  background: #f56c6c;
  box-shadow: 0 0 6px #f56c6c;
}

.signal.paused i {
  background: #f8b739;
  box-shadow: 0 0 6px #f8b739;
}

.camera-footer {
  gap: 8px;
  justify-content: space-between;
  min-height: 42px;
  padding: 7px 10px;
}

.phase-detail {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.camera-actions {
  flex: 0 0 auto;
  gap: 3px;
}

.camera-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

@keyframes scan {
  from {
    top: 12%;
  }

  to {
    top: 88%;
  }
}

@media (prefers-reduced-motion: reduce) {
  .scan-line {
    animation: none;
  }
}
</style>
