<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onLoad, onShow, onHide } from "@dcloudio/uni-app";
import {
  LOG_TYPES,
  logOptions,
  logStudents,
  saveLog,
  today,
  type Option,
} from "@plugins/edu/miniprogram/src/api/eduClassLog";
import {
  uploadPhotos,
  uploadAnyFile,
} from "@plugins/edu/miniprogram/src/api/eduFile";
import InterviewGuide from "@plugins/edu/miniprogram/src/components/InterviewGuide.vue";
import InterviewPortrait from "@plugins/edu/miniprogram/src/components/InterviewPortrait.vue";
import InterviewRecorder, {
  type LocalRecording,
} from "@plugins/edu/miniprogram/src/components/InterviewRecorder.vue";
import { hasPermission, showApiError } from "@/utils/permissions";
import { recordingDurationMs } from "@plugins/edu/miniprogram/src/api/interviewAudio";
const typeIndex = ref(0),
  classIndex = ref(0),
  studentIndex = ref(0);
const date = ref(today());
const classOptions = ref<Option[]>([]),
  students = ref<Option[]>([]);
const canUseInPortrait = ref(true);
const title = ref(""),
  content = ref("");
const photos = ref<string[]>([]),
  saving = ref(false);
const submitted = ref(false);
const recordings = ref<LocalRecording[]>([]);
const recorderBusy = ref(false);
const pageActive = ref(true);
onShow(() => {
  pageActive.value = true;
});
onHide(() => {
  pageActive.value = false;
});
const recordMode = ref<"manual" | "audio">("manual");
const selectedType = computed(() => LOG_TYPES[typeIndex.value] ?? LOG_TYPES[0]);
const isInterview = computed(() => ["访谈", "团委谈心谈话"].includes(selectedType.value));
const availableTypes = computed(() => LOG_TYPES.filter(type => type !== "团委谈心谈话" || hasPermission("class_log:league_interview")));
function selectLogType(index: number) {
  const type = availableTypes.value[index];
  if (type) typeIndex.value = LOG_TYPES.indexOf(type);
}
const useAudio = computed(
  () => isInterview.value && recordMode.value === "audio",
);
async function chooseMode(mode: "manual" | "audio") {
  if (mode === recordMode.value || saving.value) return;
  if (recorderBusy.value) {
    uni.showToast({
      title: "请先结束录音或完成文件选择，再切换记录方式",
      icon: "none",
    });
    return;
  }
  if (mode === "manual" && recordings.value.length) {
    const yes = await new Promise<boolean>((resolve) =>
      uni.showModal({
        title: "切换为手写",
        content: "录音草稿会保留，但不会随本次手写总结提交。是否切换？",
        success: (r) => resolve(r.confirm),
        fail: () => resolve(false),
      }),
    );
    if (!yes || saving.value || recorderBusy.value) return;
  }
  recordMode.value = mode;
}
const classId = computed(
  () => classOptions.value[classIndex.value]?.value || "",
);
const className = computed(
  () => classOptions.value[classIndex.value]?.label || "请选择班级",
);
const studentChoices = computed(() => [
  { label: isInterview.value ? "请选择访谈学生" : "不指定学生", value: "" },
  ...students.value,
]);
const studentId = computed(() => studentChoices.value[studentIndex.value]?.value || "");
function openRecording() {
  if (!studentId.value) {
    uni.showToast({ title: "请先选择访谈学生", icon: "none" });
    return;
  }
  const query = `student_id=${encodeURIComponent(studentId.value)}&class_id=${encodeURIComponent(classId.value)}&day=${encodeURIComponent(date.value)}`;
  uni.navigateTo({
    url: `/pages/class-log-recording/index?${query}`,
    events: {
      interviewRecorded: (recording: LocalRecording) => {
        recordings.value = [...recordings.value, recording];
      },
    },
    fail: ({ errMsg }) => {
      console.warn("打开访谈录音页失败", errMsg);
      uni.showToast({
        title: /not found|not registered/i.test(errMsg)
          ? "当前小程序版本缺少录音页，请更新后重试"
          : "无法打开录音页面",
        icon: "none",
      });
    },
  });
}
let rosterRequest = 0;
const requestedStudent = ref("");
const requestedClass = ref("");
const requestedType = ref("");
const todoId = ref("");
async function loadStudents() {
  const request = ++rosterRequest;
  studentIndex.value = 0;
  students.value = [];
  if (!classId.value) return;
  try {
    const result = await logStudents(classId.value, date.value);
    if (request === rosterRequest) {
      students.value = result;
      if (requestedStudent.value) {
        const index = studentChoices.value.findIndex(item => item.value === requestedStudent.value);
        if (index >= 0) {
          studentIndex.value = index;
          if (!todoId.value) requestedStudent.value = "";
        }
      }
    }
  } catch (error) {
    showApiError(error);
  }
}
onLoad(async (options) => {
  // 履职待办进入填写页时，带入业务日期、班级和结构化职责类型。
  requestedClass.value = String(options?.class_id || "");
  requestedStudent.value = String(options?.student_id || "");
  todoId.value = String(options?.todo_id || "");
  requestedType.value = decodeURIComponent(String(options?.log_type || ""));
  const index = LOG_TYPES.findIndex((item) => item === requestedType.value);
  if (index >= 0) typeIndex.value = index;
  if (options?.date) date.value = String(options.date);
  if (options?.title) title.value = decodeURIComponent(String(options.title));
  try {
    classOptions.value = (await logOptions()).classes;
    const requestedIndex = classOptions.value.findIndex(
      (item) => item.value === requestedClass.value,
    );
    if (requestedIndex >= 0) classIndex.value = requestedIndex;
    else if (todoId.value) classIndex.value = -1;
  } catch (error) {
    showApiError(error);
  }
});
watch([classId, date], loadStudents);
function onClassChange(e: { detail: { value: string } }) {
  classIndex.value = Number(e.detail.value);
}
function choosePhotos() {
  if (photos.value.length >= 6) return;
  uni.chooseImage({
    count: 6 - photos.value.length,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: (result) => {
      photos.value = [...photos.value, ...result.tempFilePaths].slice(0, 6);
    },
  });
}
function removePhoto(index: number) {
  photos.value.splice(index, 1);
}
async function submit() {
  if (saving.value || submitted.value || recorderBusy.value) return;
  if (!hasPermission("class_log:create")) {
    uni.showToast({ title: "无权记录班务日志", icon: "none" });
    return;
  }
  if (todoId.value && (
    classId.value !== requestedClass.value ||
    studentId.value !== requestedStudent.value ||
    selectedType.value !== requestedType.value
  )) {
    uni.showToast({ title: "待办关联班级或学生不可用，请核对日期后重试", icon: "none" });
    return;
  }
  const missing = [
    !date.value && "日期",
    !classId.value && "班级",
    isInterview.value && !studentChoices.value[studentIndex.value]?.value && "访谈学生",
    !title.value.trim() && "标题",
    useAudio.value
      ? !recordings.value.length && "至少一段访谈录音"
      : !content.value.trim() && (isInterview.value ? "访谈总结" : "内容"),
  ].filter(Boolean);
  if (missing.length) {
    uni.showToast({ title: `请填写：${missing.join("、")}`, icon: "none" });
    return;
  }
  const payload = {
    date: date.value,
    log_type: LOG_TYPES[typeIndex.value],
    title: title.value.trim(),
    class_id: classId.value,
    student_id: studentChoices.value[studentIndex.value]?.value || null,
    content: useAudio.value ? "" : content.value.trim(),
    parent_visible: false,
    can_use_in_portrait: canUseInPortrait.value,
    ...(todoId.value ? { todo_id: todoId.value } : {}),
  };
  const audioDraft = useAudio.value ? [...recordings.value] : [];
  const photoDraft = [...photos.value];
  saving.value = true;
  try {
    const photo_ids = await uploadPhotos(photoDraft, "class_log_photo");
    const audioInputs: { file_id: string; duration_ms: number }[] = [];
    if (audioDraft.length) {
      for (const recording of audioDraft) {
        const duration_ms = recordingDurationMs(recording.duration_ms);
        recording.file_id ||= await uploadAnyFile(
          recording.path,
          "class_log_recording",
          recording.content_type || "audio/mpeg",
          50 * 1024 * 1024,
          recording.file_name || "访谈录音.mp3",
        );
        audioInputs.push({
          file_id: recording.file_id,
          duration_ms,
        });
      }
    }
    const saved = await saveLog({
      ...payload,
      photo_ids,
      recordings: audioInputs,
    });
    submitted.value = true;
    uni.showToast({ title: "班务日志已保存", icon: "success" });
    setTimeout(
      () =>
        isInterview.value
          ? uni.redirectTo({
              url: `/pages/class-log-detail/index?id=${saved.id}${audioDraft.length ? "&autoTranscribe=1" : saved.student_id ? "&offerPortrait=1" : ""}`,
            })
          : uni.navigateBack(),
      400,
    );
  } catch (error) {
    showApiError(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view class="card">
      <view class="field">
        <text class="field-label required">日期</text>
        <picker
          :disabled="saving || recorderBusy"
          mode="date"
          :value="date"
          :end="today()"
          @change="date = $event.detail.value"
        >
          <view class="picker">{{ date }}</view>
        </picker>
      </view>
      <view class="field">
        <text class="field-label required">类型</text>
        <picker
          :range="availableTypes"
          :value="availableTypes.indexOf(selectedType)"
          :disabled="!!todoId || saving || recorderBusy"
          @change="selectLogType(Number($event.detail.value))"
        >
          <view class="picker">{{ LOG_TYPES[typeIndex] }}</view>
        </picker>
      </view>
      <view class="field">
        <text class="field-label required">班级</text>
        <picker
          :disabled="!!todoId || saving || recorderBusy"
          :range="classOptions"
          range-key="label"
          :value="classIndex"
          @change="onClassChange"
        >
          <view class="picker">{{ className }}</view>
        </picker>
      </view>
      <view class="field">
        <text class="field-label" :class="{ required: isInterview }">学生</text>
        <picker
          :disabled="!!todoId || saving || recorderBusy"
          :range="studentChoices"
          range-key="label"
          :value="studentIndex"
          @change="studentIndex = Number($event.detail.value)"
        >
          <view class="picker">{{ studentChoices[studentIndex]?.label }}</view>
        </picker>
      </view>
      <InterviewPortrait v-if="isInterview" :student-id="studentId" />
      <InterviewGuide
        v-if="isInterview"
        :student-id="studentId"
        :class-id="classId"
        :day="date"
      />
      <view class="field">
        <text class="field-label required">标题</text>
        <input
          v-model="title"
          class="input"
          placeholder="如：个别谈话、周末家访"
        />
      </view>
      <view v-if="isInterview" class="field">
        <text class="field-label required">记录方式</text>
        <view class="mode-switch" role="group" aria-label="记录方式">
          <button
            :class="['mode-option', { selected: recordMode === 'manual' }]"
            :disabled="saving"
            @tap="chooseMode('manual')"
          >
            手写
          </button>
          <button
            :class="['mode-option', { selected: recordMode === 'audio' }]"
            :disabled="saving"
            @tap="chooseMode('audio')"
          >
            录音
          </button>
        </view>
        <text class="mode-hint"
          >切换会保留草稿，仅提交当前记录方式的内容。</text
        >
      </view>
      <view v-show="!useAudio" class="field">
        <text class="field-label required">{{
          isInterview ? "访谈总结" : "内容"
        }}</text>
        <textarea
          v-model="content"
          class="textarea"
          maxlength="10000"
          :disabled="saving"
          :placeholder="
            isInterview
              ? '填写本次访谈要点和后续安排，保存后直接作为画像参考，不调用AI总结'
              : '经过、谈话要点、家长反馈'
          "
        />
      </view>
      <InterviewRecorder
        v-if="isInterview"
        v-show="useAudio"
        v-model="recordings"
        :disabled="saving"
        :active="pageActive && useAudio"
        @busy="recorderBusy = $event"
        @start="openRecording"
      />
      <text v-if="useAudio" class="mode-hint audio-next"
        >保存后自动转写。转写完成后确认发言人身份，即可生成 AI 总结。文字校对选填。</text
      >
      <view class="field no-margin">
        <text class="field-label">现场照片（选填）</text>
        <view class="photo-grid">
          <image
            v-for="(src, index) in photos"
            :key="src"
            :src="src"
            class="photo"
            mode="aspectFill"
            @tap="removePhoto(index)"
          />
          <view v-if="photos.length < 6" class="upload" @tap="choosePhotos">
            <text class="plus">＋</text>
            <text>拍照</text>
          </view>
        </view>
      </view>
    </view>
    <checkbox-group v-if="isInterview" @change="canUseInPortrait = $event.detail.value.includes('yes')">
      <label class="field"><checkbox value="yes" :checked="canUseInPortrait" />纳入学生画像</label>
    </checkbox-group>
    <button
      class="btn-primary"
      :loading="saving"
      :disabled="saving || submitted || recorderBusy"
      @tap="submit"
    >
      {{ useAudio ? "保存并继续整理" : "保存日志" }}
    </button>
  </view>
</template>

<style scoped lang="scss">
.mode-switch {
  display: flex;
  gap: 12rpx;
  padding: 8rpx;
  background: #f0f4f9;
  border-radius: 18rpx;
}
.mode-option {
  flex: 1;
  margin: 0;
  padding: 20rpx 10rpx;
  font-size: 28rpx;
  line-height: 1.4;
  color: #62748a;
  border-radius: 14rpx;
  background: transparent;
}
.mode-option::after {
  border: 0;
}
.mode-option.selected {
  background: #fff;
  color: #1769e0;
  font-weight: 600;
  box-shadow: 0 3rpx 12rpx #dbe5f2;
}
.mode-hint {
  display: block;
  margin-top: 14rpx;
  color: #7b8798;
  font-size: 23rpx;
  line-height: 1.7;
}
.audio-next {
  margin-bottom: 24rpx;
}

.required::before {
  content: "* ";
  color: #ef4444;
}
.field {
  margin-bottom: 22rpx;
}
.field-label {
  display: block;
  margin-bottom: 10rpx;
  color: #6f7d91;
  font-size: 22rpx;
}
.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}
.picker,
.input {
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.textarea {
  width: 100%;
  min-height: 160rpx;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 16rpx;
}
.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
}
.photo,
.upload {
  width: 140rpx;
  height: 140rpx;
  border-radius: 14rpx;
}
.upload {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: #6e7d91;
  background: #f7f9fc;
  border: 2rpx dashed #ccd6e2;
  font-size: 20rpx;
}
.plus {
  color: #1769e0;
  font-size: 36rpx;
}
.btn-primary {
  margin-top: 28rpx;
}
</style>
