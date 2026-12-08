<script setup lang="ts">
import { ref } from "vue";
import { onLoad, onShow, onHide, onUnload } from "@dcloudio/uni-app";
import {
  getLog,
  editInterviewSummary,
  updatePortraitFromInterview,
  summaryStates,
  publishLog,
  parentFacingText,
  type ClassLog,
} from "@plugins/edu/miniprogram/src/api/eduClassLog";
import { hasPermission, showApiError } from "@/utils/permissions";
import InterviewTranscripts from "@plugins/edu/miniprogram/src/components/InterviewTranscripts.vue";
const parentSummaryDraft = ref("");
const summaryDraft = ref("");
const summaryEditVersion = ref<number>();
const savingSummary = ref(false);
const regeneratingSummary = ref(false);
let summaryDraftLogId = "";
const transcripts = ref<InstanceType<typeof InterviewTranscripts>>();
const summaryState = ref({
  ready: false,
  hasRecordings: false,
  busy: false,
  hint: "正在检查录音及校对状态",
});
const id = ref(""),
  row = ref<ClassLog | null>(null),
  saving = ref(false);
onLoad((options) => {
  id.value = String(options?.id || "");
  offerWanted.value = options?.offerPortrait === "1";
  autoTranscribe.value = options?.autoTranscribe === "1";
});
const pageActive = ref(true),
  offerWanted = ref(false),
  autoTranscribe = ref(false),
  updatingPortrait = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;
let request = 0,
  offeredHash = "";
const canUpdatePortrait = () =>
  hasPermission("student:list") && hasPermission("student:update");
function recordTime(value?: string) {
  const match = value?.match(/^\d{4}-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
  return match ? `${Number(match[1])}月${Number(match[2])}日 ${match[3]}` : value || "";
}
async function reload() {
  const seq = ++request;
  try {
    const value = await getLog(id.value);
    if (seq !== request || !pageActive.value) return;
    row.value = value;
    if (summaryDraftLogId !== value.id) {
      parentSummaryDraft.value = value.parent_summary || "";
      summaryDraftLogId = value.id;
    }
    clearTimeout(timer);
    if (
      ["pending", "processing"].includes(
        value.portrait_summary_status_code || "",
      )
    )
      timer = setTimeout(() => void reload(), 3000);
    if (
      offerWanted.value &&
      ["manual", "succeeded"].includes(
        value.portrait_summary_status_code || "",
      ) &&
      canUpdatePortrait() &&
      offeredHash !== value.portrait_summary_source_hash
    )
      void offerUpdate();
  } catch (error) {
    showApiError(error);
  }
}
function stopPolling() {
  pageActive.value = false;
  request++;
  clearTimeout(timer);
}
onHide(stopPolling);
onUnload(stopPolling);
onShow(() => {
  pageActive.value = true;
  void reload();
});
async function afterReviewed() {
  offerWanted.value = false;
  await reload();
}
async function afterSummarized() {
  offerWanted.value = !regeneratingSummary.value;
  offeredHash = "";
  await reload();
}
function editSummary() {
  if (!row.value?.portrait_summary || summaryState.value.busy || updatingPortrait.value) return;
  summaryDraft.value = row.value.portrait_summary;
  summaryEditVersion.value = row.value.version;
}
async function saveSummary() {
  if (!row.value || summaryEditVersion.value === undefined || !summaryDraft.value.trim() || savingSummary.value) return;
  savingSummary.value = true;
  try {
    const updated = await editInterviewSummary(
      { id: row.value.id, version: summaryEditVersion.value },
      summaryDraft.value.trim(),
    );
    request++;
    row.value = updated;
    summaryEditVersion.value = undefined;
    uni.showToast({ title: "访谈总结已保存", icon: "success" });
  } catch (error) {
    showApiError(error);
    await reload();
  } finally {
    savingSummary.value = false;
  }
}
async function regenerateSummary() {
  if (regeneratingSummary.value || !summaryState.value.ready) return;
  regeneratingSummary.value = true;
  try {
    if (row.value?.portrait_summary_is_revised) {
      const confirmed = await new Promise<boolean>((resolve) => uni.showModal({
        title: "重新生成总结",
        content: "生成成功后将替换当前人工修订的总结。是否继续？",
        success: result => resolve(result.confirm),
        fail: () => resolve(false),
      }));
      if (!confirmed) return;
    }
    await transcripts.value?.summarize();
    await reload();
  } finally {
    regeneratingSummary.value = false;
  }
}
async function offerUpdate() {
  const current = row.value;
  if (
    !current ||
    updatingPortrait.value ||
    !canUpdatePortrait() ||
    !["manual", "succeeded"].includes(
      current.portrait_summary_status_code || "",
    )
  )
    return;
  offeredHash = current.portrait_summary_source_hash || "";
  offerWanted.value = false;
  const answer = await new Promise<boolean>((resolve) =>
    uni.showModal({
      title: "是否更新学生画像？",
      content: "访谈依据已就绪，将结合该学生其他有效访谈和档案资料生成新画像。",
      confirmText: "更新画像",
      cancelText: "暂不更新",
      success: (result) => resolve(result.confirm),
      fail: () => resolve(false),
    }),
  );
  if (
    !answer ||
    !pageActive.value ||
    current.id !== id.value ||
    current.portrait_summary_source_hash !==
      row.value?.portrait_summary_source_hash
  )
    return;
  updatingPortrait.value = true;
  uni.showLoading({ title: "正在更新画像", mask: true });
  try {
    await updatePortraitFromInterview(current);
    uni.showToast({ title: "学生画像已更新", icon: "success" });
  } catch (error) {
    showApiError(error);
  } finally {
    updatingPortrait.value = false;
    uni.hideLoading();
  }
}
function preview(src: string) {
  if (row.value?.photos.length)
    uni.previewImage({ current: src, urls: row.value.photos });
}
async function toggleParentPublish() {
  if (!row.value || saving.value) return;
  const summary = parentSummaryDraft.value.trim();
  if (
    !row.value.parent_visible &&
    summaryState.value.hasRecordings &&
    !summary
  ) {
    uni.showToast({ title: "请填写下方家长可见摘要", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    row.value = await publishLog(
      row.value,
      row.value.parent_visible ? undefined : summary,
    );
    parentSummaryDraft.value = row.value.parent_summary || "";
    uni.showToast({
      title: row.value.parent_visible
        ? row.value.notice === "sent"
          ? `已发送给${row.value.recipients || 0}位家长`
          : "已发布给家长"
        : "已撤回",
      icon: "success",
    });
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view v-if="row" class="page-shell">
    <view class="card log-overview">
      <view class="overview-top">
        <text v-if="row.title.trim() !== row.log_type" class="overview-type">{{ row.log_type }}</text>
        <text class="overview-status" :class="{ published: row.parent_visible }">
          {{ row.parent_visible ? "已发布给家长" : "未发布给家长" }}
        </text>
      </view>
      <text class="overview-title">{{ row.title }}</text>
      <text class="overview-student">{{ row.student_name || "全班" }} · {{ row.class_name }}</text>
      <text class="overview-meta">{{ [row.teacher && `记录人 ${row.teacher}`, recordTime(row.created_at)].filter(Boolean).join(" · ") }}</text>
      <text v-if="row.content" class="body">{{ row.content }}</text>
      <text v-if="row.parent_visible" class="body soft"
        >家长摘要：{{ parentFacingText(row) }}</text
      >
    </view>
    <InterviewTranscripts
      ref="transcripts"
      v-if="['访谈', '团委谈心谈话'].includes(row.log_type)"
      :log-id="row.id"
      :active="pageActive"
      :auto-transcribe="autoTranscribe"
      @auto-transcription-started="autoTranscribe = false"
      @reviewed="afterReviewed"
      @summarized="afterSummarized"
      @summary-state="summaryState = $event"
    />
    <view v-if="['访谈', '团委谈心谈话'].includes(row.log_type) && row.student_id" class="card">
      <view class="summary-header">
        <text class="title-md">访谈总结</text>
        <button
          v-if="summaryEditVersion === undefined && row.portrait_summary
            && ['manual', 'succeeded'].includes(row.portrait_summary_status_code || '')
            && hasPermission('class_log:update')"
          class="interview-secondary"
          :disabled="regeneratingSummary || summaryState.busy || updatingPortrait"
          @tap="editSummary"
        >编辑</button>
      </view>
      <text class="hint">{{
        row.portrait_summary_status_code === "manual"
          ? "来源：班主任填写"
          : row.portrait_summary_status_code === "succeeded"
            ? row.portrait_summary_is_revised ? "来源：AI 生成 · 人工修订" : "来源：AI 生成（综合本次全部录音）"
            : summaryState.hasRecordings
              ? "总结范围：本次全部录音"
              : "来源：班主任填写"
      }}</text>
      <view class="hint"
        >手写总结直接作为画像依据，不调用 AI
        总结。有录音时，全部转写并确认至少两名实际发言人的身份后即可生成 AI 总结。文字校对选填。</view
      >
      <text
        v-if="summaryState.hasRecordings && summaryState.hint"
        class="hint"
        >{{ summaryState.hint }}</text
      >
      <text class="hint">{{
        summaryStates[row.portrait_summary_status_code || "not_applicable"]
      }}</text>
      <text v-if="row.portrait_summary_error" class="hint">{{
        row.portrait_summary_error
      }}</text>
      <textarea v-if="summaryEditVersion !== undefined" v-model="summaryDraft"
        class="portrait-summary" maxlength="10000" :disabled="savingSummary" />
      <text
        v-else-if="row.portrait_summary"
        class="body"
        >{{ row.portrait_summary }}</text
      >
      <view v-if="summaryEditVersion !== undefined" class="summary-actions">
        <button class="interview-secondary" :disabled="savingSummary" @tap="summaryEditVersion = undefined">取消</button>
        <button class="btn-primary" :loading="savingSummary" :disabled="savingSummary || !summaryDraft.trim()"
          @tap="saveSummary">保存总结</button>
      </view>
      <view v-else class="summary-actions">
        <button
          v-if="summaryState.hasRecordings && hasPermission('class_log:update')
            && (['succeeded', 'failed', 'processing'].includes(row.portrait_summary_status_code || '')
              || (row.portrait_summary_status_code === 'ready_summary' && row.portrait_summary))"
          class="interview-secondary"
          :disabled="!summaryState.ready || updatingPortrait || !pageActive || regeneratingSummary"
          :loading="summaryState.busy"
          @tap="regenerateSummary"
        >重新生成总结</button>
        <button
          v-if="['manual', 'succeeded'].includes(row.portrait_summary_status_code || '') && canUpdatePortrait()"
          class="btn-primary"
          :disabled="updatingPortrait || summaryState.busy || regeneratingSummary"
          @tap="offerUpdate"
        >更新学生画像</button>
      </view>
    </view>
    <view v-if="row.photos.length" class="card">
      <text class="title-md">现场照片</text>
      <view class="photo-grid">
        <image
          v-for="src in row.photos"
          :key="src"
          :src="src"
          class="photo"
          mode="aspectFill"
          @tap="preview(src)"
        />
      </view>
    </view>
    <view v-if="hasPermission('class_log:publish')" class="card">
      <text class="title-md">家长可见内容</text>
      <template v-if="!row.parent_visible">
        <text
          :class="[
            'parent-summary-label',
            { required: summaryState.hasRecordings },
          ]"
          >家长可见摘要{{
            summaryState.hasRecordings ? "（必填）" : "（选填）"
          }}</text
        >
        <textarea
          v-model="parentSummaryDraft"
          class="portrait-summary"
          maxlength="5000"
          :disabled="saving"
          placeholder="填写适合向家长公开的谈话要点、反馈及后续安排"
        />
        <text class="hint"
          >发布录音访谈时必须单独填写。录音转写和AI总结不会自动作为家长摘要发布。</text
        >
      </template>
      <text v-else class="body soft">{{ parentFacingText(row) }}</text>
      <view class="summary-actions">
        <button
          class="btn-primary"
          :disabled="saving"
          :loading="saving"
          @tap="toggleParentPublish"
        >
          {{ row.parent_visible ? "撤回家长可见" : "发布给家长" }}
        </button>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
@use "../../components/interview-secondary-button.scss";
.summary-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
}
.summary-header button {
  margin: 0;
}
.summary-actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 12rpx;
}
.summary-actions button {
  width: auto;
  margin: 0;
}
.parent-summary-label {
  display: block;
  margin-top: 20rpx;
  font-size: 26rpx;
}
.parent-summary-label.required::before {
  content: "* ";
  color: #e34d59;
}
.portrait-summary {
  box-sizing: border-box;
  width: 100%;
  min-height: 180rpx;
  margin: 16rpx 0;
  padding: 20rpx;
  background: #f6f8fb;
  border-radius: 12rpx;
}
.log-overview {
  margin-bottom: 20rpx;
}
.overview-top {
  display: flex;
  align-items: center;
  gap: 16rpx;
  margin-bottom: 14rpx;
}
.overview-type {
  padding: 4rpx 14rpx;
  border-radius: 8rpx;
  background: #eaf2ff;
  color: #1859a9;
  font-size: 22rpx;
}
.overview-status {
  margin-left: auto;
  color: #65758b;
  font-size: 22rpx;
}
.overview-status.published {
  color: #24745d;
}
.overview-title,
.overview-student,
.overview-meta {
  display: block;
  overflow-wrap: anywhere;
}
.overview-title {
  color: #162b45;
  font-size: 38rpx;
  font-weight: 700;
  line-height: 1.4;
}
.overview-student {
  margin-top: 12rpx;
  color: #435a74;
  font-size: 26rpx;
  line-height: 1.5;
}
.overview-meta {
  margin-top: 8rpx;
  color: #65758b;
  font-size: 23rpx;
  line-height: 1.5;
}
.body {
  display: block;
  margin-top: 16rpx;
  line-height: 1.6;
}
.body.soft {
  color: #4b5563;
  font-size: 26rpx;
}
.btn-primary.ghost {
  margin-top: 16rpx;
  background: #fff;
  color: #1769e0;
  border: 2rpx solid #1769e0;
}
.hint {
  display: block;
  margin-top: 10rpx;
  color: #8792a3;
  font-size: 22rpx;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-top: 16rpx;
}
.photo {
  width: 180rpx;
  height: 180rpx;
  border-radius: 14rpx;
}
.input {
  margin: 16rpx 0;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.btn-primary {
  margin-top: 20rpx;
}
</style>
