<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import {
  createDigitalResumeEvidence,
  generateDigitalResumeVideo,
  getDigitalResumeVideoFile,
  getMyDigitalResume,
  getMyDigitalResumePdf,
  getMyDigitalResumeVideo,
  saveDigitalResumeToPersonalKnowledge,
  setDigitalResumeConsent,
  updateDigitalResumeEvidence,
  type DigitalResumeItem,
  type DigitalResumeMine,
  type DigitalResumeVideoJob,
} from "@plugins/edu/web/src/api/eduStudentDigitalResume";
import { uploadFile, discardFile } from "@/api/systemFile";
import { getHttpErrorMessage } from "@/utils/http";

const EVIDENCE_FILE_SCENE = "edu_student_digital_resume_evidence";
const MAX_FILE_BYTES = 20 * 1024 * 1024;
const MAX_ARCHIVE_BYTES = 20 * 1024 * 1024;

const loading = ref(false);
const loadError = ref("");
const student = ref<DigitalResumeMine["student"]>();
const items = ref<DigitalResumeItem[]>([]);
const activeTab = ref<"growth" | "resume">("growth");
const visibleItems = computed(() => items.value);
const resumeItems = computed(() =>
  items.value.filter(
    (item) =>
      ["verified", "self_attested"].includes(item.status) &&
      item.resumeEligible &&
      item.consentScopes.includes("resume"),
  ),
);
const verifiedCount = computed(
  () => items.value.filter((item) => item.status === "verified").length,
);
const pendingCount = computed(
  () => items.value.filter((item) => item.status === "pending").length,
);

const formVisible = ref(false);
const saving = ref(false);
const editingItem = ref<DigitalResumeItem | null>(null);
const selectedFiles = ref<File[]>([]);
const form = reactive({
  title: "",
  summary: "",
  contribution: "",
  result: "",
  activityStartDate: "",
  activityEndDate: "",
  participants: "",
  capabilityTags: "",
  evidenceLinks: "",
});
const formError = ref("");

const videoDestination = ref<
  | "academic_transfer"
  | "vocational_admission"
  | "manufacturing"
  | "new_media"
  | "entrepreneurship"
>("new_media");
const targetPosition = ref("");
const videoJob = ref<DigitalResumeVideoJob | null>(null);
const videoGenerating = ref(false);
const videoError = ref("");
const videoUrl = ref("");
const videoDestinationOptions = [
  { value: "academic_transfer", label: "对口升学" },
  { value: "vocational_admission", label: "高职单招" },
  { value: "manufacturing", label: "制造业就业" },
  { value: "new_media", label: "新媒体就业" },
  { value: "entrepreneurship", label: "自主创业" },
] as const;

const exporting = ref(false);
const archiving = ref(false);
const archiveError = ref("");
const pendingArchive = ref<{ blob: Blob; fileName: string } | null>(null);
let videoPollTimer: ReturnType<typeof setInterval> | undefined;

function canAuthorizeApplication(item: DigitalResumeItem) {
  return Boolean(
    item.evidenceId &&
    item.eventComplete &&
    (item.status === "verified" ||
      (item.status === "self_attested" && item.sourceType === "project")),
  );
}

function canEdit(item: DigitalResumeItem) {
  return Boolean(
    item.evidenceId &&
    (["returned", "verified", "self_attested"].includes(item.status) ||
      (item.status === "draft" && item.kind === "project")),
  );
}

function splitValues(value: string) {
  return [
    ...new Set(
      value
        .split(/[\n,，]/)
        .map((part) => part.trim())
        .filter(Boolean),
    ),
  ];
}

function resetForm(item?: DigitalResumeItem) {
  editingItem.value = item ?? null;
  selectedFiles.value = [];
  formError.value = "";
  Object.assign(form, {
    title: item?.title ?? "",
    summary: item?.summary ?? "",
    contribution: item?.contribution ?? "",
    result: item?.result ?? "",
    activityStartDate: item?.activityStartDate ?? "",
    activityEndDate: item?.activityEndDate ?? "",
    participants: item?.participants.join(", ") ?? student.value?.name ?? "",
    capabilityTags: item?.capabilityTags.join(", ") ?? "",
    evidenceLinks: item?.evidenceLinks.join("\n") ?? "",
  });
  formVisible.value = true;
}

function onFilesSelected(event: Event) {
  const input = event.target as HTMLInputElement;
  const files = Array.from(input.files ?? []);
  input.value = "";
  if (files.length > 10) {
    formError.value = "佐证附件最多选择 10 个文件。";
    return;
  }
  const oversized = files.find((file) => file.size > MAX_FILE_BYTES);
  if (oversized) {
    formError.value = `文件“${oversized.name}”超过 20 MB。`;
    return;
  }
  selectedFiles.value = files;
  formError.value = "";
}

async function loadResume() {
  loading.value = true;
  loadError.value = "";
  try {
    const response = await getMyDigitalResume();
    student.value = response.data.student;
    items.value = response.data.items;
  } catch (error) {
    items.value = [];
    loadError.value = getHttpErrorMessage(error, "数字分身档案加载失败");
  } finally {
    loading.value = false;
  }
}

async function saveProject() {
  if (saving.value) return;
  const participants = splitValues(form.participants);
  const capabilityTags = splitValues(form.capabilityTags);
  const evidenceLinks = splitValues(form.evidenceLinks);
  if (
    !form.title.trim() ||
    !form.summary.trim() ||
    !form.contribution.trim() ||
    !form.result.trim() ||
    !form.activityStartDate ||
    !form.activityEndDate ||
    !participants.length ||
    !capabilityTags.length
  ) {
    formError.value = "请填写项目、时间、本人贡献、成果、参与者和能力标签。";
    return;
  }
  if (form.activityEndDate < form.activityStartDate) {
    formError.value = "结束日期不能早于开始日期。";
    return;
  }
  if (evidenceLinks.length > 10) {
    formError.value = "佐证链接最多填写 10 条。";
    return;
  }
  if (evidenceLinks.some((link) => !/^https?:\/\/\S+$/i.test(link))) {
    formError.value = "佐证链接须为有效的 HTTP 或 HTTPS 地址。";
    return;
  }
  if (
    !editingItem.value?.originalEvidence.length &&
    !selectedFiles.value.length &&
    !evidenceLinks.length
  ) {
    formError.value = "请至少添加一个佐证文件或链接。";
    return;
  }

  saving.value = true;
  formError.value = "";
  const uploadedIds: string[] = [];
  const confirmingDraft = editingItem.value?.status === "draft";
  let evidenceSaved = false;
  try {
    for (const file of selectedFiles.value) {
      uploadedIds.push((await uploadFile(file, EVIDENCE_FILE_SCENE)).id);
    }
    const payload = {
      title: form.title.trim(),
      summary: form.summary.trim(),
      contribution: form.contribution.trim(),
      result: form.result.trim(),
      activity_start_date: form.activityStartDate,
      activity_end_date: form.activityEndDate,
      participants,
      capability_tags: capabilityTags,
      evidence_links: evidenceLinks,
      ...(uploadedIds.length ? { attachment_ids: uploadedIds } : {}),
    };
    const response = editingItem.value
      ? await updateDigitalResumeEvidence(
          editingItem.value.evidenceId!,
          payload,
        )
      : await createDigitalResumeEvidence({
          evidence_type_code: "project",
          ...payload,
          ai_used: false,
          attachment_ids: uploadedIds,
        });
    evidenceSaved = true;
    formVisible.value = false;
    await loadResume();
    ElMessage.success(
      confirmingDraft && response.data.status === "self_attested"
        ? "草稿已补充并确认"
        : response.data.status === "self_attested"
          ? "学生自述项目已保存"
          : "项目已保存",
    );
  } catch (error) {
    if (!evidenceSaved) {
      await Promise.all(
        uploadedIds.map((id) => discardFile(id).catch(() => undefined)),
      );
    }
    formError.value = getHttpErrorMessage(error, "项目保存失败，请重试");
  } finally {
    saving.value = false;
  }
}

async function toggleConsent(
  item: DigitalResumeItem,
  purpose: "resume" | "application",
) {
  if (
    !item.resumeEligible ||
    (purpose === "application" && !canAuthorizeApplication(item)) ||
    (purpose === "resume" &&
      !["verified", "self_attested"].includes(item.status))
  ) {
    return;
  }
  try {
    await setDigitalResumeConsent({
      source_type_code: item.sourceType,
      source_id: item.sourceId,
      purpose_code: purpose,
      is_granted: !item.consentScopes.includes(purpose),
    });
    await loadResume();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "授权更新失败"));
  }
}

function revokeVideoUrl() {
  if (videoUrl.value) URL.revokeObjectURL(videoUrl.value);
  videoUrl.value = "";
}

async function loadVideoFile(job: DigitalResumeVideoJob) {
  if (!job.hasVideo) return;
  try {
    const blob = await getDigitalResumeVideoFile(job.id);
    revokeVideoUrl();
    videoUrl.value = URL.createObjectURL(blob);
  } catch (error) {
    videoError.value = getHttpErrorMessage(error, "视频预览加载失败");
  }
}

async function refreshVideoStatus() {
  try {
    const response = await getMyDigitalResumeVideo();
    const previousId = videoJob.value?.id;
    videoJob.value = response.data;
    videoError.value = response.data?.error ?? "";
    if (
      response.data?.status === "ready" &&
      (response.data.id !== previousId || !videoUrl.value)
    ) {
      await loadVideoFile(response.data);
    }
    if (
      !response.data ||
      !["queued", "generating"].includes(response.data.status)
    ) {
      if (videoPollTimer) clearInterval(videoPollTimer);
      videoPollTimer = undefined;
    }
  } catch (error) {
    videoError.value = getHttpErrorMessage(error, "视频状态读取失败");
  }
}

async function generateVideo() {
  if (videoGenerating.value) return;
  videoGenerating.value = true;
  videoError.value = "";
  revokeVideoUrl();
  try {
    const response = await generateDigitalResumeVideo({
      destination_code: videoDestination.value,
      target_position: targetPosition.value.trim(),
    });
    videoJob.value = response.data;
    if (videoPollTimer) clearInterval(videoPollTimer);
    videoPollTimer = setInterval(() => void refreshVideoStatus(), 3000);
    await refreshVideoStatus();
  } catch (error) {
    videoError.value = getHttpErrorMessage(error, "视频生成任务提交失败");
  } finally {
    videoGenerating.value = false;
  }
}

function timestampForFile() {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}_${pad(now.getHours())}-${pad(now.getMinutes())}-${pad(now.getSeconds())}`;
}

function triggerDownload(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function encodeBase64(bytes: Uint8Array) {
  let binary = "";
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    binary += String.fromCharCode(
      ...bytes.subarray(offset, offset + chunkSize),
    );
  }
  return btoa(binary);
}

async function archivePendingPdf() {
  if (!pendingArchive.value || archiving.value) return;
  const { blob, fileName } = pendingArchive.value;
  archiveError.value = "";
  if (blob.size > MAX_ARCHIVE_BYTES) {
    archiveError.value =
      "PDF 已下载，但文件超过个人知识库单次上传限制（20 MB），未能归档。";
    return;
  }
  archiving.value = true;
  try {
    const contentBase64 = encodeBase64(
      new Uint8Array(await blob.arrayBuffer()),
    );
    await saveDigitalResumeToPersonalKnowledge({
      file_name: fileName,
      content_type: "application/pdf",
      content_base64: contentBase64,
    });
    pendingArchive.value = null;
    archiveError.value = "";
    ElMessage.success("PDF 已下载，并已归档到个人知识库");
  } catch (error) {
    archiveError.value = `PDF 已下载，但个人知识库归档失败：${getHttpErrorMessage(
      error,
      "知识库不可用或未配置",
    )}。可检查知识库配置后重试。`;
  } finally {
    archiving.value = false;
  }
}

async function exportResumePdf() {
  if (exporting.value) return;
  exporting.value = true;
  archiveError.value = "";
  try {
    const blob = await getMyDigitalResumePdf();
    const fileName = `数字分身简历_${timestampForFile()}.pdf`;
    pendingArchive.value = { blob, fileName };
    triggerDownload(blob, fileName);
    await archivePendingPdf();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "PDF 简历导出失败"));
  } finally {
    exporting.value = false;
  }
}

onMounted(async () => {
  await Promise.all([loadResume(), refreshVideoStatus()]);
  if (
    videoJob.value &&
    ["queued", "generating"].includes(videoJob.value.status)
  ) {
    videoPollTimer = setInterval(() => void refreshVideoStatus(), 3000);
  }
});

onBeforeUnmount(() => {
  if (videoPollTimer) clearInterval(videoPollTimer);
  revokeVideoUrl();
});
</script>

<template>
  <main class="digital-companion">
    <section class="hero">
      <div>
        <div class="eyebrow">STUDENT DIGITAL COMPANION</div>
        <h1>我的数字分身</h1>
        <p>用真实项目和成长证据，整理一份属于自己的能力档案。</p>
        <div class="student-meta">
          {{ student?.name || "学生" }}
          <span v-if="student?.studentNo">· {{ student.studentNo }}</span>
          <span v-if="student?.majorName">· {{ student.majorName }}</span>
          <span v-if="student?.className">· {{ student.className }}</span>
        </div>
      </div>
      <div class="hero-mark" aria-hidden="true">分</div>
    </section>

    <div v-if="loadError" class="error-banner">
      {{ loadError }}
      <el-button link type="primary" @click="loadResume">重试</el-button>
    </div>

    <section class="stat-grid">
      <article class="stat-card">
        <span>成长记录</span><strong>{{ items.length }}</strong>
      </article>
      <article class="stat-card">
        <span>已核验</span><strong>{{ verifiedCount }}</strong>
      </article>
      <article class="stat-card">
        <span>待核验</span><strong>{{ pendingCount }}</strong>
      </article>
      <article class="stat-card">
        <span>已授权简历</span><strong>{{ resumeItems.length }}</strong>
      </article>
    </section>

    <el-tabs v-model="activeTab" class="companion-tabs">
      <el-tab-pane label="成长档案" name="growth">
        <div class="section-head">
          <div>
            <h2>我的项目与成长证据</h2>
            <p>
              学生自述项目无需教师审核；完整项目可由本人授权用于简历或求职/升学投递。
            </p>
          </div>
          <el-button type="primary" @click="resetForm()"> 新增项目 </el-button>
        </div>

        <el-skeleton v-if="loading && !items.length" :rows="4" animated />
        <el-empty
          v-else-if="!visibleItems.length"
          description="还没有成长记录，先添加一个项目吧"
        />
        <div v-else class="record-list">
          <article
            v-for="item in visibleItems"
            :key="item.id"
            class="record-card"
          >
            <div class="record-top">
              <div>
                <h3>{{ item.title }}</h3>
                <span class="record-date">{{ item.date }}</span>
              </div>
              <el-tag
                :type="
                  item.status === 'verified'
                    ? 'success'
                    : item.status === 'self_attested'
                      ? 'warning'
                      : 'info'
                "
                effect="light"
              >
                {{ item.statusLabel || item.status }}
              </el-tag>
            </div>
            <p class="record-summary">{{ item.summary }}</p>
            <div class="record-facts">
              <span><b>本人贡献</b>{{ item.contribution || "—" }}</span>
              <span><b>成果</b>{{ item.result || "—" }}</span>
            </div>
            <div v-if="item.capabilityTags.length" class="tag-list">
              <el-tag
                v-for="tag in item.capabilityTags"
                :key="tag"
                size="small"
              >
                {{ tag }}
              </el-tag>
            </div>
            <div v-if="item.originalEvidence.length" class="evidence-list">
              <span>佐证材料</span>
              <template
                v-for="(evidence, index) in item.originalEvidence"
                :key="`${item.id}-${index}`"
              >
                <a
                  v-if="/^https?:\/\//i.test(evidence)"
                  :href="evidence"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {{ evidence }}
                </a>
                <span v-else>{{ evidence }}</span>
              </template>
            </div>
            <div class="record-bottom">
              <span v-if="item.status === 'verified'" class="verified-note">
                {{ item.reviewer ? `由 ${item.reviewer} 核验` : "已核验" }}
              </span>
              <span
                v-else-if="item.status !== 'self_attested'"
                class="muted-note"
              >
                {{ item.reviewFeedback || "等待核验或补充" }}
              </span>
              <el-button
                v-if="canEdit(item)"
                link
                type="primary"
                @click="resetForm(item)"
              >
                {{ item.status === "draft" ? "补充并确认" : "修改项目" }}
              </el-button>
            </div>
            <div v-if="item.resumeEligible" class="consent-row">
              <label class="consent-option">
                <span>纳入个人简历</span>
                <el-switch
                  :model-value="item.consentScopes.includes('resume')"
                  :disabled="
                    !['verified', 'self_attested'].includes(item.status)
                  "
                  @change="toggleConsent(item, 'resume')"
                />
              </label>
              <label
                v-if="canAuthorizeApplication(item)"
                class="consent-option"
              >
                <span>用于求职/升学投递</span>
                <el-switch
                  :model-value="item.consentScopes.includes('application')"
                  @change="toggleConsent(item, 'application')"
                />
              </label>
            </div>
            <div
              v-else-if="
                ['draft', 'self_attested'].includes(item.status) &&
                item.resumeEligibilityIssues.length
              "
              class="muted-note eligibility-note"
            >
              {{ item.status === "draft" ? "待补充" : "补齐"
              }}{{
                item.resumeEligibilityIssues.join("、") || "必要信息"
              }}后，可选择纳入本人简历。
            </div>
          </article>
        </div>
      </el-tab-pane>

      <el-tab-pane label="我的简历与视频" name="resume">
        <section class="resume-panel">
          <div class="section-head">
            <div>
              <h2>导出个人数字简历</h2>
              <p>仅包含你已授权的内容；完整的学生自述项目也可授权使用。</p>
            </div>
            <el-button
              type="primary"
              :loading="exporting"
              :disabled="!resumeItems.length || Boolean(pendingArchive)"
              @click="exportResumePdf"
            >
              导出 PDF
            </el-button>
          </div>
          <div v-if="archiveError" class="archive-warning" role="alert">
            <span>{{ archiveError }}</span>
            <el-button
              v-if="pendingArchive"
              link
              type="primary"
              :loading="archiving"
              @click="archivePendingPdf"
            >
              重试归档
            </el-button>
          </div>
          <div class="resume-count">
            当前可导出 {{ resumeItems.length }} 条已授权内容
          </div>
          <div v-if="resumeItems.length" class="resume-records">
            <div
              v-for="item in resumeItems"
              :key="item.id"
              class="resume-record"
            >
              <span>{{ item.title }}</span>
            </div>
          </div>
          <el-empty v-else description="请先在成长档案中逐条授权简历内容" />
        </section>

        <section class="video-panel">
          <div class="section-head">
            <div>
              <h2>视频数字简历</h2>
              <p>根据已授权内容生成模板化视频；生成过程可能需要几分钟。</p>
            </div>
          </div>
          <div class="video-controls">
            <el-select v-model="videoDestination" aria-label="毕业去向">
              <el-option
                v-for="option in videoDestinationOptions"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </el-select>
            <el-input
              v-model="targetPosition"
              maxlength="160"
              placeholder="目标专业或岗位（选填）"
            />
            <el-button
              type="primary"
              :loading="videoGenerating"
              :disabled="
                !resumeItems.length ||
                ['queued', 'generating'].includes(videoJob?.status || '')
              "
              @click="generateVideo"
            >
              生成视频
            </el-button>
          </div>
          <div v-if="videoJob" class="video-status">
            <span>
              {{
                videoJob.status === "ready"
                  ? "视频已生成"
                  : videoJob.status === "failed"
                    ? "生成失败"
                    : `正在生成：${videoJob.progress}%`
              }}
            </span>
            <el-progress
              v-if="['queued', 'generating'].includes(videoJob.status)"
              :percentage="videoJob.progress"
              :status="videoJob.status === 'failed' ? 'exception' : undefined"
            />
          </div>
          <div v-if="videoError" class="error-banner" role="alert">
            {{ videoError }}
          </div>
          <video
            v-if="videoUrl"
            class="video-player"
            controls
            playsinline
            :src="videoUrl"
          />
        </section>
      </el-tab-pane>
    </el-tabs>

    <el-dialog
      v-model="formVisible"
      :title="
        editingItem?.status === 'draft'
          ? '补充草稿并确认'
          : editingItem
            ? '编辑项目'
            : '新增项目'
      "
      width="min(720px, 92vw)"
      destroy-on-close
    >
      <el-alert
        title="学生自述项目无需教师审核；内容完整后可由本人授权用于简历和求职/升学投递。"
        type="info"
        :closable="false"
        show-icon
        class="form-alert"
      />
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="项目名称" required>
          <el-input v-model="form.title" maxlength="160" />
        </el-form-item>
        <el-form-item label="项目简介" required>
          <el-input
            v-model="form.summary"
            type="textarea"
            :rows="3"
            maxlength="5000"
          />
        </el-form-item>
        <div class="form-columns">
          <el-form-item label="开始日期" required>
            <el-date-picker
              v-model="form.activityStartDate"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择开始日期"
            />
          </el-form-item>
          <el-form-item label="结束日期" required>
            <el-date-picker
              v-model="form.activityEndDate"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择结束日期"
            />
          </el-form-item>
        </div>
        <el-form-item label="本人贡献" required>
          <el-input
            v-model="form.contribution"
            type="textarea"
            :rows="2"
            maxlength="3000"
          />
        </el-form-item>
        <el-form-item label="项目成果" required>
          <el-input
            v-model="form.result"
            type="textarea"
            :rows="2"
            maxlength="3000"
          />
        </el-form-item>
        <el-form-item label="参与者（逗号分隔）" required>
          <el-input
            v-model="form.participants"
            placeholder="如：本人、项目组成员"
          />
        </el-form-item>
        <el-form-item label="能力标签（逗号分隔）" required>
          <el-input
            v-model="form.capabilityTags"
            placeholder="如：内容策划、数据分析"
          />
        </el-form-item>
        <el-form-item label="佐证材料链接">
          <el-input
            v-model="form.evidenceLinks"
            type="textarea"
            :rows="2"
            placeholder="每行一个 http:// 或 https:// 链接"
          />
        </el-form-item>
        <el-form-item label="佐证文件">
          <input type="file" multiple @change="onFilesSelected" />
          <div v-if="selectedFiles.length" class="selected-files">
            {{ selectedFiles.map((file) => file.name).join("、") }}
          </div>
        </el-form-item>
        <el-alert
          v-if="formError"
          :title="formError"
          type="error"
          :closable="false"
          show-icon
        />
      </el-form>
      <template #footer>
        <el-button @click="formVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveProject">
          {{ editingItem?.status === "draft" ? "补充并确认" : "保存项目" }}
        </el-button>
      </template>
    </el-dialog>
  </main>
</template>

<style scoped>
.digital-companion {
  max-width: 1180px;
  margin: 0 auto;
  padding: 24px;
  color: var(--el-text-color-primary);
}

.hero {
  position: relative;
  display: flex;
  min-height: 190px;
  align-items: center;
  justify-content: space-between;
  overflow: hidden;
  padding: 30px 36px;
  border-radius: 20px;
  color: #fff;
  background: linear-gradient(120deg, #163d62 0%, #246c83 58%, #43a58d 100%);
}

.hero h1 {
  margin: 10px 0 8px;
  font-size: 30px;
  font-weight: 650;
}

.hero p {
  margin: 0;
  color: rgb(255 255 255 / 82%);
}

.eyebrow {
  letter-spacing: 0.12em;
  opacity: 0.76;
}

.student-meta {
  margin-top: 20px;
  font-size: 13px;
  opacity: 0.9;
}

.hero-mark {
  display: grid;
  width: 116px;
  height: 116px;
  place-items: center;
  border: 1px solid rgb(255 255 255 / 34%);
  border-radius: 34px;
  background: rgb(255 255 255 / 12%);
  font-size: 58px;
  font-weight: 700;
  transform: rotate(7deg);
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin: 20px 0;
}

.stat-card {
  display: flex;
  min-height: 78px;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
  background: var(--el-bg-color);
}

.stat-card span,
.muted-note {
  color: var(--el-text-color-secondary);
}

.stat-card strong {
  color: #257c77;
  font-size: 25px;
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin: 22px 0 16px;
}

.section-head h2 {
  margin: 0 0 6px;
  font-size: 19px;
}

.section-head p {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.record-list {
  display: grid;
  gap: 14px;
}

.record-card,
.resume-panel,
.video-panel {
  padding: 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
  background: var(--el-bg-color);
}

.record-top,
.record-bottom,
.consent-row,
.resume-record {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.record-top h3 {
  display: inline-block;
  margin: 0 10px 5px 0;
  font-size: 17px;
}

.record-date,
.resume-count {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.record-summary {
  margin: 12px 0;
  line-height: 1.7;
  white-space: pre-wrap;
}

.record-facts {
  display: grid;
  gap: 8px;
}

.record-facts span {
  line-height: 1.6;
}

.record-facts b {
  display: inline-block;
  min-width: 72px;
  color: var(--el-text-color-secondary);
  font-weight: 500;
}

.tag-list,
.evidence-list,
.consent-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}

.evidence-list {
  font-size: 12px;
}

.evidence-list > span:first-child {
  color: var(--el-text-color-secondary);
}

.evidence-list a {
  max-width: 360px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.record-bottom {
  justify-content: flex-start;
  margin-top: 16px;
  font-size: 12px;
}

.attestation-note {
  color: #a56a11;
}

.verified-note {
  color: #278060;
}

.consent-row {
  padding-top: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
  font-size: 13px;
}

.consent-option {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.eligibility-note {
  margin-top: 12px;
  font-size: 12px;
}

.resume-panel,
.video-panel {
  margin-top: 16px;
}

.resume-panel .section-head,
.video-panel .section-head {
  margin-top: 0;
}

.resume-records {
  display: grid;
  gap: 10px;
  margin-top: 16px;
}

.resume-record {
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--el-fill-color-light);
}

.video-controls {
  display: grid;
  grid-template-columns: minmax(150px, 220px) minmax(200px, 1fr) auto;
  gap: 12px;
}

.video-status {
  display: grid;
  gap: 10px;
  margin: 18px 0;
}

.video-player {
  display: block;
  width: min(100%, 720px);
  max-height: 420px;
  margin: 16px auto 0;
  border-radius: 12px;
  background: #101820;
}

.archive-warning,
.error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 12px 0;
  padding: 12px 14px;
  border-radius: 8px;
  color: #9c5410;
  background: #fff7e8;
  font-size: 13px;
}

.form-alert {
  margin-bottom: 18px;
}

.form-columns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}

.form-columns :deep(.el-date-editor) {
  width: 100%;
}

.selected-files {
  margin-top: 8px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

@media (max-width: 760px) {
  .digital-companion {
    padding: 12px;
  }

  .hero {
    min-height: 160px;
    padding: 22px;
  }

  .hero-mark {
    width: 76px;
    height: 76px;
    border-radius: 24px;
    font-size: 38px;
  }

  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }

  .stat-card {
    padding: 12px;
  }

  .video-controls {
    grid-template-columns: 1fr;
  }

  .form-columns {
    grid-template-columns: 1fr;
    gap: 0;
  }
}
</style>
