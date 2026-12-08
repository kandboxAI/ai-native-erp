<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  attachHlsPlayer,
  type HlsErrorInfo,
  type HlsPlayerHandle,
} from "../hls";
import { attachHevcPlayer, type HevcPlayerHandle } from "../hevcPlayer";
import {
  buildPlaybackTsUrl,
  getSupervisionRecordings,
  type PlaybackSegment,
  type SupervisionCamera,
} from "@plugins/edu/web/src/api/eduHeadTeacherSupervision";

const props = defineProps<{
  modelValue: boolean;
  camera: SupervisionCamera | null;
}>();

const emit = defineEmits<{
  "update:modelValue": [value: boolean];
}>();

const loading = ref(false);
const range = ref<[string, string]>(["", ""]);
const segments = ref<PlaybackSegment[]>([]);
const selectedId = ref("");
const playerPanelRef = ref<HTMLElement>();
const recordingVideoRef = ref<HTMLVideoElement>();
/** H.265 软解的 canvas 容器（SDK 往这里塞 canvas，不是 <video>）。 */
const hevcStageRef = ref<HTMLElement>();
/**
 * 回放通道：`hls` 走浏览器原生解码（H.264），`hevc` 走 WASM 软解（H.265）。
 * H.264 能解就别软解——软解要拉 4.8MB SDK，还吃 CPU。
 */
const playbackMode = ref<"hls" | "hevc">("hls");
/** 软解自定义控制条状态：流内播放时刻（秒）、播放/暂停、拖动中标记。 */
const hevcTime = ref(0);
const hevcPlaying = ref(true);
const hevcSeeking = ref(false);
/** 当前流的起播点在整段录像里的绝对偏移（秒），用于把流内 pts 映射回绝对进度。 */
const hevcBase = ref(0);
/**
 * 回放流加载中（覆盖在画面上）。
 *
 * 为什么需要：换片段时旧流已销毁、新流首帧要等 2 秒（H.265 还要现拉 4.8MB
 * 软解 SDK），这期间画面全黑，用户会以为「切过去就播不出来了」。
 */
const segmentLoading = ref(false);

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit("update:modelValue", value),
});

const selectedSegment = computed(
  () => segments.value.find((item) => item.id === selectedId.value) || null,
);

/** 整段录像总时长（秒）。进度条走绝对时间轴，seek 后长度不变。 */
const hevcTotal = computed(() => selectedSegment.value?.durationSeconds || 1);

/** 进度条当前值 = 绝对播放时刻（起播偏移 + 流内 pts）。 */
const hevcProgress = computed(() =>
  Math.min(hevcBase.value + hevcTime.value, hevcTotal.value),
);

/**
 * 点击 / 拖动进度条时要立刻把目标值写回 `hevcTime`。
 *
 * 为什么不是 `v-model`：Element Plus 的 slider 在 `change` 时发出的是
 * **props.modelValue**（见 use-slide.ts → emitChange），而不是它自己算出的
 * 值；若父组件不回写 modelValue，`change` 拿到的就是上一帧的播放位置。
 * EP 在 emitChange 之前必定先 emit 一次 `input`（button.setPosition →
 * update:modelValue → setFirstValue → _emit('input')），所以在这里回写
 * 就能保证 change 触发时 props.modelValue 已是点击位置。
 */
function onHevcSliderInput(value: number) {
  hevcSeeking.value = true;
  hevcTime.value = Math.max(0, Number(value) - hevcBase.value);
}

let player: HlsPlayerHandle | null = null;
let hevcPlayer: HevcPlayerHandle | null = null;
/** 回放流失败原因；失败时覆盖在播放器上，避免只看到黑屏。 */
const playbackError = ref<HlsErrorInfo | null>(null);
/** 切流时自增，用来丢弃已过期的异步挂载结果。 */
let playbackToken = 0;
let queryToken = 0;

function detachPlayback() {
  player?.destroy();
  player = null;
  hevcPlayer?.destroy();
  hevcPlayer = null;
}

/**
 * 释放回放流并把内部状态复位。
 *
 * 关键：`el-dialog` 是 `destroy-on-close`，关窗只销毁弹窗内容，**不会卸载
 * 本组件**，所以 `onBeforeUnmount` 那层清理根本不会跑。之前每开关一次弹窗就
 * 漏一条 ICC 回放流（hls.js 还在后台下载 + WASM 解码器还在跑），几次之后
 * 浏览器的同域连接数被占满，再点「历史回放」就永远加载不出来了。
 */
function releasePlayback() {
  detachPlayback();
  playbackToken += 1;
  playbackError.value = null;
  playbackMode.value = "hls";
  hevcBase.value = 0;
  hevcTime.value = 0;
  hevcPlaying.value = true;
  hevcSeeking.value = false;
  segmentLoading.value = false;
}

/**
 * 降级到浏览器软解：设备录像是 H.265 而本机又没有 HEVC 硬解时走这条路。
 * 换通道要重建 DOM（<video> → div），所以得先等 nextTick 落地容器。
 *
 * 注意地址用的是**后端 TS 代理**而不是原始 m3u8：软解播放器播 HLS-VOD
 * 会把整段录像下载完才出画面，TS 流式点播则边下边播（首帧约 2 秒）。
 *
 * 进度条 / seek：TS 渐进流没法随机定位，所以「拖进度」= 用新的起播时刻
 * 重建代理流（代理按时间向 ICC 重新取流，首帧约 2 秒）。`startOffset`
 * 是本段流在整段录像里的起点（秒），用来把流内 pts 映射回绝对进度。
 */
async function startSoftDecode(
  segment: PlaybackSegment,
  token: number,
  startOffset = 0,
) {
  playbackMode.value = "hevc";
  playbackError.value = null;
  const streamOffset = Math.min(
    Math.max(0, Math.floor(startOffset - 2)),
    Math.max(0, segment.durationSeconds - 5),
  );
  hevcBase.value = streamOffset;
  hevcTime.value = 0;
  hevcPlaying.value = true;
  // 首帧出来前一直盖着加载层（软解要拉 SDK + WASM 初始化，比硬解久得多）。
  segmentLoading.value = true;
  await nextTick();
  if (token !== playbackToken) return;
  const container = hevcStageRef.value;
  if (!container) {
    segmentLoading.value = false;
    return;
  }
  // 起播点往回退 2 秒：TS 分片 4 秒一片，回退能落在关键帧上，避免开头花屏。
  const handle = await attachHevcPlayer(
    container,
    buildPlaybackTsUrl(segment, streamOffset),
    {
      onReady: () => {
        if (token !== playbackToken) return;
        playbackError.value = null;
        segmentLoading.value = false;
      },
      onError: (error) => {
        if (token !== playbackToken) return;
        segmentLoading.value = false;
        playbackError.value = error;
        message(`回放流不可用：${error.brief}`, { type: "warning" });
      },
      onPlayTime: (pts) => {
        if (token !== playbackToken || hevcSeeking.value) return;
        // SDK 给的是流内 pts，钳到「本流还能播多久」，避免进度条越过总长。
        hevcTime.value = Math.min(
          Math.max(0, pts),
          hevcTotal.value - hevcBase.value,
        );
      },
      onFinish: () => {
        if (token !== playbackToken) return;
        hevcPlaying.value = false;
      },
    },
  );
  // 如果在加载 SDK 期间用户切了片段，直接把刚建的实例丢掉。
  if (token !== playbackToken) {
    handle.destroy();
    return;
  }
  hevcPlayer = handle;
}

/** 拖动进度条 / 点击进度：按目标时刻重建代理流。 */
function seekHevcTo(seconds: number) {
  const segment = selectedSegment.value;
  if (!segment || playbackMode.value !== "hevc") return;
  const target = Math.min(
    Math.max(1, Math.round(seconds)),
    Math.max(1, hevcTotal.value - 2),
  );
  hevcSeeking.value = false;
  detachPlayback();
  playbackToken += 1;
  hevcTime.value = target - hevcBase.value;
  void startSoftDecode(segment, playbackToken, target);
}

function toggleHevcPlay() {
  if (!hevcPlayer) return;
  if (hevcPlayer.isPlaying()) {
    hevcPlayer.pause();
    hevcPlaying.value = false;
  } else {
    hevcPlayer.play();
    hevcPlaying.value = true;
  }
}

function startHlsPlayback(
  element: HTMLVideoElement,
  segment: PlaybackSegment,
  token: number,
) {
  player = attachHlsPlayer(element, segment.playbackUrl, {
    onPlaying: () => {
      if (token !== playbackToken) return;
      segmentLoading.value = false;
    },
    onError: (error) => {
      // 已被切走的旧流报错，不能覆盖当前流的状态。
      if (token !== playbackToken) return;
      // bufferAddCodecError = 浏览器建解码器被拒，本部署就是卡在 H.265 上：
      // 与其让用户看到「解码错误」，不如直接换软解通道把画面放出来。
      if (error.detail === "bufferAddCodecError") {
        message("该录像为 H.265，正在启用浏览器软解…", { type: "info" });
        // 加载态交给软解通道关（它更慢），这里先别撤，否则中间会闪一下黑屏。
        void startSoftDecode(segment, token);
        return;
      }
      segmentLoading.value = false;
      playbackError.value = error;
      message(`回放流不可用：${error.brief}`, { type: "warning" });
    },
  });
}

/**
 * 播放某个片段：先清掉旧流，再按「原生解码 → H.265 软解」的顺序挂载。
 *
 * 抽成函数是为了让「首次加载 / 切换片段 / 失败后重复点击重试」走同一条路径，
 * 三处的清理与加载态保持一致。
 */
async function playSegment(segment: PlaybackSegment) {
  detachPlayback();
  const token = (playbackToken += 1);
  playbackError.value = null;
  hevcBase.value = 0;
  hevcTime.value = 0;
  hevcPlaying.value = true;
  hevcSeeking.value = false;
  segmentLoading.value = true;
  // 优先走原生解码；解不了（H.265）时由 onError 自动降级到软解。
  playbackMode.value = "hls";
  await nextTick();
  if (token !== playbackToken) return;
  const element = recordingVideoRef.value;
  if (!element) {
    segmentLoading.value = false;
    return;
  }
  startHlsPlayback(element, segment, token);
}

// 回放地址也是 ICC 的 HLS（m3u8），同样得经 hls.js 才能在 Chrome/Edge 播放。
// video 带 :key，切换片段会重建元素，所以用 flush: "post" 等 DOM 落地后再挂载。
watch(
  selectedSegment,
  (segment) => {
    if (!segment) {
      releasePlayback();
      return;
    }
    void playSegment(segment);
  },
  { flush: "post" },
);

onBeforeUnmount(releasePlayback);

function pad(value: number) {
  return String(value).padStart(2, "0");
}

function formatDateTime(date: Date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate(),
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(
    date.getSeconds(),
  )}`;
}

function parseDateTime(value: string) {
  return new Date(value.replace(/-/g, "/"));
}

function checkpointDate(offsetMinutes: number) {
  const date = new Date();
  const [hour, minute] = (props.camera?.checkpointTime || "00:00")
    .split(":")
    .map(Number);
  date.setHours(hour, minute + offsetMinutes, 0, 0);
  return formatDateTime(date);
}

function selectSegment(segment: PlaybackSegment) {
  // 重复点击当前片段＝重试。加载失败后用户的第一反应就是「再点一下」，
  // 但 selectedId 没变、watch 不触发，点了当然没反应——这里显式重放一次。
  if (segment.id === selectedId.value) {
    void playSegment(segment);
    return;
  }
  selectedId.value = segment.id;
}

async function queryRecordings() {
  if (!props.camera || !range.value[0] || !range.value[1]) return;
  const cameraId = props.camera.id;
  const token = ++queryToken;
  const start = parseDateTime(range.value[0]);
  const end = parseDateTime(range.value[1]);
  const duration = end.getTime() - start.getTime();
  if (duration <= 0) {
    message("结束时间必须晚于开始时间", { type: "warning" });
    return;
  }
  if (duration > 24 * 60 * 60 * 1000) {
    message("单次查询时间范围不能超过 24 小时", { type: "warning" });
    return;
  }

  loading.value = true;
  try {
    const result = await getSupervisionRecordings({
      cameraId,
      startTime: range.value[0],
      endTime: range.value[1],
    });
    if (token !== queryToken || !visible.value || cameraId !== props.camera?.id)
      return;
    if (result.code !== 0) {
      message(result.message || "录像查询失败", { type: "error" });
      return;
    }
    segments.value = result.data || [];
    selectedId.value = segments.value[0]?.id || "";
    if (!segments.value.length) message("所选时段暂无录像", { type: "info" });
  } catch (error) {
    if (token !== queryToken || !visible.value || cameraId !== props.camera?.id)
      return;
    segments.value = [];
    selectedId.value = "";
    message(getHttpErrorMessage(error, "录像查询失败"), { type: "error" });
  } finally {
    if (token === queryToken) loading.value = false;
  }
}

function formatDuration(value: number) {
  const minutes = Math.floor(value / 60);
  const seconds = Math.floor(value % 60);
  return `${pad(minutes)}:${pad(seconds)}`;
}

async function enterPlaybackFullscreen() {
  if (!playerPanelRef.value?.requestFullscreen) {
    message("当前浏览器不支持全屏播放", { type: "warning" });
    return;
  }
  await playerPanelRef.value.requestFullscreen();
}

/**
 * 打开弹窗 / 弹窗内换摄像头都要重新拉录像。
 *
 * 为什么必须连 `camera.id` 一起监听：弹窗在 `index.vue` 里是常驻的，换一个
 * 摄像头点「历史回放」时 `modelValue` 一直保持 true，只监听它回调不触发，
 * 弹窗里还是上一个摄像头的片段列表（甚至是已被释放的旧流），
 * 表现就是「点击切换看不到录像回放」。
 */
watch(
  () => [props.modelValue, props.camera?.id] as const,
  ([open]) => {
    if (open) {
      void openForCamera();
      return;
    }
    queryToken += 1;
    loading.value = false;
    segments.value = [];
    selectedId.value = "";
    releasePlayback();
  },
);

/** 打开（或换摄像头）时：清干净上一路的状态，按新点位的时间重新查录像。 */
async function openForCamera() {
  if (!props.camera) return;
  releasePlayback();
  segments.value = [];
  selectedId.value = "";
  range.value = [checkpointDate(-15), checkpointDate(30)];
  await queryRecordings();
}
</script>

<template>
  <el-dialog
    v-model="visible"
    width="min(1060px, 94vw)"
    destroy-on-close
    class="playback-dialog"
  >
    <template #header>
      <div class="dialog-heading">
        <div class="dialog-icon">
          <IconifyIconOnline icon="ri:history-line" />
        </div>
        <div>
          <strong>历史回放 · {{ camera?.checkpointName }}</strong>
          <span>{{ camera?.location }} · {{ camera?.deviceCode }}</span>
        </div>
      </div>
    </template>

    <div class="query-bar">
      <el-date-picker
        v-model="range"
        type="datetimerange"
        value-format="YYYY-MM-DD HH:mm:ss"
        format="YYYY-MM-DD HH:mm"
        range-separator="至"
        start-placeholder="开始时间"
        end-placeholder="结束时间"
        class="range-picker"
      />
      <el-button
        data-action="primary"
        type="primary"
        :loading="loading"
        @click="queryRecordings"
      >
        <IconifyIconOnline icon="ri:search-line" class="mr-1" />查询录像
      </el-button>
      <span class="query-hint">单次最多查询 24 小时</span>
    </div>

    <div v-loading="loading" class="playback-layout">
      <section ref="playerPanelRef" class="player-panel">
        <template v-if="selectedSegment">
          <div class="recording-stage">
            <!-- H.264 等能原生解码的走 <video> + hls.js -->
            <video
              v-if="playbackMode === 'hls'"
              :key="selectedSegment.id"
              ref="recordingVideoRef"
              controls
              playsinline
              class="recording-video"
            />
            <!-- H.265 走 WASM 软解：SDK 往这个容器里塞 canvas -->
            <div v-else ref="hevcStageRef" class="recording-video hevc-stage" />
            <span v-if="playbackMode === 'hevc'" class="soft-decode-tip">
              H.265 软解中 · CPU 占用略高
            </span>
            <!-- 软解是 canvas 渲染没有原生控件，进度条/播放控制在自绘 -->
            <div
              v-if="playbackMode === 'hevc'"
              class="hevc-controls"
              @pointerdown.stop
            >
              <el-button
                circle
                size="small"
                class="hevc-play-btn"
                :aria-label="hevcPlaying ? '暂停' : '播放'"
                @click="toggleHevcPlay"
              >
                <IconifyIconOnline
                  :icon="hevcPlaying ? 'ri:pause-line' : 'ri:play-fill'"
                />
              </el-button>
              <el-slider
                class="hevc-slider"
                :model-value="hevcProgress"
                :max="hevcTotal"
                :step="1"
                :disabled="hevcTotal <= 2"
                :format-tooltip="(value) => formatDuration(Number(value))"
                @input="onHevcSliderInput"
                @change="(value) => seekHevcTo(Number(value))"
              />
              <span class="hevc-time">
                {{ formatDuration(hevcBase + hevcTime) }} /
                {{ formatDuration(hevcTotal) }}
              </span>
            </div>
            <!-- 回放取流失败时把原因摊开显示 -->
            <div v-if="playbackError" class="playback-error" role="alert">
              <IconifyIconOnline icon="ri:error-warning-line" />
              <strong>{{ playbackError.brief }}</strong>
              <p v-if="playbackError.hint" class="playback-error-hint">
                {{ playbackError.hint }}
              </p>
              <span>{{ playbackError.detail }}</span>
            </div>
            <!-- 首帧未出前盖一层加载态：换片段的黑屏期不再是「没反应」 -->
            <div
              v-if="segmentLoading"
              class="playback-loading"
              aria-live="polite"
            >
              <span class="playback-spinner" />
              <span>{{
                playbackMode === "hevc"
                  ? "正在加载 H.265 软解…"
                  : "正在加载回放流…"
              }}</span>
            </div>
          </div>
          <div class="selected-meta">
            <strong>{{ selectedSegment.title }}</strong>
            <span
              >{{ selectedSegment.startTime }} 至
              {{ selectedSegment.endTime }}</span
            >
            <el-button
              data-action="neutral"
              circle
              size="small"
              aria-label="全屏回放"
              @click="enterPlaybackFullscreen"
            >
              <IconifyIconOnline icon="ri:fullscreen-line" />
            </el-button>
          </div>
        </template>
        <el-empty v-else description="请选择有录像的时间范围" />
      </section>

      <aside class="segment-panel">
        <div class="segment-heading">
          <strong>录像片段</strong>
          <span>{{ segments.length }} 段</span>
        </div>
        <div v-if="segments.length" class="segment-list">
          <button
            v-for="segment in segments"
            :key="segment.id"
            type="button"
            class="segment-item"
            :class="{
              active: segment.id === selectedId,
              loading: segment.id === selectedId && segmentLoading,
            }"
            :title="
              segment.id === selectedId
                ? '点击可重新加载该片段'
                : '点击播放该片段'
            "
            @click="selectSegment(segment)"
          >
            <span class="segment-icon">
              <IconifyIconOnline
                :icon="
                  segment.id === selectedId && segmentLoading
                    ? 'ri:loader-4-line'
                    : 'ri:film-line'
                "
                :class="{
                  'segment-icon-spin':
                    segment.id === selectedId && segmentLoading,
                }"
              />
            </span>
            <span class="segment-copy">
              <strong>{{ segment.title }}</strong>
              <small
                >{{ segment.startTime.slice(11, 16) }} -
                {{ segment.endTime.slice(11, 16) }}</small
              >
            </span>
            <span class="segment-duration">
              {{ formatDuration(segment.durationSeconds) }}
            </span>
          </button>
        </div>
        <el-empty v-else :image-size="66" description="暂无录像片段" />
      </aside>
    </div>
  </el-dialog>
</template>

<style scoped>
.dialog-heading,
.query-bar,
.segment-heading,
.segment-item,
.selected-meta {
  display: flex;
  align-items: center;
}

.dialog-heading {
  gap: 11px;
}

.dialog-heading > div:last-child {
  display: grid;
  gap: 3px;
}

.dialog-heading strong {
  font-size: 16px;
}

.dialog-heading span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.dialog-icon {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  font-size: 20px;
  color: #2368b5;
  background: #eaf3ff;
  border-radius: 10px;
}

.query-bar {
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px;
  margin-bottom: 14px;
  background: var(--el-fill-color-lighter);
  border-radius: 10px;
}

.range-picker {
  width: 390px !important;
}

.query-hint {
  margin-left: auto;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.playback-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  gap: 14px;
  min-height: 430px;
}

.player-panel,
.segment-panel {
  overflow: hidden;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 11px;
}

.player-panel {
  align-self: start;
}

.player-panel:fullscreen {
  display: grid;
  align-content: center;
  background: #000;
}

.recording-stage {
  position: relative;
}

.recording-video {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 9;
  background: #07131e;
}

/* 软解通道：SDK 注入 canvas，容器只负责占位与 16:9。 */
.hevc-stage {
  overflow: hidden;

  :deep(canvas) {
    display: block;
    max-width: 100%;
  }
}

/* 软解提示：让用户知道画面为何比平时吃 CPU。 */
.soft-decode-tip {
  position: absolute;
  top: 10px;
  right: 10px;
  padding: 3px 9px;
  font-size: 11px;
  color: #ffe6b8;
  pointer-events: none;
  background: rgb(30 22 8 / 78%);
  border: 1px solid rgb(255 190 92 / 35%);
  border-radius: 999px;
}

/* 软解自绘控制条：横排「播放按钮 + 进度条 + 时间」，贴在画面下方。 */
.hevc-controls {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 8px 12px;
  background: #0b1622;
}

.hevc-play-btn {
  flex: none;
  color: #dcebff;
  background: #1b2c3f;
  border: none;
}

.hevc-slider {
  flex: 1;
  /* el-slider 默认上下留白太大，压成控制条高度。 */
  margin: 0 -8px;

  :deep(.el-slider__runway) {
    height: 4px;
    background: #24384d;
  }

  :deep(.el-slider__bar) {
    height: 4px;
    background: var(--el-color-primary);
  }

  :deep(.el-slider__button-wrapper) {
    top: -14px;
  }

  :deep(.el-slider__button) {
    width: 10px;
    height: 10px;
    border-color: var(--el-color-primary);
  }
}

.hevc-time {
  flex: none;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  color: #9fc3e8;
  white-space: nowrap;
}

/* 失败说明覆盖在画面上；留出底部 52px 不挡原生播放控件，且不吃点击。 */
.playback-error {
  position: absolute;
  inset: 0;
  z-index: 3;
  display: grid;
  gap: 4px;
  padding: 12px 12px 52px;
  place-content: center;
  justify-items: center;
  text-align: center;
  pointer-events: none;
  background: rgb(7 19 30 / 84%);
}

.playback-error > svg {
  font-size: 26px;
  color: #f8b739;
}

.playback-error strong {
  font-size: 13px;
  color: #ffd9a0;
}

/* 针对性建议（如 H.265 编码不支持）用正常字号、允许换行，保证读得完。 */
.playback-error-hint {
  max-width: 78%;
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: rgb(255 236 204 / 88%);
  text-align: center;
}

.playback-error span {
  max-width: 92%;
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10px;
  color: rgb(255 255 255 / 58%);
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 加载层：压在画面上但不吃点击（原生控件仍可操作），层级低于失败提示。 */
.playback-loading {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: grid;
  gap: 10px;
  place-content: center;
  justify-items: center;
  font-size: 12px;
  color: rgb(214 234 255 / 82%);
  pointer-events: none;
  background: rgb(7 19 30 / 76%);
}

.playback-spinner {
  width: 26px;
  height: 26px;
  border: 2px solid rgb(120 199 210 / 28%);
  border-top-color: #78c7d2;
  border-radius: 50%;
  animation: playback-spin 0.9s linear infinite;
}

/* 片段列表里正在加载的那一条：把胶片图标换成转圈，明确「切过去了，在加载」。 */
.segment-icon-spin {
  animation: playback-spin 0.9s linear infinite;
}

@keyframes playback-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .playback-spinner,
  .segment-icon-spin {
    animation-duration: 2.4s;
  }
}

.selected-meta {
  justify-content: space-between;
  padding: 11px 13px;
}

.selected-meta span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.segment-panel {
  min-height: 100%;
  background: var(--el-fill-color-extra-light);
}

.segment-heading {
  justify-content: space-between;
  padding: 13px;
  background: var(--el-bg-color);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.segment-heading span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.segment-list {
  display: grid;
  gap: 6px;
  max-height: 430px;
  padding: 8px;
  overflow: auto;
}

.segment-item {
  gap: 8px;
  width: 100%;
  padding: 9px;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid transparent;
  border-radius: 8px;
}

.segment-item:hover,
.segment-item.active {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary-light-5);
}

.segment-icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-8);
  border-radius: 8px;
}

.segment-copy {
  display: grid;
  flex: 1;
  gap: 3px;
  min-width: 0;
}

.segment-copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  white-space: nowrap;
}

.segment-copy small,
.segment-duration {
  font-size: 10px;
  color: var(--el-text-color-secondary);
}

.segment-duration {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

@media (width <= 800px) {
  .playback-layout {
    grid-template-columns: 1fr;
  }

  .range-picker {
    width: 100% !important;
  }

  .query-hint {
    width: 100%;
    margin-left: 0;
  }

  .selected-meta {
    flex-direction: column;
    gap: 4px;
    align-items: flex-start;
  }
}
</style>
