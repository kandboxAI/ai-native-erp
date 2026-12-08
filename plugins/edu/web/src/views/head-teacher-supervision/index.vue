<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getSupervisionCameras,
  type SupervisionCamera
} from "@plugins/edu/web/src/api/eduHeadTeacherSupervision";
import CameraCard from "./components/CameraCard.vue";
import PlaybackDialog from "./components/PlaybackDialog.vue";

defineOptions({ name: "HeadTeacherSupervisionMonitor" });

interface CheckpointPhase {
  key: "waiting" | "upcoming" | "active" | "finished";
  label: string;
  detail: string;
}

const loading = ref(false);
const loadError = ref("");
const cameras = ref<SupervisionCamera[]>([]);
const now = ref(new Date());
const playbackVisible = ref(false);
const playbackCamera = ref<SupervisionCamera | null>(null);
let clockTimer: number | undefined;

const pad = (value: number) => String(value).padStart(2, "0");

const currentClock = computed(
  () =>
    `${pad(now.value.getHours())}:${pad(now.value.getMinutes())}:${pad(
      now.value.getSeconds()
    )}`
);

const currentDate = computed(() => {
  const weekdays = [
    "星期日",
    "星期一",
    "星期二",
    "星期三",
    "星期四",
    "星期五",
    "星期六"
  ];
  return `${now.value.getFullYear()}年${now.value.getMonth() + 1}月${now.value.getDate()}日 ${weekdays[now.value.getDay()]}`;
});

function eventTime(camera: SupervisionCamera, base = now.value) {
  const [hour, minute] = camera.checkpointTime.split(":").map(Number);
  const date = new Date(base);
  date.setHours(hour, minute, 0, 0);
  return date;
}

function formatCountdown(milliseconds: number) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  return hours > 0
    ? `${hours}小时${pad(minutes)}分${pad(rest)}秒`
    : `${minutes}分${pad(rest)}秒`;
}

function checkpointPhase(camera: SupervisionCamera): CheckpointPhase {
  const difference = eventTime(camera).getTime() - now.value.getTime();
  const minute = 60 * 1000;
  if (difference > 15 * minute) {
    return {
      key: "waiting",
      label: "未开始",
      detail: `距监督时间 ${formatCountdown(difference)}`
    };
  }
  if (difference > 0) {
    return {
      key: "upcoming",
      label: "即将开始",
      detail: `${formatCountdown(difference)} 后开始`
    };
  }
  if (difference >= -10 * minute) {
    return {
      key: "active",
      label: "监督中",
      detail: `已开始 ${formatCountdown(Math.abs(difference))}`
    };
  }
  return {
    key: "finished",
    label: "已结束",
    detail: "今日监督时间已结束"
  };
}

const nextCheckpoint = computed(() => {
  if (!cameras.value.length) return null;
  const sorted = [...cameras.value].sort((a, b) =>
    a.checkpointTime.localeCompare(b.checkpointTime)
  );
  const today = sorted.find(
    camera => eventTime(camera).getTime() > now.value.getTime()
  );
  if (today) {
    const target = eventTime(today);
    return {
      camera: today,
      target,
      dayLabel: "今天",
      countdown: formatCountdown(target.getTime() - now.value.getTime())
    };
  }
  const camera = sorted[0];
  const target = eventTime(camera);
  target.setDate(target.getDate() + 1);
  return {
    camera,
    target,
    dayLabel: "明天",
    countdown: formatCountdown(target.getTime() - now.value.getTime())
  };
});

const onlineCount = computed(
  () => cameras.value.filter(camera => camera.status === "online").length
);
const activeCount = computed(
  () =>
    cameras.value.filter(camera => checkpointPhase(camera).key === "active")
      .length
);
const emptySlotCount = computed(() => Math.max(0, 9 - cameras.value.length));

async function loadCameras(showSuccess = false) {
  loading.value = true;
  loadError.value = "";
  try {
    const result = await getSupervisionCameras();
    if (result.code !== 0) throw new Error(result.message || "点位加载失败");
    cameras.value = [...(result.data || [])].sort((a, b) =>
      a.checkpointTime.localeCompare(b.checkpointTime)
    );
    if (showSuccess) message("监控点位已刷新", { type: "success" });
  } catch (error) {
    loadError.value = getHttpErrorMessage(error, "点位加载失败");
    message(loadError.value, { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openPlayback(camera: SupervisionCamera) {
  playbackCamera.value = camera;
  playbackVisible.value = true;
}

onMounted(() => {
  void loadCameras();
  clockTimer = window.setInterval(() => {
    now.value = new Date();
  }, 1000);
});

onBeforeUnmount(() => window.clearInterval(clockTimer));
</script>

<template>
  <ReListPresentation>
  <main v-loading="loading" class="supervision-page list-presentation-container">
    <ReListHeading title="监督看板">
          <p>{{ currentDate }} · {{ currentClock }}</p>
          <template #actions><el-tag effect="plain">设备接口</el-tag></template>
    </ReListHeading>

    <el-alert
      v-if="loadError"
      :title="loadError"
      type="error"
      show-icon
      :closable="false"
    >
      <template #default>
        <el-button data-action="primary" link type="primary" @click="loadCameras()"
          >重新加载</el-button
        >
      </template>
    </el-alert>

    <section v-if="nextCheckpoint" class="next-checkpoint">
      <div class="next-icon">
        <IconifyIconOnline icon="ri:timer-flash-line" />
      </div>
      <div class="next-copy">
        <span>下一监督任务</span>
        <strong
          >{{ nextCheckpoint.camera.checkpointName }} ·
          {{ nextCheckpoint.camera.location }}</strong
        >
      </div>
      <div class="next-time">
        <span
          >{{ nextCheckpoint.dayLabel }}
          {{ nextCheckpoint.camera.checkpointTime }}</span
        >
        <strong>{{ nextCheckpoint.countdown }}</strong>
      </div>
    </section>

    <section class="schedule-strip" aria-label="今日监督时间点">
      <div
        v-for="camera in cameras"
        :key="camera.id"
        class="schedule-item"
        :class="`is-${checkpointPhase(camera).key}`"
      >
        <span class="schedule-dot" />
        <div>
          <strong>{{ camera.checkpointTime }}</strong>
          <span>{{ camera.checkpointName }}</span>
          <small>{{ camera.location }}</small>
        </div>
      </div>
    </section>

    <section class="monitor-section">
      <header class="section-heading">
        <div>
          <h2>实时监控</h2>
          <p>固定九宫格 · 监督点位不随时间自动换位</p>
        </div>
        <div class="section-actions">
          <span class="status-summary online">
            <i />{{ onlineCount }} 路在线
          </span>
          <span v-if="activeCount" class="status-summary active">
            {{ activeCount }} 项监督中
          </span>
          <el-button data-action="primary" @click="loadCameras(true)">
            <IconifyIconOnline icon="ri:refresh-line" class="mr-1" />刷新点位
          </el-button>
        </div>
      </header>

      <div class="monitor-grid">
        <CameraCard
          v-for="camera in cameras"
          :key="camera.id"
          :camera="camera"
          :phase="checkpointPhase(camera)"
          :current-time="currentClock"
          :paused="playbackVisible"
          @playback="openPlayback"
        />

        <article
          v-for="index in emptySlotCount"
          :key="`empty-${index}`"
          class="empty-camera"
        >
          <div class="empty-camera-icon">
            <IconifyIconOnline icon="ri:add-circle-line" />
          </div>
          <strong>待接入设备</strong>
          <span>预留监控位 {{ cameras.length + index }}</span>
        </article>
      </div>
    </section>

    <PlaybackDialog v-model="playbackVisible" :camera="playbackCamera" />
  </main>

  </ReListPresentation>
</template>

<style scoped>
.supervision-page {
  display: grid;
  gap: 14px;
  padding: 18px;
}

.page-hero,
.hero-copy,
.hero-title-row,
.next-checkpoint,
.section-heading,
.section-actions,
.status-summary {
  display: flex;
  align-items: center;
}

.page-hero {
  justify-content: space-between;
  padding: 20px 24px;
  background:
    radial-gradient(circle at 82% 12%, rgb(79 160 205 / 13%), transparent 28%),
    linear-gradient(120deg, #eef7ff 0%, #f8fcff 62%, #fff 100%);
  border: 1px solid #d9e8f6;
  border-radius: 14px;
}

.hero-copy {
  gap: 14px;
  min-width: 0;
}

.hero-icon {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 50px;
  height: 50px;
  font-size: 26px;
  color: #2368b5;
  background: #dcecff;
  border-radius: 14px;
}

.hero-title-row {
  flex-wrap: wrap;
  gap: 8px;
}

.hero-title-row h1 {
  margin: 0;
  font-size: 21px;
}

.hero-copy p,
.section-heading p {
  margin: 5px 0 0;
  color: var(--el-text-color-secondary);
}

.clock-panel {
  display: grid;
  flex: 0 0 auto;
  gap: 2px;
  padding-left: 28px;
  text-align: right;
}

.clock-panel strong {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 24px;
  color: #174f82;
}

.clock-panel span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.next-checkpoint {
  gap: 12px;
  padding: 13px 16px;
  background: linear-gradient(90deg, #fff9ed, #fffdf8);
  border: 1px solid #f6dfae;
  border-radius: 12px;
}

.next-icon {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  font-size: 20px;
  color: #c87b15;
  background: #fff0d0;
  border-radius: 10px;
}

.next-copy {
  display: grid;
  flex: 1;
  gap: 2px;
}

.next-copy span,
.next-time span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.next-copy strong {
  font-size: 14px;
}

.next-time {
  display: grid;
  gap: 2px;
  text-align: right;
}

.next-time strong {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: #ad6711;
}

.schedule-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.schedule-item {
  position: relative;
  display: flex;
  gap: 9px;
  min-width: 0;
  padding: 11px 13px;
}

.schedule-item + .schedule-item {
  border-left: 1px solid var(--el-border-color-lighter);
}

.schedule-item > div {
  display: grid;
  gap: 1px;
  min-width: 0;
}

.schedule-item strong {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 14px;
}

.schedule-item span:not(.schedule-dot) {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.schedule-item small {
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.schedule-dot {
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  margin-top: 5px;
  background: var(--el-color-info-light-3);
  border: 2px solid var(--el-bg-color);
  border-radius: 50%;
  box-shadow: 0 0 0 2px var(--el-border-color);
}

.schedule-item.is-upcoming {
  background: var(--el-color-warning-light-9);
}

.schedule-item.is-upcoming .schedule-dot {
  background: var(--el-color-warning);
  box-shadow: 0 0 0 2px var(--el-color-warning-light-5);
}

.schedule-item.is-active {
  background: var(--el-color-success-light-9);
}

.schedule-item.is-active .schedule-dot {
  background: var(--el-color-success);
  box-shadow: 0 0 0 2px var(--el-color-success-light-5);
}

.schedule-item.is-finished {
  opacity: 0.66;
}

.monitor-section {
  padding: 16px;
  background: var(--el-bg-color-page);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
}

.section-heading {
  justify-content: space-between;
  margin-bottom: 13px;
}

.section-heading h2 {
  margin: 0;
  font-size: 17px;
}

.section-heading p {
  font-size: 12px;
}

.section-actions {
  gap: 9px;
}

.status-summary {
  gap: 5px;
  padding: 5px 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 13px;
}

.status-summary i {
  width: 7px;
  height: 7px;
  background: var(--el-color-success);
  border-radius: 50%;
}

.status-summary.active {
  color: var(--el-color-success-dark-2);
  background: var(--el-color-success-light-9);
  border-color: var(--el-color-success-light-5);
}

.monitor-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.empty-camera {
  display: grid;
  place-items: center;
  align-content: center;
  min-width: 0;
  min-height: 240px;
  color: var(--el-text-color-placeholder);
  background: linear-gradient(
    135deg,
    rgb(245 247 250 / 75%),
    rgb(250 251 252 / 90%)
  );
  border: 1px dashed var(--el-border-color);
  border-radius: 12px;
}

.empty-camera-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  margin-bottom: 8px;
  font-size: 24px;
  background: var(--el-fill-color);
  border-radius: 50%;
}

.empty-camera strong {
  font-size: 13px;
  font-weight: 500;
}

.empty-camera span {
  margin-top: 3px;
  font-size: 11px;
}

@media (width <= 1180px) {
  .monitor-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .schedule-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .schedule-item + .schedule-item {
    border-left: 0;
  }

  .schedule-item {
    border-right: 1px solid var(--el-border-color-lighter);
    border-bottom: 1px solid var(--el-border-color-lighter);
  }
}

@media (width <= 720px) {
  .supervision-page {
    padding: 12px;
  }

  .page-hero,
  .section-heading {
    flex-direction: column;
    gap: 12px;
    align-items: flex-start;
  }

  .clock-panel {
    padding-left: 64px;
    text-align: left;
  }

  .next-time {
    min-width: 82px;
  }

  .schedule-strip,
  .monitor-grid {
    grid-template-columns: 1fr;
  }

  .section-actions {
    flex-wrap: wrap;
  }

  .empty-camera {
    min-height: 190px;
  }
}
</style>
