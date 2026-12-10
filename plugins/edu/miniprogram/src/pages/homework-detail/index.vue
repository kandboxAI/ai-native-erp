<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onPullDownRefresh } from "@dcloudio/uni-app";
import { uploadAnyFile, uploadPhoto, type FileItem } from "@/api/systemFile";
import {
  HOMEWORK_SCENE,
  returnHomework, enableHomeworkCorrections, homeworkHistory,
  type HomeworkSubmissionView, type HomeworkCorrection,
  homeworkOptions,
  reviewHomework,
  sampleHomework,
  homeworkDetail,
  myHomeworkRecipients,
  submitHomework,
  type HomeworkRecipient,
  type HomeworkTask,
} from "@plugins/edu/miniprogram/src/api/eduHomeworkCollection";

const taskId = ref("");
const capabilities = ref({
  can_manage: false,
  can_review: false,
  can_submit: false,
});
const teacherView = computed(
  () => capabilities.value.can_manage || capabilities.value.can_review,
);
const comment = ref("");
const reviewing = ref(false);
const historyVisible = ref(false);
const historyRows = ref<HomeworkSubmissionView[]>([]);
const historyCorrections = ref<HomeworkCorrection[]>([]);
const historyPage = ref(1);
const historyTotal = ref(0);
async function showHistory(page = 1) {
  const recipientId = activeRecipient.value?.id;
  if (!recipientId) return;
  try {
    const data = await homeworkHistory(recipientId, page);
    if (activeRecipient.value?.id !== recipientId) return;
    historyRows.value = data.list; historyCorrections.value = data.corrections;
    historyPage.value = page; historyTotal.value = data.total; historyVisible.value = true;
  } catch (error) { uni.showToast({ title: (error as Error).message || "历史加载失败", icon: "none" }); }
}
async function enableCorrections() {
  if (!task.value) return;
  const result = await uni.showModal({ title: "启用订正流程", content: "启用后允许首次迟交，原提交和批阅历史保留。" });
  if (!result.confirm) return;
  try { await enableHomeworkCorrections(task.value.id); await load(); }
  catch (error) { uni.showToast({ title: (error as Error).message, icon: "none" }); }
}
async function returnForCorrection() {
  if (!submitted.value || !comment.value.trim() || reviewing.value) return;
  reviewing.value = true;
  try {
    const result = await returnHomework(submitted.value.id, comment.value.trim());
    uni.showToast({ title: result.notice_pending ? "已退回，通知待登记" : "已退回订正", icon: "none" });
    comment.value = ""; await load();
  } catch (error) { uni.showToast({ title: (error as Error).message || "退回失败", icon: "none" }); }
  finally { reviewing.value = false; }
}
async function review() {
  if (!submitted.value || !comment.value.trim() || reviewing.value) return;
  reviewing.value = true;
  try {
    await reviewHomework(submitted.value.id, comment.value.trim());
    comment.value = "";
    await load();
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "批阅失败",
      icon: "none",
    });
  } finally {
    reviewing.value = false;
  }
}
async function toggleSample() {
  if (!activeRecipient.value) return;
  try {
    await sampleHomework(
      activeRecipient.value.id,
      !activeRecipient.value.is_sampled,
    );
    await load();
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "抽查设置失败",
      icon: "none",
    });
  }
}
const loading = ref(true);
const submitting = ref(false);
const uploading = ref(false);
const task = ref<HomeworkTask | null>(null);
const loadError = ref("");
const recipients = ref<HomeworkRecipient[]>([]);
const activeRecipientId = ref("");
const recipientSearch = ref("");
const recipientOptions = computed(() => {
  const query = recipientSearch.value.trim().toLowerCase();
  return recipients.value.filter(row => !query ||
    row.student_name?.toLowerCase().includes(query) || row.student_no?.toLowerCase().includes(query)
  ).map(row => ({ id: row.id, label: `${row.student_name} · ${row.status_label}` }));
});
const recipientIndex = computed(() => Math.max(0, recipientOptions.value.findIndex(row => row.id === activeRecipientId.value)));
const note = ref("");
const fileIds = ref<string[]>([]);
const uploadToKnowledge = ref(true);
const fileNames = ref<string[]>([]);

function chooseRecipient(id: string) {
  if (!id || reviewing.value || id === activeRecipientId.value) return;
  activeRecipientId.value = id;
  historyVisible.value = false;
  historyRows.value = [];
  historyCorrections.value = [];
  comment.value = "";
}

const activeRecipient = computed(
  () =>
    recipients.value.find((row) => row.id === activeRecipientId.value) ||
    recipients.value[0] ||
    null,
);
const submitted = computed(() => activeRecipient.value?.submission || null);
const canSubmit = computed(
  () =>
    capabilities.value.can_submit &&
    !teacherView.value &&
    !!activeRecipient.value &&
    !!activeRecipient.value?.can_submit,
);

function deadlineText(value: string) {
  const date = new Date(String(value || ""));
  if (Number.isNaN(date.getTime())) return String(value || "");
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

async function load() {
  if (!taskId.value) return;
  loading.value = true;
  loadError.value = "";
  try {
    const [detail, rows, options] = await Promise.all([
      homeworkDetail(taskId.value),
      myHomeworkRecipients(taskId.value),
      homeworkOptions(),
    ]);
    capabilities.value = options;
    task.value = detail;
    historyVisible.value = false;
    recipients.value = rows || [];
    if (!rows.some((row) => row.id === activeRecipientId.value))
      activeRecipientId.value = rows?.[0]?.id || detail.my_recipient_id || "";
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : "作业加载失败";
    uni.showToast({
      title: (error as Error).message || "作业加载失败",
      icon: "none",
    });
  } finally {
    loading.value = false;
    uni.stopPullDownRefresh();
  }
}

async function addImages() {
  if (uploading.value) return;
  const res = await uni.chooseImage({ count: 9, sizeType: ["compressed"] });
  const paths: string[] = (res as any)?.tempFilePaths || [];
  // H5 的临时地址是 `blob:` 串，取不到文件名：用选择器带回的 `tempFiles[].name`
  const names: string[] = ((res as any)?.tempFiles || []).map(
    (item: any) => item?.name || "",
  );
  await upload(
    paths,
    (path, index) =>
      uploadPhoto(path, HOMEWORK_SCENE, names[index] || undefined),
    names,
  );
}

async function addDocuments() {
  if (uploading.value) return;
  const chooser = (uni as any).chooseMessageFile;
  if (typeof chooser !== "function") {
    uni.showToast({
      title: "当前环境不支持选择文件，请改用图片",
      icon: "none",
    });
    return;
  }
  const res = await chooser({ count: 9, type: "file" });
  const files: { path: string; name: string; type?: string }[] =
    (res as any)?.tempFiles || [];
  await upload(
    files.map((item) => item.path),
    (path, index) =>
      uploadAnyFile(
        path,
        HOMEWORK_SCENE,
        files[index]?.type || "application/octet-stream",
        undefined,
        files[index]?.name || undefined,
      ),
    files.map((item) => item.name || ""),
  );
}

async function upload(
  paths: string[],
  send: (path: string, index: number) => Promise<string>,
  names: string[] = [],
) {
  if (!paths.length) return;
  uploading.value = true;
  uni.showLoading({ title: "上传中…" });
  try {
    for (let index = 0; index < paths.length; index += 1) {
      const path = paths[index];
      if (!path) continue;
      const id = await send(path, index);
      fileIds.value.push(id);
      // H5 的 path 是 blob 地址，不能直接拿来当文件名
      fileNames.value.push(names[index] || path.split("/").pop() || id);
    }
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "附件上传失败",
      icon: "none",
    });
  } finally {
    uni.hideLoading();
    uploading.value = false;
  }
}

function removeFile(index: number) {
  fileIds.value.splice(index, 1);
  fileNames.value.splice(index, 1);
}

async function submit() {
  if (submitting.value) return;
  const recipientId = activeRecipient.value?.id;
  if (!recipientId) {
    uni.showToast({ title: "未找到你的作业任务", icon: "none" });
    return;
  }
  if (!fileIds.value.length) {
    uni.showToast({ title: "请至少上传一份作业附件", icon: "none" });
    return;
  }
  submitting.value = true;
  uni.showLoading({ title: "提交中…" });
  try {
    const { knowledge_sync: sync } = await submitHomework(recipientId, {
      attachment_ids: fileIds.value,
      note: note.value,
      upload_to_knowledge: uploadToKnowledge.value,
    });
    fileIds.value = [];
    fileNames.value = [];
    note.value = "";
    uploadToKnowledge.value = true;
    uni.hideLoading();
    if (sync && (sync.failed || sync.drafts)) {
      const details = [
        sync.failed ? `${sync.failed} 个附件同步失败` : "",
        sync.drafts ? `${sync.drafts} 个附件已存为知识库草稿` : "",
      ].filter(Boolean);
      uni.showModal({ title: "作业已提交", content: details.join("，"), showCancel: false });
    } else {
      uni.showToast({ title: sync?.archived ? "已提交并同步附件" : "提交成功", icon: "success" });
    }
    await load();
  } catch (error) {
    uni.showToast({
      title: (error as Error).message || "提交失败",
      icon: "none",
    });
  } finally {
    uni.hideLoading();
    submitting.value = false;
  }
}

async function preview(file: FileItem) {
  if (!file.url) {
    uni.showToast({ title: "附件暂不可打开，请刷新后重试", icon: "none" });
    return;
  }
  if (file.file_kind === "image" || file.content_type?.startsWith("image/")) {
    uni.previewImage({ urls: [file.url], current: file.url });
    return;
  }
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    window.open(file.url, "_blank", "noopener,noreferrer");
    return;
  }
  uni.showLoading({ title: "正在打开附件" });
  try {
    const downloaded = await uni.downloadFile({ url: file.url });
    if (downloaded.statusCode !== 200 || !downloaded.tempFilePath) throw new Error("附件下载失败，请刷新后重试");
    const extension = (file.file_name || file.name).split(".").pop()?.toLowerCase();
    const fileType = ["doc", "docx", "xls", "xlsx", "ppt", "pptx", "pdf"].find(value => value === extension);
    await uni.openDocument({ filePath: downloaded.tempFilePath, fileType, showMenu: true });
  } catch (error) {
    uni.showToast({ title: error instanceof Error ? error.message : "当前无法打开此附件", icon: "none" });
  } finally {
    uni.hideLoading();
  }
}

onLoad((query?: Record<string, string>) => {
  taskId.value = query?.id || "";
  load();
});
onPullDownRefresh(() => load());
</script>

<template>
  <view class="hd-page">
    <view v-if="loading" class="hd-empty"><text>加载中…</text></view>
    <view v-else-if="loadError" class="hd-block hd-empty" @tap="load">{{ loadError }} · 点击重试</view>

    <template v-else-if="task">
      <view class="hd-head">
        <text class="hd-title">{{ task.title }}</text>
        <view class="hd-meta">
          <text>{{ task.course_name }} · {{ task.class_name }}</text>
          <text>{{ task.teacher_name }}</text>
        </view>
        <view class="hd-meta">
          <text>截止 {{ deadlineText(task.deadline_at) }}</text>
          <text class="hd-status">{{ task.status_label }}</text>
        </view>
      </view>

      <view v-if="teacherView" class="hd-block overview">
        <view><text class="overview-value">{{ task.submitted_count }}/{{ task.student_count }}</text><text>已提交</text></view>
        <view><text class="overview-value">{{ task.reviewed_count }}</text><text>已批阅</text></view>
        <view><text class="overview-value">{{ task.pending_count }}</text><text>待提交</text></view>
      </view>
      <view class="hd-block">
        <text class="block-title">作业要求</text>
        <text class="block-body">{{
          task.description || "教师未填写说明"
        }}</text>
      </view>

      <view v-if="teacherView" class="hd-block">
        <text class="block-title">学生提交情况</text>
        <input v-if="recipients.length > 1" v-model="recipientSearch" class="recipient-field" :disabled="reviewing" placeholder="按姓名或学号搜索" />
        <picker :range="recipientOptions" range-key="label" :value="recipientIndex" :disabled="reviewing || !recipientOptions.length"
          @change="chooseRecipient(recipientOptions[Number($event.detail.value)]?.id || '')">
          <view class="recipient-field">{{ activeRecipient ? `${activeRecipient.student_name} · ${activeRecipient.status_label}` : '暂无学生' }} ▾</view>
        </picker>
        <text v-if="recipientSearch && !recipientOptions.length" class="hd-tip">未找到匹配的学生</text>
      </view>
      <view v-else-if="recipients.length > 1" class="hd-block">
        <text class="block-title">提交对象</text>
        <view class="hd-chips">
          <view
            v-for="row in recipients"
            :key="row.id"
            class="hd-chip"
            :class="{ active: activeRecipientId === row.id }"
            @click="chooseRecipient(row.id)"
          >
            <text>{{ row.student_name }}（{{ row.status_label }}）</text>
          </view>
        </view>
      </view>

      <view v-if="submitted" class="hd-block">
        <text class="block-title">
          已提交（第 {{ submitted.version_no }} 版 ·
          {{ submitted.submitted_at.slice(0, 16).replace("T", " ") }}）
        </text>
        <text v-if="submitted.note" class="block-body">{{
          submitted.note
        }}</text>
        <view class="hd-files">
          <view
            v-for="file in submitted.attachments"
            :key="file.id"
            class="hd-file"
            @click="preview(file)"
          >
            <text>{{ file.file_name || file.name }}</text>
          </view>
        </view>
        <view v-if="submitted.reviewed_at" class="hd-review">
          <text>批阅：{{ submitted.comment || "教师未填写评语" }}</text>
          <text v-if="submitted.score_level_code"
            >等级：{{ submitted.score_level_code }}</text
          >
        </view>
        <text v-else class="hd-tip">教师尚未批阅</text>
      </view>

      <view v-if="activeRecipient?.correction" class="hd-block">
        <text class="block-title">第 {{ activeRecipient.correction.round_no }} 轮订正</text>
        <text class="block-body">{{ activeRecipient.correction.reason }}</text>
        <text class="hd-tip">订正期限：{{ deadlineText(activeRecipient.correction.deadline_at) }}</text>
        <text v-if="activeRecipient.correction.is_overdue" class="hd-tip">{{ activeRecipient.correction.state === "pending" ? "本轮已逾期；仍可提交并保留逾期标记。" : "本轮订正为逾期提交，标记已保留。" }}</text>
      </view>
      <view v-if="submitted" class="hd-block"><button @click="showHistory(1)">查看版本与批阅对照</button></view>
      <view v-if="historyVisible" class="hd-block">
        <view v-for="version in historyRows" :key="version.id" class="hd-review">
          <text>第 {{ version.version_no }} 版 · {{ deadlineText(version.submitted_at) }}</text>
          <text>提交说明：{{ version.note || '无' }}</text><text>批阅：{{ version.comment || '未批阅' }} {{ version.score_level_code }}</text>
          <view v-for="file in version.attachments" :key="file.id" class="hd-file" @click="preview(file)"><text>{{ file.file_name || file.name }}</text></view>
          <template v-for="correction in historyCorrections" :key="correction.id"><text v-if="correction.submission_id === version.id">第 {{ correction.round_no }} 轮退回：{{ correction.reason }}；期限 {{ deadlineText(correction.deadline_at) }}</text></template>
        </view>
        <button v-if="historyPage > 1" @click="showHistory(historyPage - 1)">上一页</button>
        <button v-if="historyPage * 10 < historyTotal" @click="showHistory(historyPage + 1)">下一页</button>
      </view>
      <view v-if="teacherView && !task?.correction_enabled && capabilities.can_manage" class="hd-block"><button @click="enableCorrections">为此任务启用订正流程</button></view>
      <view v-if="teacherView && activeRecipient" class="hd-block review-card">
        <text class="block-title"
          >{{ activeRecipient.student_name }} ·
          {{ activeRecipient.status_label }}</text
        >
        <button v-if="capabilities.can_review" class="secondary-button" :disabled="reviewing" @click="toggleSample">
          {{ activeRecipient.is_sampled ? "取消抽查标记" : "标记为抽查" }}
        </button>
        <text v-if="!submitted" class="hd-tip">该学生尚未提交作业。</text>
        <template v-if="submitted && capabilities.can_review">
          <textarea
            v-model="comment"
            class="hd-textarea"
            placeholder="填写批阅意见"
            :maxlength="2000"
          />
          <button
            type="primary"
            :loading="reviewing"
            :disabled="reviewing || !comment.trim()"
            @click="review"
          >
            保存批阅
          </button>
          <button v-if="task?.correction_enabled" class="secondary-button" :disabled="reviewing || !comment.trim()" @click="returnForCorrection">退回订正（{{ task.correction_hours }} 小时）</button>
        </template>
      </view>
      <view v-if="canSubmit" class="hd-block">
        <text class="block-title">
          {{ activeRecipient?.correction ? "提交本轮订正（保留旧版本）" : submitted ? "追加提交版本" : "提交作业" }}
        </text>
        <textarea
          v-model="note"
          class="hd-textarea"
          placeholder="给老师的说明（选填，2000 字内）"
          :maxlength="2000"
        />
        <view class="hd-actions">
          <view class="hd-btn" @click="addImages"
            ><text>拍照 / 相册</text></view
          >
          <view class="hd-btn" @click="addDocuments"
            ><text>选择文件</text></view
          >
        </view>
        <view v-if="fileNames.length" class="hd-files">
          <view
            v-for="(name, index) in fileNames"
            :key="`${name}-${index}`"
            class="hd-file"
            @click="removeFile(index)"
          >
            <text>{{ name }} ✕</text>
          </view>
        </view>
        <checkbox-group
          class="hd-knowledge-option"
          @change="uploadToKnowledge = $event.detail.value.includes('yes')"
        >
          <label><checkbox value="yes" :checked="uploadToKnowledge" :disabled="submitting" />上传到知识库</label>
        </checkbox-group>
        <text class="hd-tip">班级已绑定启用的知识库时，附件按该库的读取权限共享。</text>
        <view
          class="hd-submit"
          :class="{ disabled: submitting }"
          @click="submit"
        >
          <text>{{ submitting ? "提交中…" : "确认提交" }}</text>
        </view>
      </view>
      <view v-else-if="!teacherView" class="hd-empty"
        ><text>{{ activeRecipient?.submit_block_reason || "当前账号无提交权限" }}</text></view
      >
    </template>
  </view>
</template>

<style scoped>
.hd-page {
  min-height: 100vh;
  box-sizing: border-box;
  padding: 24rpx 24rpx calc(48rpx + env(safe-area-inset-bottom));
  background: #f4f7fb;
}
.hd-head {
  padding: 28rpx;
  color: #fff;
  background: linear-gradient(135deg, #1769e0, #4f8ff7);
  border-radius: 26rpx;
}
.hd-title {
  font-size: 36rpx;
  font-weight: 700;
}
.hd-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
  justify-content: space-between;
  margin-top: 10rpx;
  font-size: 24rpx;
  opacity: 0.9;
}
.hd-status {
  padding: 2rpx 14rpx;
  background: rgba(255, 255, 255, 0.22);
  border-radius: 999rpx;
}
.hd-block {
  padding: 26rpx;
  margin-top: 20rpx;
  background: #fff;
  border-radius: 22rpx;
}
.block-title {
  font-size: 28rpx;
  font-weight: 600;
  color: #1f2733;
}
.block-body {
  display: block;
  margin-top: 12rpx;
  font-size: 26rpx;
  line-height: 1.6;
  color: #4a5568;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.overview { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 12rpx; text-align: center; color: #526b85; font-size: 23rpx; }
.overview > view { padding: 12rpx 4rpx; border-radius: 12rpx; background: #f0f6fe; }
.overview-value { display: block; font-size: 32rpx; font-weight: 650; color: #1769cb; }
.recipient-field { display: block; box-sizing: border-box; width: 100%; min-height: 82rpx; height: auto; margin-top: 14rpx; padding: 16rpx; border: 1rpx solid #dbe7f5; border-radius: 12rpx; background: #f6f9fd; font-size: 27rpx; line-height: 1.5; overflow-wrap: anywhere; }
.review-card button { margin: 14rpx 0 0; font-size: 28rpx; }
.secondary-button { color: #1769cb; background: #edf5ff; }
.hd-chips {
  display: flex;
  flex-wrap: wrap;
  margin-top: 16rpx;
}
.hd-chip {
  padding: 12rpx 22rpx;
  margin: 0 16rpx 16rpx 0;
  font-size: 24rpx;
  color: #6b7688;
  background: #f1f4f9;
  border-radius: 999rpx;
}
.hd-chip.active {
  color: #1769e0;
  background: #e8f1ff;
}
.hd-files {
  display: flex;
  flex-wrap: wrap;
  margin-top: 16rpx;
}
.hd-file {
  padding: 12rpx 20rpx;
  margin: 0 16rpx 16rpx 0;
  font-size: 24rpx;
  color: #1769e0;
  background: #e8f1ff;
  border-radius: 14rpx;
  max-width: 100%;
  box-sizing: border-box;
  overflow-wrap: anywhere;
}
.hd-review {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
  margin-top: 16rpx;
  font-size: 26rpx;
  color: #1f9254;
}
.hd-tip {
  display: block;
  margin-top: 12rpx;
  font-size: 24rpx;
  color: #8a94a6;
}
.hd-knowledge-option {
  margin-top: 20rpx;
  font-size: 26rpx;
}
.hd-textarea {
  width: 100%;
  min-height: 160rpx;
  padding: 20rpx;
  margin-top: 16rpx;
  font-size: 26rpx;
  background: #f7f9fc;
  border-radius: 16rpx;
  box-sizing: border-box;
}
.hd-actions {
  display: flex;
  margin-top: 16rpx;
}
.hd-btn {
  padding: 16rpx 28rpx;
  margin-right: 16rpx;
  font-size: 26rpx;
  color: #1769e0;
  background: #e8f1ff;
  border-radius: 16rpx;
}
.hd-submit {
  padding: 24rpx 0;
  margin-top: 24rpx;
  font-size: 30rpx;
  font-weight: 600;
  color: #fff;
  text-align: center;
  background: #1769e0;
  border-radius: 18rpx;
}
.hd-submit.disabled {
  background: #9dbcf0;
}
.hd-empty {
  padding: 80rpx 0;
  font-size: 26rpx;
  color: #8a94a6;
  text-align: center;
}
</style>
