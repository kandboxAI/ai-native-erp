<script setup lang="ts">
import { computed, getCurrentInstance, ref } from "vue";
import { onLoad, onShow, onHide, onUnload } from "@dcloudio/uni-app";
import {
  listRecordings,
  reviewTranscript,
  saveSpeakerIdentities,
  recordingTime,
  type InterviewRecording,
} from "@plugins/edu/miniprogram/src/api/classLogRecording";
import { fileUrl } from "@plugins/edu/miniprogram/src/api/eduFile";
import { getLog, retryInterviewSummary } from "@plugins/edu/miniprogram/src/api/eduClassLog";
import { appStore } from "@/store/app";
import { hasPermission, showApiError } from "@/utils/permissions";
const logId = ref(""),
  recordingId = ref(""),
  mode = ref("dialogue"),
  row = ref<InterviewRecording | null>(null);
const loading = ref(false),
  saving = ref(false),
  editing = ref(false),
  error = ref(""),
  page = ref(1);
const originalIdentities = ref("");
const pageInstance = getCurrentInstance()?.proxy as {
  getOpenerEventChannel?: () => { emit: (event: string) => void };
} | null;
const summarizing = ref(false);
const recordings = ref<InterviewRecording[]>([]);
const recordingNumber = computed(() => recordings.value.findIndex(item => item.id === recordingId.value) + 1);
function nextUnmarked(items: InterviewRecording[]) {
  return items.find(item => item.id !== recordingId.value && item.status_code === "succeeded"
    && item.segments.some(segment => !segment.speaker_role_key));
}
const nextRecording = computed(() => nextUnmarked(recordings.value));
const waitingForTranscription = computed(() =>
  recordings.value.some(item => item.status_code !== "succeeded"),
);
const studentName = ref("");
const teacherName = ref("");
const identities = computed(() => [
  { role: "homeroom_teacher", name: teacherName.value, label: `班主任 · ${teacherName.value}` },
  { role: "student", name: studentName.value, label: `学生 · ${studentName.value}` },
]);
let reloadOnReturn = false;
const canEdit = computed(() => hasPermission("class_log:update"));
let player: UniApp.InnerAudioContext | undefined,
  disposed = false;
const speakers = computed(() => {
  const values = new Map<
    string,
    { key: string; label: string; role: string }
  >();
  for (const segment of row.value?.segments || [])
    if (!values.has(segment.speaker_key))
      values.set(segment.speaker_key, {
        key: segment.speaker_key,
        label: segment.speaker_label,
        role: segment.speaker_role_key || "",
      });
  return [...values.values()];
});
const visibleSegments = computed(
  () => row.value?.segments.slice((page.value - 1) * 30, page.value * 30) || [],
);
const pages = computed(() =>
  Math.max(1, Math.ceil((row.value?.segments.length || 0) / 30)),
);
function samples(key: string) {
  return (row.value?.segments || [])
    .filter((s) => s.speaker_key === key)
    .slice(0, 2);
}
function setIdentity(key: string, identity: (typeof identities.value)[number]) {
  for (const segment of row.value?.segments || []) {
    if (segment.speaker_key !== key) continue;
    segment.speaker_role_key = identity.role;
    segment.speaker_label = identity.name;
  }
}
function selectIdentity(key: string, selected: number) {
  const identity = identities.value[selected];
  if (!identity) return;
  setIdentity(key, identity);
  if (speakers.value.length === 2) {
    const other = speakers.value.find(speaker => speaker.key !== key);
    const otherIdentity = identities.value[1 - selected];
    if (other && otherIdentity) setIdentity(other.key, otherIdentity);
  }
}
function changeSpeaker(id: string, index: string) {
  const selected = speakers.value[Number(index)],
    segment = row.value?.segments.find((s) => s.id === id);
  if (selected && segment)
    Object.assign(segment, {
      speaker_key: selected.key,
      speaker_label: selected.label,
      speaker_role_key: selected.role,
    });
}
function splitSpeaker(id: string) {
  const segment = row.value?.segments.find((s) => s.id === id);
  if (segment) {
    segment.speaker_key = `manual_${Date.now()}_${id.slice(0, 8)}`;
    segment.speaker_label = "新增发言人";
    segment.speaker_role_key = "";
  }
}
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [result, log] = await Promise.all([
      listRecordings(logId.value),
      mode.value === "speakers" ? getLog(logId.value) : null,
    ]);
    if (disposed) return;
    recordings.value = result.items;
    teacherName.value = appStore.state.account?.displayName?.trim() || log?.teacher?.trim() || "本人";
    studentName.value = log?.student_name?.trim() || "学生";
    row.value = result.items.find((r) => r.id === recordingId.value) || null;
    if (!row.value) error.value = "录音不存在或已删除";
    originalIdentities.value = JSON.stringify(speakers.value);
  } catch (e) {
    if (!disposed) error.value = e instanceof Error ? e.message : "加载失败";
  } finally {
    if (!disposed) loading.value = false;
  }
}
onLoad((options) => {
  logId.value = String(options?.logId || "");
  recordingId.value = String(options?.recordingId || "");
  mode.value = options?.mode === "speakers" ? "speakers" : "dialogue";
  uni.setNavigationBarTitle({
    title: mode.value === "speakers" ? "标注发言人" : "对话记录",
  });
  void load();
});
function play(begin = 0) {
  if (!row.value?.audio) return;
  player ||= uni.createInnerAudioContext();
  player.stop();
  player.startTime = begin / 1000;
  player.src = fileUrl(row.value.audio.url);
  player.play();
}
onHide(() => player?.stop());
onUnload(() => {
  disposed = true;
  player?.destroy();
});
async function save() {
  if (!row.value || saving.value || !canEdit.value) return;
  if (
    mode.value === "speakers" &&
    speakers.value.some((s) => !identities.value.some(identity => identity.role === s.role))
  ) {
    uni.showToast({
      title: "请选择每位发言人的身份",
      icon: "none",
    });
    return;
  }
  if (
    row.value.segments.some((s) => !s.text.trim() || !s.speaker_label.trim())
  ) {
    uni.showToast({ title: "发言内容及发言人名称不能为空", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    if (mode.value === "speakers") {
      row.value = await saveSpeakerIdentities(
        logId.value,
        row.value,
        speakers.value.map((s) => ({
          speaker_key: s.key,
          speaker_label: identities.value.find(identity => identity.role === s.role)!.name,
          speaker_role_key: s.role,
        })),
      );
      const result = await listRecordings(logId.value);
      recordings.value = result.items;
      const next = nextUnmarked(result.items);
      if (next) {
        player?.stop();
        recordingId.value = next.id;
        row.value = next;
        originalIdentities.value = JSON.stringify(speakers.value);
        uni.pageScrollTo({ scrollTop: 0, duration: 0 });
        uni.showToast({ title: "请继续标注下一段录音", icon: "none" });
        return;
      }
      if (result.can_summarize) {
        summarizing.value = true;
        await retryInterviewSummary({ id: logId.value });
        pageInstance?.getOpenerEventChannel?.()?.emit("interviewSummarized");
        uni.showToast({ title: "AI 总结已生成", icon: "success" });
      } else {
        uni.showToast({ title: result.summary_hint || "身份标注已保存", icon: "none" });
      }
    } else {
      await reviewTranscript(logId.value, row.value);
      uni.showToast({ title: "文字校对已保存", icon: "success" });
    }
    uni.navigateBack();
  } catch (e) {
    showApiError(e);
  } finally {
    saving.value = false;
    summarizing.value = false;
  }
}
onShow(() => {
  if (reloadOnReturn) {
    reloadOnReturn = false;
    void load();
  }
});
async function openDialogue() {
  if (JSON.stringify(speakers.value) !== originalIdentities.value) {
    const yes = await new Promise<boolean>((resolve) =>
      uni.showModal({
        title: "尚未保存身份标注",
        content: "进入对话页会放弃当前未保存的身份标注，是否继续？",
        success: (r) => resolve(r.confirm),
        fail: () => resolve(false),
      }),
    );
    if (!yes) return;
  }
  reloadOnReturn = true;
  uni.navigateTo({
    url: `/pages/class-log-transcript/index?logId=${encodeURIComponent(logId.value)}&recordingId=${encodeURIComponent(recordingId.value)}&mode=dialogue`,
  });
}
</script>
<template>
  <view class="page-shell">
    <view v-if="loading" class="card">正在加载…</view>
    <view v-else-if="error" class="card"
      ><text>{{ error }}</text
      ><button size="mini" class="interview-secondary" @tap="load">重新加载</button></view
    >
    <template v-else-if="row">
      <view class="card"
        ><text class="title-md">{{
          mode === "speakers" ? "确认实际发言人身份" : "访谈对话记录"
        }}</text
        ><text class="hint"
          >录音 {{ recordingNumber }} / {{ recordings.length }} · {{ recordingTime(row.duration_ms) }} ·
          {{ row.segments.length }}段发言</text
        >
        <view class="actions">
          <button class="audio-icon-button" aria-label="播放录音" :disabled="!row.audio" @tap="play()">
            <view class="play-icon" aria-hidden="true" />
          </button>
          <button class="audio-icon-button" aria-label="停止播放" @tap="player?.stop()">
            <view class="stop-icon" aria-hidden="true" />
          </button>
        </view>
        <text class="hint">{{
          mode === "speakers"
            ? "结合发言示例判断身份。识别出两位发言人时，选定一位会自动补齐另一位。"
            : "文字校对为选填。默认查看原始识别或已校对文本，可按需修改文字及句子归属。"
        }}</text>
      </view>
      <template v-if="mode === 'speakers'">
        <view
          v-for="(speaker, index) in speakers"
          :key="speaker.key"
          class="card"
        >
          <text class="title-md">发言人 {{ index + 1 }}{{ identities.some(identity => identity.role === speaker.role) ? ` · ${identities.find(identity => identity.role === speaker.role)?.name}` : "" }}</text>
          <text class="label required">身份</text>
          <view class="identity-options">
            <button v-for="(identity, optionIndex) in identities" :key="identity.role"
              class="interview-secondary identity-option" :class="{ selected: speaker.role === identity.role }"
              :disabled="!canEdit || saving" @tap="selectIdentity(speaker.key, optionIndex)">
              {{ identity.label }}
            </button>
          </view>
          <view
            v-for="sample in samples(speaker.key)"
            :key="sample.id"
            class="sample"
            ><text class="time" @tap="play(sample.begin_ms)"
              >▶ {{ recordingTime(sample.begin_ms) }} 试听</text
            ><text class="body"
              >{{ sample.text.slice(0, 160)
              }}{{ sample.text.length > 160 ? "…" : "" }}</text
            ></view
          >
        </view>
        <view class="card"
          ><text class="hint"
            >发言人被混合或句子归属错误？可到对话记录调整，保存后返回重新标注身份。</text
          ><button size="mini" class="interview-secondary" :disabled="saving" @tap="openDialogue">
            查看对话 / 校对（选填）</button
          ><button
            v-if="canEdit"
            class="btn-primary"
            :disabled="saving"
            :loading="saving"
            @tap="save"
          >
            {{ summarizing ? "正在生成 AI 总结…" : nextRecording ? "标注下一段录音" : waitingForTranscription ? "保存本段标注" : "标注并生成AI总结" }}
          </button></view
        >
      </template>
      <template v-else>
        <view class="card"
          ><button
            v-if="canEdit"
            size="mini" class="interview-secondary"
            :disabled="saving"
            @tap="editing = !editing"
          >
            {{ editing ? "结束编辑" : "校对文字（选填）" }}</button
          ><text class="hint"
            >{{
              row.is_reviewed ? "已进行文字校对" : "机器转写，未进行文字校对"
            }}；{{ page }} / {{ pages }} 页</text
          ></view
        >
        <view v-for="segment in visibleSegments" :key="segment.id" class="card">
          <text class="time" @tap="play(segment.begin_ms)"
            >▶ {{ recordingTime(segment.begin_ms) }} ·
            {{ segment.speaker_label }}</text
          >
          <template v-if="editing"
            ><picker
              :range="speakers"
              range-key="label"
              :value="speakers.findIndex((s) => s.key === segment.speaker_key)"
              @change="changeSpeaker(segment.id, $event.detail.value)"
              ><view class="input"
                >发言人：{{ segment.speaker_label }} ▾</view
              ></picker
            ><button size="mini" class="interview-secondary" @tap="splitSpeaker(segment.id)">
              该句属于另一名新发言人</button
            ><textarea
              v-model="segment.text"
              class="textarea"
              maxlength="10000"
              auto-height
            />
          </template>
          <text v-else class="body">{{ segment.text }}</text>
        </view>
        <view class="card"
          ><view class="actions"
            ><button size="mini" class="interview-secondary" :disabled="page <= 1" @tap="page--">
              上一页</button
            ><text>{{ page }} / {{ pages }}</text
            ><button size="mini" class="interview-secondary" :disabled="page >= pages" @tap="page++">
              下一页
            </button></view
          ><button
            v-if="editing && canEdit"
            class="btn-primary"
            :disabled="saving"
            :loading="saving"
            @tap="save"
          >
            保存文字校对
          </button></view
        >
      </template>
    </template>
  </view>
</template>
<style scoped lang="scss">
@use "../../components/interview-secondary-button.scss";
.hint {
  display: block;
  color: #7b8798;
  font-size: 24rpx;
  line-height: 1.7;
  margin: 18rpx 0;
}
.label {
  display: block;
  font-size: 26rpx;
  margin: 20rpx 0 12rpx;
}
.required::before {
  content: "* ";
  color: #e34d59;
}
.input,
.textarea {
  box-sizing: border-box;
  width: 100%;
  padding: 20rpx;
  background: #f6f8fb;
  border-radius: 12rpx;
  font-size: 28rpx;
}
.textarea {
  margin-top: 16rpx;
  min-height: 120rpx;
}
.sample {
  margin-top: 24rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid #edf1f6;
}
.body {
  display: block;
  white-space: pre-wrap;
  line-height: 1.8;
  margin: 16rpx 0;
  font-size: 28rpx;
}
.time {
  color: #1769e0;
  font-size: 25rpx;
}
.actions {
  display: flex;
  gap: 16rpx;
  align-items: center;
  flex-wrap: wrap;
}
.identity-options {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
}
button.identity-option {
  margin: 0;
  padding: 14rpx 18rpx;
  border-radius: 12rpx;
  background: #f6f8fb;
  color: #334155;
  font-size: 25rpx;
  line-height: 1.4;
}
.identity-option.selected {
  background: #e9f2ff;
  color: #1768c3;
  font-weight: 600;
}
.identity-option::after {
  border: 0;
}
.audio-icon-button {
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
.audio-icon-button::after {
  border: 0;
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
  margin: 16rpx 0;
}
</style>
