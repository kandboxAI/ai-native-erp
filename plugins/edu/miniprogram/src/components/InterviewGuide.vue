<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  getInterviewGuide,
  type InterviewGuide,
} from "@plugins/edu/miniprogram/src/api/eduClassLog";
import { hasPermission } from "@/utils/permissions";
const props = defineProps<{
  studentId: string;
  classId: string;
  day: string;
  inSession?: boolean;
}>();
const guide = ref<InterviewGuide | null>(null),
  busy = ref(false),
  error = ref(""),
  open = ref(false),
  index = ref(0),
  followUp = ref(false);
let requestId = 0;
const allowed = computed(
  () =>
    !!props.studentId &&
    !!props.classId &&
    !!props.day &&
    hasPermission("student:list") &&
    hasPermission("class_log:create"),
);
const steps = computed(() =>
  guide.value
    ? [
        { focus: "轻松开场", question: guide.value.opening, follow_up: "" },
        ...guide.value.questions,
        { focus: "约定后续行动", question: guide.value.closing, follow_up: "" },
      ]
    : [],
);
const current = computed(() => steps.value[index.value]);
const disabledHint = computed(() =>
  !props.studentId
    ? "选择学生后，自动读取其最新画像的访谈提纲"
    : !hasPermission("student:list")
      ? "需要学生画像查看权限"
      : "提问建议来自该生最新画像",
);
watch(
  () => [props.studentId, props.classId, props.day, allowed.value],
  () => {
    requestId++;
    guide.value = null;
    busy.value = false;
    error.value = "";
    open.value = false;
    index.value = 0;
    followUp.value = false;
    if (allowed.value) void loadGuide();
  },
  { immediate: true },
);
onBeforeUnmount(() => requestId++);
async function loadGuide() {
  if (!allowed.value || busy.value) return;
  const request = ++requestId;
  busy.value = true;
  error.value = "";
  try {
    const value = await getInterviewGuide(
      props.studentId,
      props.classId,
      props.day,
    );
    if (request !== requestId) return;
    guide.value = value;
    index.value = 0;
    followUp.value = false;
  } catch (cause) {
    if (request === requestId)
      error.value =
        cause instanceof Error ? cause.message : "读取访谈提纲失败，请重试";
  } finally {
    if (request === requestId) busy.value = false;
  }
}
function toggle() {
  if (allowed.value || guide.value) open.value = !open.value;
}
function selectQuestion(nextIndex: number) {
  index.value = nextIndex;
  followUp.value = false;
}
</script>
<template>
  <view class="guide-host" :class="{ 'in-session': inSession }">
    <view>
      <view
        class="guide-entry"
        role="button"
        :aria-disabled="inSession || !allowed || busy"
        :aria-expanded="inSession || open"
        :tabindex="!inSession && allowed && !busy ? 0 : -1"
        @tap="!inSession && allowed && !busy && toggle()"
        @keydown.enter.prevent="!inSession && allowed && !busy && toggle()"
        @keydown.space.prevent="!inSession && allowed && !busy && toggle()"
      >
        <text class="entry-title">AI辅助访谈</text>
        <text v-if="!inSession" class="entry-action">{{ open ? "收起提纲" : "查看提纲" }}</text>
      </view>
      <text v-if="!allowed || (!inSession && (busy || error))" class="hint entry-hint">{{
        busy ? "正在读取访谈提纲…" : error || disabledHint
      }}</text>
    </view>
    <view v-if="allowed && (inSession || open)" class="guide-panel">
      <scroll-view
        v-if="current"
        scroll-x
        class="question-outline"
        :scroll-into-view="'guide-step-' + index"
      >
        <view class="outline-items">
          <button
            v-for="(_, i) in steps"
            :id="'guide-step-' + i"
            :key="i"
            size="mini" class="interview-secondary"
            :class="{ chosen: index === i }"
            @tap="selectQuestion(i)"
          >
            {{ i === 0 ? "开场" : i === steps.length - 1 ? "结束" : i }}
          </button>
        </view>
      </scroll-view>
      <scroll-view
        scroll-y
        class="guide-scroll"
        :scroll-into-view="current ? 'guide-question-' + index : ''"
      >
        <view v-if="busy" class="panel-message"
          >正在读取访谈提纲…<text v-if="inSession" class="hint"
            >可以继续录音，无需停留等待。</text
          ></view
        >
        <view v-else-if="error" class="panel-message"
          ><text class="error">{{ error }}</text
          ><button size="mini" class="interview-secondary" :disabled="!allowed" @tap="loadGuide">
            重新读取
          </button></view
        >
        <template v-else-if="current">
          <view :id="'guide-question-' + index" class="question-card"
            ><text class="question-index"
              >{{ index > 0 && index < steps.length - 1 ? `第 ${index} 问 · ` : ""
              }}{{ current.focus }}</text
            ><text class="question">{{ current.question }}</text
            ><button
              v-if="current.follow_up"
              size="mini" class="interview-secondary follow-button"
              @tap="followUp = !followUp"
            >
              {{ followUp ? "收起追问" : "展开可选追问" }}</button
            ><text v-if="followUp" class="follow-text">{{
              current.follow_up
            }}</text></view
          >
          <view class="question-navigation"
            ><button
              size="mini" class="interview-secondary"
              :disabled="index === 0"
              @tap="selectQuestion(index - 1)"
            >
              上一问</button
            ><button
              size="mini" class="interview-secondary"
              :disabled="index === steps.length - 1"
              @tap="selectQuestion(index + 1)"
            >
              下一问
            </button></view
          >
          <view v-if="guide" class="source-footer">
            <text class="hint">
              参考画像 v{{ guide.portrait_version_no }} ·
              仅供访谈准备，不作为学生事实结论
            </text>
          </view>
        </template>
      </scroll-view>
    </view>
  </view>
</template>
<style scoped lang="scss">
@use "./interview-secondary-button.scss";
.guide-host {
  margin: 0 0 24rpx;
  border: 1rpx solid #dce8fa;
  border-radius: 18rpx;
  background: #f6f9ff;
  overflow: hidden;
}
.guide-entry {
  display: flex;
  gap: 16rpx;
  align-items: center;
  justify-content: space-between;
  padding: 22rpx;
  background: #1768c3;
  color: #fff;
}
.guide-entry[aria-disabled="true"] {
  background: #e9f2fc;
  color: #20548c;
}
.entry-title {
  display: block;
  font-size: 27rpx;
  font-weight: 600;
}
.hint {
  display: block;
  margin-top: 10rpx;
  font-size: 22rpx;
  line-height: 1.6;
  color: #718299;
}
.entry-action {
  flex-shrink: 0;
  font-size: 24rpx;
}
.entry-hint {
  margin: 0;
  padding: 12rpx 22rpx;
}
.guide-panel {
  background: #fff;
  border-top: 1rpx solid #e4ecf7;
}
.guide-scroll {
  height: 520rpx;
  max-height: 44vh;
}
.panel-message {
  padding: 30rpx;
  line-height: 1.8;
  font-size: 26rpx;
}
.error {
  color: #c0392b;
  display: block;
  margin-bottom: 20rpx;
}
.question-card {
  padding: 24rpx;
}
.question-index {
  font-size: 23rpx;
  color: #557fae;
}
.question {
  display: block;
  margin: 20rpx 0;
  font-size: 32rpx;
  font-weight: 600;
  line-height: 1.7;
  color: #203c5c;
}
.follow-button {
  margin: 16rpx 0;
  color: #1769e0;
}
.follow-text {
  display: block;
  background: #f2f6fc;
  border-radius: 12rpx;
  padding: 18rpx;
  color: #4e657e;
  font-size: 26rpx;
  line-height: 1.7;
}
.question-navigation {
  display: flex;
  gap: 24rpx;
  justify-content: space-between;
  padding: 0 24rpx 22rpx;
}
.question-navigation button {
  flex: 1;
  margin: 0;
}
.source-footer {
  padding: 10rpx 24rpx 24rpx;
}
.question-outline {
  width: 100%;
  border-bottom: 1rpx solid #e4ecf7;
  background: #f6f9ff;
  white-space: nowrap;
}
.outline-items {
  display: inline-flex;
  gap: 8rpx;
  padding: 12rpx 20rpx;
}
.outline-items button {
  flex: none;
  margin: 0;
  min-width: 48rpx;
  padding: 0 10rpx;
  font-size: 24rpx;
  line-height: 56rpx;
  color: #6b7d92;
}
.outline-items .chosen {
  color: #1769e0;
  background: #e9f2ff;
  font-weight: 600;
}
.in-session {
  display: flex;
  flex-direction: column;
  height: 100%;
  box-sizing: border-box;
  margin: 0;
}
.in-session .guide-panel {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.in-session .guide-scroll {
  flex: 1;
  height: 0;
  max-height: none;
}
</style>
