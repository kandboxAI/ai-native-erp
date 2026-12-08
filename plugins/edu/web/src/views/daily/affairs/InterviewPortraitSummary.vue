<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getLog,
  listInterviewRecordings,
  retryInterviewSummary,
  updatePortraitFromInterview,
  summaryStates,
  type ClassLog,
  type InterviewRecording,
} from "@plugins/edu/web/src/api/eduClassLog";
const props = defineProps<{ logId: string; active: boolean; offer: boolean }>();
const emit = defineEmits<{ loaded: [ClassLog] }>();
const row = ref<ClassLog>(),
  busy = ref(false),
  error = ref("");
const recordings = ref<InterviewRecording[]>([]);
const recordingError = ref("");
const recordingLoading = ref(false);
const recordingStatus = { ready: "待转写", processing: "转写中", succeeded: "转写完成", failed: "转写失败" };
let recordingRequest = 0;
function durationLabel(ms: number) {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
async function loadRecordings() {
  const request = ++recordingRequest;
  recordingLoading.value = true;
  recordingError.value = "";
  try {
    const { data } = await listInterviewRecordings(props.logId);
    if (request === recordingRequest) recordings.value = data.items;
  } catch (cause) {
    if (request === recordingRequest)
      recordingError.value = getHttpErrorMessage(cause, "访谈录音加载失败");
  } finally {
    if (request === recordingRequest) recordingLoading.value = false;
  }
}
const canUpdate = computed(
  () => hasPerms("student:list") && hasPerms("student:update"),
);
let timer: ReturnType<typeof setTimeout> | undefined,
  seq = 0,
  offered = "";
async function load() {
  const current = ++seq;
  try {
    const result = await getLog(props.logId);
    if (current !== seq || !props.active) return;
    row.value = result.data;
    error.value = "";
    emit("loaded", result.data);
    clearTimeout(timer);
    if (
      ["pending", "processing"].includes(
        row.value.portrait_summary_status_code || "",
      )
    )
      timer = setTimeout(() => void load(), 3000);
    if (
      props.offer &&
      canUpdate.value &&
      ["manual", "succeeded"].includes(
        row.value.portrait_summary_status_code || "",
      ) &&
      offered !== row.value.portrait_summary_source_hash
    )
      void update();
  } catch (e) {
    if (current === seq)
      error.value = getHttpErrorMessage(e, "摘要状态加载失败");
  }
}
async function retry() {
  if (!row.value || busy.value) return;
  const logId = row.value.id;
  let completed = false;
  busy.value = true;
  try {
    await retryInterviewSummary(row.value);
    await load();
    completed = row.value?.portrait_summary_status_code === "succeeded";
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "总结失败"));
  } finally {
    busy.value = false;
  }
  if (completed && props.active && props.logId === logId && canUpdate.value)
    void update();
}
async function update() {
  const current = row.value,
    generation = seq;
  if (!current || busy.value || !canUpdate.value) return;
  offered = current.portrait_summary_source_hash || "";
  try {
    await ElMessageBox.confirm(
      "访谈依据已就绪，将结合其他有效访谈和档案资料生成新画像。",
      "是否更新学生画像？",
      { confirmButtonText: "更新画像", cancelButtonText: "暂不更新" },
    );
  } catch {
    return;
  }
  if (!props.active || generation !== seq || current.id !== props.logId) return;
  busy.value = true;
  try {
    await updatePortraitFromInterview(current);
    ElMessage.success("学生画像已更新");
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "画像更新失败"));
  } finally {
    busy.value = false;
  }
}
watch(
  () => [props.logId, props.active],
  () => {
    seq++;
    clearTimeout(timer);
    row.value = undefined;
    recordingRequest++;
    recordings.value = [];
    recordingError.value = "";
    recordingLoading.value = false;
    offered = "";
    if (props.active && props.logId) {
      void load();
      void loadRecordings();
    }
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  seq++;
  recordingRequest++;
  clearTimeout(timer);
});
</script>
<template>
  <section v-if="active" class="interview-summary">
    <h3>访谈录音</h3>
    <p v-if="recordingLoading">正在加载录音…</p>
    <template v-else-if="recordingError">
      <el-alert :title="recordingError" type="warning" :closable="false" />
      <el-button link type="primary" @click="loadRecordings">重新加载录音</el-button>
    </template>
    <p v-else-if="!recordings.length">暂无录音</p>
    <div v-for="(recording, index) in recordings" :key="recording.id" class="recording-item">
      <div class="recording-heading">
        <strong>录音 {{ index + 1 }} · {{ durationLabel(recording.duration_ms) }}</strong>
        <el-tag size="small" effect="plain">{{ recordingStatus[recording.status_code] }}</el-tag>
      </div>
      <template v-if="recording.audio">
        <div>{{ recording.audio.file_name }}</div>
        <audio controls preload="none" :src="recording.audio.url" :aria-label="`播放录音 ${index + 1}`" />
      </template>
      <p v-else>录音文件暂不可用</p>
    </div>
  </section>
  <el-alert v-if="error" :title="error" type="warning" :closable="false" />
  <section
    v-if="row && ['访谈', '团委谈心谈话'].includes(row.log_type) && row.student_id"
    class="interview-summary"
  >
    <h3>访谈总结</h3>
    <p>
      {{
        row.portrait_summary_status_code === "manual"
          ? "来源：班主任填写"
          : row.portrait_summary_status_code === "succeeded"
            ? row.portrait_summary_is_revised ? "来源：AI 生成 · 人工修订" : "来源：AI 生成（综合本次全部录音）"
            : "总结范围：本次全部录音"
      }}
    </p>
    <el-tag>{{
      summaryStates[row.portrait_summary_status_code || "not_applicable"]
    }}</el-tag>
    <el-alert
      v-if="row.portrait_summary_error"
      :title="row.portrait_summary_error"
      type="warning"
      :closable="false"
    />
    <p
      v-if="row.portrait_summary"
      class="summary-text"
    >
      {{ row.portrait_summary }}
    </p>
    <el-button
      data-action="primary"
      v-if="
        ['ready_summary', 'failed'].includes(
          row.portrait_summary_status_code || '',
        ) && hasPerms('class_log:update')
      "
      :loading="busy"
      @click="retry"
      >AI总结</el-button
    >
    <el-button
      data-action="primary"
      v-if="
        ['manual', 'succeeded'].includes(
          row.portrait_summary_status_code || '',
        ) && canUpdate
      "
      type="primary"
      :loading="busy"
      @click="update"
      >更新学生画像</el-button
    >
  </section>
</template>
<style scoped>
.interview-summary {
  margin: 18px 0;
}
.interview-summary > p {
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.summary-text {
  white-space: pre-wrap;
}
.recording-item {
  margin-top: 12px;
  padding: 12px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  overflow-wrap: anywhere;
}
.recording-heading {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.recording-item audio {
  display: block;
  width: 100%;
  margin-top: 8px;
}
</style>
