<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  listBatches,
  openAssignmentAttachment,
  tracking,
  dayRecord,
  saveSubmission,
  statusText,
  type Batch,
  type Student,
  type Photo,
} from "@plugins/edu/miniprogram/src/api/eduHolidayHomework";
import { uploadPhotos } from "@plugins/edu/miniprogram/src/api/eduFile";
const batches = ref<Batch[]>([]),
  batchId = ref(""),
  students = ref<Student[]>([]),
  studentId = ref(""),
  day = ref("");
const photos = ref<Photo[]>([]),
  note = ref(""),
  version = ref<number>();
const loading = ref(false),
  saving = ref(false),
  choosing = ref(false),
  ready = ref(false),
  error = ref("");
const batch = computed(() => batches.value.find((b) => b.id === batchId.value));
const student = computed(() =>
  students.value.find((s) => s.student_id === studentId.value),
);
const days = computed(() =>
  Object.keys(student.value?.days || {})
    .filter((d) => student.value?.days[d]?.status !== "future")
    .sort()
    .reverse(),
);
const busy = computed(() => loading.value || saving.value || choosing.value);
const submittedAt = ref("");
let entryBatch = "", entryStudent = "", entryDay = "";
function clearDraft() {
  ready.value = false;
  photos.value = [];
  note.value = "";
  version.value = undefined;
  submittedAt.value = "";
}
async function loadRecord() {
  clearDraft();
  error.value = "";
  if (!day.value || !studentId.value) return;
  loading.value = true;
  try {
    const data = await dayRecord(
      "family",
      batchId.value,
      studentId.value,
      day.value,
    );
    photos.value = (data.record?.photo_files || []).map((p) => ({
      id: p.id,
      url: p.url,
    }));
    note.value = data.record?.note || "";
    version.value = data.record?.version;
    submittedAt.value = data.record?.submitted_at || "";
    ready.value = true;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
async function loadStudents() {
  clearDraft();
  students.value = [];
  loading.value = true;
  error.value = "";
  try {
    if (!batchId.value) return;
    const data = await tracking("family", batchId.value);
    students.value = data.items;
    if (entryStudent && !students.value.some(s => s.student_id === entryStudent))
      throw Error("该学生不在当前账号的作业范围内");
    if (!students.value.some((s) => s.student_id === studentId.value))
      studentId.value = students.value[0]?.student_id || "";
    if (entryDay && !days.value.includes(entryDay))
      throw Error("该日期不在当前学生的应交作业范围内");
    if (!days.value.includes(day.value)) day.value = days.value[0] || "";
    entryStudent = entryDay = "";
    await loadRecord();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
async function reload() {
  clearDraft();
  loading.value = true;
  error.value = "";
  students.value = [];
  try {
    batches.value = await listBatches("family");
    if (entryBatch && !batches.value.some(b => b.id === entryBatch))
      throw Error("该作业已不存在或不在当前账号的范围内");
    if (!batches.value.some((b) => b.id === batchId.value))
      batchId.value = batches.value[0]?.id || "";
    entryBatch = "";
    await loadStudents();
  } catch (e) {
    error.value = (e as Error).message;
    batches.value = [];
  } finally {
    loading.value = false;
  }
}
function batchChange(e: { detail: { value: string | number } }) {
  if (busy.value) return;
  batchId.value = batches.value[Number(e.detail.value)]?.id || "";
  studentId.value = "";
  day.value = "";
  void loadStudents();
}
function studentChange(e: { detail: { value: string | number } }) {
  if (busy.value) return;
  studentId.value = students.value[Number(e.detail.value)]?.student_id || "";
  day.value = days.value[0] || "";
  void loadRecord();
}
function dayChange(e: { detail: { value: string | number } }) {
  if (busy.value) return;
  day.value = days.value[Number(e.detail.value)] || "";
  void loadRecord();
}
function choosePhotos() {
  if (busy.value || !ready.value || photos.value.length >= 6) return;
  choosing.value = true;
  uni.chooseImage({
    count: 6 - photos.value.length,
    sizeType: ["compressed"],
    sourceType: ["album", "camera"],
    success: async (result) => {
      try {
        const paths = Array.isArray(result.tempFilePaths)
          ? result.tempFilePaths
          : [result.tempFilePaths];
        const ids = await uploadPhotos(paths, "holiday_homework_photo");
        const files = paths.map((url, i) => ({ id: ids[i]!, url }));
        photos.value = [...photos.value, ...files];
      } catch (e) {
        uni.showToast({ title: (e as Error).message, icon: "none" });
      } finally {
        choosing.value = false;
      }
    },
    fail: () => {
      choosing.value = false;
    },
  });
}
async function save() {
  if (busy.value || !ready.value || !student.value || !day.value) return;
  if (!photos.value.length) {
    uni.showToast({ title: "请上传至少一张作业照片", icon: "none" });
    return;
  }
  saving.value = true;
  error.value = "";
  try {
    await saveSubmission(batchId.value, {
      student_id: studentId.value,
      date: day.value,
      photo_ids: photos.value.map((p) => p.id),
      note: note.value,
      ...(version.value === undefined
        ? {}
        : { expected_version: version.value }),
    });
    uni.showToast({ title: "上传成功", icon: "success" });
    await loadStudents();
  } catch (e) {
    error.value = (
      e as Error
    ).message; /* 保留草稿，不自动覆盖其他人已更新的记录。 */
  } finally {
    saving.value = false;
  }
}
function openHistory() {
  if (student.value)
    uni.navigateTo({
      url: `/pages/holiday-homework-detail/index?batch_id=${batchId.value}&student_id=${studentId.value}&mode=family`,
    });
}
onLoad(options => {
  entryBatch = batchId.value = String(options?.batch_id || "");
  entryStudent = studentId.value = String(options?.student_id || "");
  entryDay = day.value = String(options?.date || "");
  void reload();
});
</script>
<template>
  <view class="page-shell">
    <view v-if="error" class="card"
      ><text class="danger">{{ error }}</text
      ><view class="muted">重新加载将刷新记录并清空未提交的修改</view
      ><button size="mini" :disabled="busy" @tap="reload">
        重新加载
      </button></view
    >
    <view v-if="loading" class="card">加载中…</view>
    <view v-if="!loading && !error && !batches.length" class="card"
      >暂无假期作业</view
    >
    <template v-if="batch">
      <view class="card">
        <picker
          :range="batches"
          range-key="title"
          :value="batches.findIndex((b) => b.id === batchId)"
          :disabled="busy"
          @change="batchChange"
          ><view class="heading">{{ batch.title }} ▾</view></picker
        >
        <view class="muted"
          >{{ batch.start_date }} 至 {{ batch.end_date }} · 每日
          {{ batch.deadline }} 截止</view
        >
        <view v-if="batch.assignment" class="assignment">{{ batch.assignment }}</view>
        <button
          v-for="file in batch.attachments"
          :key="file.id"
          size="mini"
          @tap="openAssignmentAttachment(file)"
        >{{ file.name }}</button>
      </view>
      <view v-if="students.length" class="card">
        <picker
          :range="students.map((s) => s.student_name + ' · ' + s.class_name)"
          :value="students.findIndex((s) => s.student_id === studentId)"
          :disabled="busy"
          @change="studentChange"
          ><view class="heading"
            >{{ student?.student_name }} · {{ student?.class_name }} ▾</view
          ></picker
        >
        <view :class="student?.alert ? 'danger' : 'muted'"
          >连续未交 {{ student?.streak }} 天 · 已交
          {{ student?.submitted_count }} 天</view
        >
        <view class="muted"
          >上传一次后，连续未交天数清零；仍可补交往日作业。</view
        >
        <picker
          v-if="days.length"
          :range="days"
          :value="days.indexOf(day)"
          :disabled="busy"
          @change="dayChange"
          ><view class="date"
            >{{ day }} ▾ <text class="required">*</text> 作业日期</view
          ></picker
        >
        <view v-else class="muted">暂无已到日期的应交作业</view>
        <template v-if="day && ready">
          <view class="muted"
            >{{ student && statusText(student.days[day]?.status) }}
            {{ submittedAt }}</view
          >
          <view class="date"
            ><text class="required">*</text> 作业照片（1–6 张，每张不超过
            10 MB）</view
          >
          <view class="photos"
            ><view v-for="(photo, i) in photos" :key="i" class="photo"
              ><image :src="photo.url" mode="aspectFill" /><button
                size="mini"
                :disabled="busy"
                @tap="photos.splice(i, 1)"
              >
                移除
              </button></view
            ></view
          >
          <button v-if="photos.length < 6" :disabled="busy" @tap="choosePhotos">
            选择照片
          </button>
          <textarea
            v-model="note"
            :disabled="busy"
            :maxlength="1000"
            placeholder="补充说明（选填）"
            class="note"
          />
          <button
            class="primary"
            :loading="saving"
            :disabled="busy"
            @tap="save"
          >
            {{ version ? "更新当日作业" : "上传作业" }}
          </button>
        </template>
        <button class="history" :disabled="busy" @tap="openHistory">
          查看每日记录
        </button>
      </view>
    </template>
  </view>
</template>
<style scoped>
.primary {
  background: #2563aa;
  color: #fff;
}
.heading {
  font-size: 32rpx;
  font-weight: 600;
}
.muted {
  color: #8793a4;
  font-size: 25rpx;
  margin-top: 14rpx;
  line-height: 1.6;
}
.danger,
.required {
  color: #e34d59;
}
.assignment {
  white-space: pre-wrap;
  margin-top: 24rpx;
  line-height: 1.6;
}
.date {
  padding: 24rpx 0;
}
.photos {
  display: flex;
  flex-wrap: wrap;
  gap: 20rpx;
}
.photo {
  width: 180rpx;
  margin-bottom: 20rpx;
}
.photo image {
  width: 180rpx;
  height: 180rpx;
}
.note {
  box-sizing: border-box;
  width: 100%;
  height: 160rpx;
  background: #f6f8fb;
  padding: 20rpx;
  margin: 24rpx 0;
}
.history {
  margin-top: 24rpx;
}
</style>
