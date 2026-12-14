<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onHide, onShow } from "@dcloudio/uni-app";
import { hasPermission } from "@/utils/permissions";
import {
  createDigitalResumeEvidence,
  DIGITAL_RESUME_EVIDENCE_SCENE,
  type DigitalResumeArchiveCandidate,
  downloadDigitalResumePdf,
  downloadDigitalResumeVideo,
  generateDigitalResumeVideo,
  getMyDigitalResume,
  getMyDigitalResumeVideo,
  shareOrSaveDigitalResume,
  setDigitalResumeConsent,
  submitDigitalResumeEvidence,
  updateDigitalResumeEvidence,
  type DigitalResumeItem,
  type DigitalResumeMine,
  type DigitalResumeVideoJob,
} from "@plugins/edu/miniprogram/src/api/eduStudentDigitalResume";
import { discardFile, uploadAnyFile } from "@/api/systemFile";

type EvidenceKind =
  "project" | "assignment" | "certificate" | "internship" | "growth";
type EvidenceStatus =
  "verified" | "review" | "draft" | "self" | "self_attested";
type EvidenceLevel = "A" | "B" | "C" | "D";
type Evidence = {
  id: string;
  evidenceId?: string | null;
  sourceType?: string;
  sourceId?: string;
  kind: EvidenceKind;
  title: string;
  date: string;
  activityStartDate?: string | null;
  activityEndDate?: string | null;
  source: string;
  summary: string;
  contribution: string;
  result: string;
  participants: string[];
  capabilityTags: string[];
  aiUsage?: string;
  files: string[];
  evidenceLinks: string[];
  originalEvidence: string[];
  status: EvidenceStatus;
  statusCode?: string;
  statusLabel?: string;
  evidenceLevel: EvidenceLevel | null;
  evidenceLevelLabel: string;
  resumeEligibilityIssues?: string[];
  reviewer?: string;
  reviewedAt?: string;
  reviewFeedback?: string;
  sourceRecord?: boolean;
  eventComplete: boolean;
  resumeEligible: boolean;
  consentGranted?: boolean;
  consentScopes?: Array<"resume" | "application">;
  aiUsed?: boolean;
  archiveOrigin?: string;
};

const activeTab = ref<"growth" | "evidence" | "resume">("growth");
const canView = computed(() => hasPermission("student_digital_resume:mobile"));
const kindFilter = ref<"all" | EvidenceKind>("all");
const student = ref<DigitalResumeMine["student"]>();
const loading = ref(false);
const exportingResumePdf = ref(false);
const videoJob = ref<DigitalResumeVideoJob | null>(null);
const videoGenerating = ref(false);
const videoStatusLoading = ref(false);
const videoError = ref("");
const videoFilePath = ref("");
const videoFileJobId = ref("");
const videoDestinationCode = ref<
  | "academic_transfer"
  | "vocational_admission"
  | "manufacturing"
  | "new_media"
  | "entrepreneurship"
>("new_media");
const videoTargetPosition = ref("");
const videoDestinationOptions = [
  { value: "academic_transfer", label: "对口升学" },
  { value: "vocational_admission", label: "高职单招" },
  { value: "manufacturing", label: "制造业就业" },
  { value: "new_media", label: "新媒体就业" },
  { value: "entrepreneurship", label: "自主创业" },
] as const;
const loadError = ref("");
const formVisible = ref(false);
const detailVisible = ref(false);
const selectedEvidence = ref<Evidence>();
const saving = ref(false);
const editingEvidenceId = ref<string | null>(null);
const evidenceType = ref<"project" | "growth">("project");
const evidenceTitle = ref("");
const evidenceSummary = ref("");
const evidenceContribution = ref("");
const evidenceResult = ref("");
const participantsText = ref("");
const capabilityTagsText = ref("");
const evidenceStartDate = ref("");
const evidenceEndDate = ref("");
const aiUsed = ref(true);
const aiUsageSummary = ref("");
const archiveSessionRef = ref("");
const existingEvidenceHasFiles = ref(false);
const selectedFiles = ref<Array<{ path: string; name: string; mime: string }>>(
  [],
);
const evidenceLinksText = ref("");
const showEvidenceLinks = ref(false);
const formError = ref("");
const consentOptions = [
  { value: "resume", label: "个人简历" },
  { value: "application", label: "求职/升学投递" },
] as const;
const personalConsentOptions = consentOptions.filter(
  (scope) => scope.value === "resume",
);
const maxFileBytes = 20 * 1024 * 1024;
const mimeByExtension: Record<string, string> = {
  pdf: "application/pdf",
  doc: "application/msword",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  xls: "application/vnd.ms-excel",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  ppt: "application/vnd.ms-powerpoint",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  webp: "image/webp",
  mp4: "video/mp4",
};

const records = reactive<Evidence[]>([]);
let videoPollTimer: ReturnType<typeof setTimeout> | undefined;

const kindLabels: Record<EvidenceKind, string> = {
  project: "项目作品",
  assignment: "课程作业",
  certificate: "技能证书",
  internship: "实习实践",
  growth: "成长事件",
};
const statusLabels: Record<EvidenceStatus, string> = {
  verified: "已核验",
  review: "待核验",
  draft: "待确认草稿",
  self: "学生自述",
  self_attested: "学生自述",
};
const kindOptions = [
  { value: "all", label: "全部" },
  { value: "project", label: "项目" },
  { value: "assignment", label: "作业" },
  { value: "certificate", label: "证书" },
  { value: "internship", label: "实习" },
  { value: "growth", label: "成长" },
] as const;
const visibleRecords = computed(() =>
  kindFilter.value === "all"
    ? records
    : records.filter((record) => record.kind === kindFilter.value),
);
const resumeProjects = computed(() =>
  records.filter(
    (record) =>
      record.kind === "project" &&
      ["verified", "self_attested"].includes(record.status) &&
      record.consentScopes?.includes("resume"),
  ),
);
const resumeEvidence = computed(() =>
  records.filter(
    (record) =>
      record.kind !== "project" &&
      record.status === "verified" &&
      record.resumeEligible &&
      record.consentScopes?.includes("resume"),
  ),
);
const resumeRecords = computed(() => [
  ...resumeProjects.value,
  ...resumeEvidence.value,
]);
const verifiedCount = computed(
  () => records.filter((record) => record.status === "verified").length,
);
const pendingCount = computed(
  () => records.filter((record) => record.status === "review").length,
);
const shortId = (id: string) => `record-${id}`;

function evidenceLevelText(level: EvidenceLevel | null, label: string) {
  return level ? `${level}级 · ${label}` : label;
}

function toggleConsent(record: Evidence, purpose: "resume" | "application") {
  if (
    !record.resumeEligible ||
    (purpose === "application" &&
      !(
        record.evidenceId &&
        record.eventComplete &&
        (record.status === "verified" ||
          (record.status === "self_attested" && record.kind === "project"))
      )) ||
    (purpose === "resume" &&
      !["verified", "self_attested"].includes(record.status))
  ) {
    return;
  }
  if (!record.sourceType || !record.sourceId) return;
  const consentScopes = record.consentScopes || [];
  const isGranted = consentScopes.includes(purpose);
  void setDigitalResumeConsent({
    source_type_code: record.sourceType,
    source_id: record.sourceId,
    purpose_code: purpose,
    is_granted: !isGranted,
  })
    .then(() => loadResume())
    .catch((error: unknown) => {
      uni.showToast({
        title: error instanceof Error ? error.message : "授权更新失败",
        icon: "none",
      });
    });
}

function toEvidence(row: DigitalResumeItem): Evidence {
  return {
    ...row,
    statusCode: row.status,
    status:
      row.status === "verified"
        ? "verified"
        : row.status === "draft"
          ? "draft"
          : row.status === "recorded"
            ? "self"
            : row.status === "self_attested"
              ? "self_attested"
              : "review",
    archiveOrigin: row.archiveOrigin,
  };
}

async function loadResume() {
  if (!canView.value) return;
  loading.value = true;
  loadError.value = "";
  try {
    const data = await getMyDigitalResume();
    student.value = data.student;
    records.splice(0, records.length, ...data.items.map(toEvidence));
  } catch (error) {
    records.splice(0, records.length);
    loadError.value = error instanceof Error ? error.message : "档案加载失败";
  } finally {
    loading.value = false;
  }
}

async function exportResume() {
  if (exportingResumePdf.value) return;
  exportingResumePdf.value = true;
  try {
    const filePath = await downloadDigitalResumePdf();
    await shareOrSaveDigitalResume(filePath);
    uni.showToast({ title: "简历文件已导出", icon: "success" });
  } catch (error) {
    uni.showToast({
      title: error instanceof Error ? error.message : "简历导出失败",
      icon: "none",
      duration: 3000,
    });
  } finally {
    exportingResumePdf.value = false;
  }
}

function stopVideoPolling() {
  if (videoPollTimer) clearTimeout(videoPollTimer);
  videoPollTimer = undefined;
}

function scheduleVideoPolling() {
  stopVideoPolling();
  if (!["queued", "generating"].includes(videoJob.value?.status || "")) return;
  videoPollTimer = setTimeout(() => {
    void refreshVideoResumeStatus();
  }, 5000);
}

async function loadVideoResumeFile(job: DigitalResumeVideoJob) {
  if (!job.hasVideo || videoFileJobId.value === job.id) return;
  videoError.value = "";
  try {
    const path = await downloadDigitalResumeVideo(job.id);
    if (videoJob.value?.id === job.id) {
      videoFilePath.value = path;
      videoFileJobId.value = job.id;
    }
  } catch (error) {
    videoError.value =
      error instanceof Error ? error.message : "视频预览加载失败";
  }
}

async function refreshVideoResumeStatus() {
  if (videoStatusLoading.value || !canView.value) return;
  videoStatusLoading.value = true;
  try {
    videoJob.value = await getMyDigitalResumeVideo();
    if (videoJob.value?.status === "ready") {
      await loadVideoResumeFile(videoJob.value);
    }
    scheduleVideoPolling();
  } catch (error) {
    videoError.value =
      error instanceof Error ? error.message : "视频生成状态读取失败";
  } finally {
    videoStatusLoading.value = false;
  }
}

async function generateVideoResume() {
  if (videoGenerating.value) return;
  if (!resumeRecords.value.length) {
    videoError.value = "请先授权至少一条内容用于个人简历。";
    return;
  }
  videoGenerating.value = true;
  videoError.value = "";
  videoFilePath.value = "";
  videoFileJobId.value = "";
  stopVideoPolling();
  try {
    videoJob.value = await generateDigitalResumeVideo({
      destination_code: videoDestinationCode.value,
      target_position: videoTargetPosition.value.trim(),
    });
    scheduleVideoPolling();
  } catch (error) {
    videoError.value =
      error instanceof Error ? error.message : "视频简历生成请求失败";
  } finally {
    videoGenerating.value = false;
  }
}

onShow(() => {
  void loadResume();
  void refreshVideoResumeStatus();
  const candidate = uni.getStorageSync("digital_resume_archive_candidate") as
    DigitalResumeArchiveCandidate | undefined;
  if (candidate?.evidence_type_code === "project" && candidate.ai_session_ref) {
    uni.removeStorageSync("digital_resume_archive_candidate");
    openEvidenceForm();
    evidenceTitle.value = candidate.title;
    evidenceSummary.value = candidate.summary;
    evidenceContribution.value = candidate.contribution;
    evidenceResult.value = candidate.result || "";
    participantsText.value = (candidate.participants || []).join("\n");
    capabilityTagsText.value = (candidate.capability_tags || []).join("\n");
    evidenceStartDate.value = candidate.activity_start_date || "";
    evidenceEndDate.value = candidate.activity_end_date || "";
    aiUsed.value = true;
    aiUsageSummary.value = candidate.ai_usage_summary;
    archiveSessionRef.value = candidate.ai_session_ref;
    formVisible.value = true;
  }
});

onHide(stopVideoPolling);

function openEvidenceForm(record?: Evidence) {
  selectedEvidence.value = record;
  editingEvidenceId.value = record?.evidenceId ?? null;
  evidenceType.value = record?.kind === "growth" ? "growth" : "project";
  evidenceTitle.value = record?.title ?? "";
  evidenceSummary.value = record?.summary ?? "";
  evidenceContribution.value = record?.contribution ?? "";
  evidenceResult.value = record?.result ?? "";
  participantsText.value = record?.participants.join("\n") ?? "";
  capabilityTagsText.value = record?.capabilityTags.join("\n") ?? "";
  evidenceStartDate.value = record?.activityStartDate || "";
  evidenceEndDate.value = record?.activityEndDate || "";
  aiUsed.value = record?.aiUsed ?? true;
  aiUsageSummary.value = record?.aiUsage ?? "";
  archiveSessionRef.value = "";
  existingEvidenceHasFiles.value = Boolean(
    record?.files.length || record?.evidenceLinks.length,
  );
  selectedFiles.value = [];
  evidenceLinksText.value = record?.evidenceLinks.join("\n") ?? "";
  showEvidenceLinks.value = Boolean(record?.evidenceLinks.length);
  formError.value = "";
  formVisible.value = true;
}

function canEditEvidence(record: Evidence) {
  return Boolean(
    record.evidenceId &&
    ["draft", "returned", "verified", "self_attested"].includes(
      record.statusCode || "",
    ),
  );
}

function openEvidenceDetail(record: Evidence) {
  selectedEvidence.value = record;
  detailVisible.value = true;
}

function editEvidenceDetail() {
  const record = selectedEvidence.value;
  if (!record || !canEditEvidence(record)) return;
  detailVisible.value = false;
  openEvidenceForm(record);
}

function copyEvidenceLink(link: string) {
  uni.setClipboardData({
    data: link,
    success: () => uni.showToast({ title: "链接已复制", icon: "success" }),
    fail: () => uni.showToast({ title: "复制失败", icon: "none" }),
  });
}

function chooseEvidenceFiles() {
  const picker = uni as typeof uni & {
    chooseMessageFile?: (options: unknown) => void;
    chooseFile?: (options: unknown) => void;
  };
  const choose = picker.chooseMessageFile || picker.chooseFile;
  if (!choose) {
    formError.value = "当前客户端无法选择文件，请在微信小程序中操作。";
    return;
  }
  choose({
    count: 10,
    type: "all",
    extension: Object.keys(mimeByExtension),
    success: (result: {
      tempFiles: Array<{
        path?: string;
        tempFilePath?: string;
        name: string;
        size?: number;
      }>;
    }) => {
      const selected = (result.tempFiles || []).map((file) => {
        const ext = file.name.split(".").pop()?.toLowerCase() || "";
        return {
          path: file.path || file.tempFilePath || "",
          name: file.name,
          mime: mimeByExtension[ext] || "",
          size: file.size || 0,
        };
      });
      if (
        selected.some(
          (file) => !file.path || !file.mime || file.size > maxFileBytes,
        )
      ) {
        formError.value =
          "附件仅支持常见文档、图片或视频，且单个文件不超过 20 MB。";
        return;
      }
      selectedFiles.value = selected.map(({ path, name, mime }) => ({
        path,
        name,
        mime,
      }));
      formError.value = "";
    },
    fail: (error: { errMsg?: string }) => {
      if (!error.errMsg?.includes("cancel")) {
        formError.value = "文件选择失败，请重试。";
      }
    },
  });
}

async function saveEvidence() {
  if (saving.value) return;
  if (
    !evidenceTitle.value.trim() ||
    !evidenceSummary.value.trim() ||
    !evidenceContribution.value.trim() ||
    !participantsText.value.trim() ||
    !evidenceResult.value.trim() ||
    !capabilityTagsText.value.trim()
  ) {
    formError.value = "请填写事件名称、本人贡献、参与者、成果和能力标签。";
    return;
  }
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(evidenceStartDate.value) ||
    !/^\d{4}-\d{2}-\d{2}$/.test(evidenceEndDate.value)
  ) {
    formError.value = "请选择项目开始和结束日期。";
    return;
  }
  if (evidenceEndDate.value < evidenceStartDate.value) {
    formError.value = "项目结束日期不能早于开始日期。";
    return;
  }
  const evidenceLinks = [
    ...new Set(
      evidenceLinksText.value
        .split(/\r?\n/)
        .map((link) => link.trim())
        .filter(Boolean),
    ),
  ];
  const participants = [
    ...new Set(
      participantsText.value
        .split(/[\n,，]/)
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  ];
  const capabilityTags = [
    ...new Set(
      capabilityTagsText.value
        .split(/[\n,，]/)
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  ];
  if (evidenceLinks.length > 10) {
    formError.value = "佐证链接最多填写 10 条。";
    return;
  }
  if (evidenceLinks.some((link) => !/^https?:\/\/\S+$/i.test(link))) {
    formError.value = "佐证链接须以 http:// 或 https:// 开头。";
    return;
  }
  if (
    !existingEvidenceHasFiles.value &&
    selectedFiles.value.length === 0 &&
    evidenceLinks.length === 0
  ) {
    formError.value = "每条成长事件都必须提供原始证据文件或链接。";
    return;
  }
  saving.value = true;
  formError.value = "";
  const uploaded: string[] = [];
  let evidenceSaved = false;
  try {
    for (const file of selectedFiles.value) {
      uploaded.push(
        await uploadAnyFile(
          file.path,
          DIGITAL_RESUME_EVIDENCE_SCENE,
          file.mime,
          maxFileBytes,
          file.name,
        ),
      );
    }
    const payload = {
      evidence_type_code: evidenceType.value,
      title: evidenceTitle.value.trim(),
      summary: evidenceSummary.value.trim(),
      contribution: evidenceContribution.value.trim(),
      result: evidenceResult.value.trim() || undefined,
      activity_start_date: evidenceStartDate.value,
      activity_end_date: evidenceEndDate.value,
      participants,
      capability_tags: capabilityTags,
      ai_used: aiUsed.value,
      ai_usage_summary: aiUsageSummary.value.trim() || undefined,
      evidence_links: evidenceLinks,
    };
    const result = editingEvidenceId.value
      ? await updateDigitalResumeEvidence(editingEvidenceId.value, {
          ...payload,
          result: evidenceResult.value.trim() || null,
          attachment_ids: uploaded.length ? uploaded : undefined,
        })
      : await createDigitalResumeEvidence({
          ...payload,
          ai_session_ref: archiveSessionRef.value || undefined,
          attachment_ids: uploaded,
        });
    evidenceSaved = true;
    if (!editingEvidenceId.value) {
      editingEvidenceId.value = result.id;
      selectedFiles.value = [];
    }
    if (
      evidenceType.value === "growth" &&
      ["draft", "returned"].includes(result.status)
    ) {
      await submitDigitalResumeEvidence(result.id);
    }
    formVisible.value = false;
    await loadResume();
    uni.showToast({
      title:
        result.status === "self_attested"
          ? "学生自述项目已保存"
          : ["pending", "verified"].includes(result.status)
            ? "已提交教师核验"
            : "记录已保存",
      icon: "success",
    });
  } catch (error) {
    if (!evidenceSaved) {
      for (const id of uploaded) {
        await discardFile(id).catch(() => undefined);
      }
    }
    formError.value =
      error instanceof Error ? error.message : "提交失败，请重试。";
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view v-if="!canView" class="resume-page">
    <view class="demo-notice">
      <text class="notice-title">暂不可访问</text>
      <text
        >此功能仅对指定学生账号开放，请切换至学生本人账号后从「学生管理」进入。</text
      >
    </view>
  </view>

  <view v-else class="resume-page">
    <view class="hero">
      <text class="eyebrow">学生成长证据中心</text>
      <text class="title">我的数字分身</text>
      <text class="subtitle">把学习、实践和项目成果整理成可追溯的成长档案</text>
      <view class="sample-name"
        >{{ student?.name || "学生" }} · {{ student?.studentNo || "" }}</view
      >
    </view>

    <view v-if="loadError" class="demo-notice error-notice">
      <text class="notice-title">档案加载失败</text>
      <text>{{ loadError }}</text>
      <button class="select-button" @tap="loadResume">重试</button>
    </view>
    <view v-else-if="loading && !records.length" class="demo-notice">
      <text>正在读取你的真实成长档案…</text>
    </view>

    <view class="stats">
      <view class="stat"
        ><text class="stat-number">{{ records.length }}</text
        ><text class="stat-label">成长记录</text></view
      >
      <view class="stat"
        ><text class="stat-number">{{ verifiedCount }}</text
        ><text class="stat-label">已核验</text></view
      >
      <view class="stat"
        ><text class="stat-number">{{ pendingCount }}</text
        ><text class="stat-label">待核验</text></view
      >
      <view class="stat"
        ><text class="stat-number">{{ resumeRecords.length }}</text
        ><text class="stat-label">简历已授权</text></view
      >
    </view>

    <view class="tabs">
      <button
        :class="{ active: activeTab === 'growth' }"
        @tap="activeTab = 'growth'"
      >
        成长时间线
      </button>
      <button
        :class="{ active: activeTab === 'evidence' }"
        @tap="activeTab = 'evidence'"
      >
        全部证据
      </button>
      <button
        :class="{ active: activeTab === 'resume' }"
        @tap="activeTab = 'resume'"
      >
        简历预览
      </button>
    </view>

    <template v-if="activeTab === 'growth'">
      <view class="section-heading">
        <text class="section-title">在校成长时间线</text>
        <text class="section-note">项目、作业、证书、实习和成长事件</text>
        <button class="select-button" @tap="openEvidenceForm()">
          新增项目/成长记录
        </button>
      </view>
      <view class="record-list">
        <view
          v-for="record in records"
          :id="shortId(record.id)"
          :key="record.id"
          class="record"
          @tap="openEvidenceDetail(record)"
        >
          <view class="record-heading">
            <view class="record-labels">
              <text class="kind">{{ kindLabels[record.kind] }}</text>
              <text class="status" :class="`status-${record.status}`">{{
                record.statusLabel || statusLabels[record.status]
              }}</text>
              <text
                class="evidence-level"
                :class="
                  record.evidenceLevel
                    ? `evidence-${record.evidenceLevel.toLowerCase()}`
                    : 'evidence-unrated'
                "
              >
                {{
                  evidenceLevelText(
                    record.evidenceLevel,
                    record.evidenceLevelLabel,
                  )
                }}
              </text>
            </view>
            <text class="date">{{ record.date }}</text>
          </view>
          <text class="record-title">{{ record.title }}</text>
          <text class="source">{{ record.source }}</text>
          <text class="summary">{{ record.summary }}</text>
          <view class="contribution"
            ><text>本人参与</text><text>{{ record.contribution }}</text></view
          >
          <text class="result">{{ record.result }}</text>
          <view class="files">
            <text v-for="file in record.files" :key="file" class="file">{{
              file
            }}</text>
            <text
              v-for="link in record.evidenceLinks"
              :key="link"
              class="file evidence-link"
              @tap.stop="copyEvidenceLink(link)"
              >{{ link }}</text
            >
          </view>
          <view class="record-footer">
            <text v-if="record.reviewer" class="reviewer"
              >✓ {{ record.reviewer
              }}<template v-if="record.reviewedAt">
                · {{ record.reviewedAt.slice(0, 10) }}</template
              ></text
            >
            <text v-else-if="record.status === 'verified'" class="reviewer">
              ✓ {{ record.sourceRecord ? "学校档案已核验" : "已核验" }}
            </text>
            <text v-else-if="record.status === 'self_attested'" class="waiting">
              学生自述
            </text>
            <text v-else class="waiting">{{
              record.reviewFeedback ||
              (record.archiveOrigin === "assistant" &&
              record.statusCode === "draft"
                ? "校园助手整理的草稿，请核对并补充成果佐证"
                : "○ 等待核验或补充")
            }}</text>
            <button
              v-if="
                record.evidenceId &&
                ['draft', 'returned', 'self_attested'].includes(
                  record.statusCode || '',
                )
              "
              class="select-button"
              @tap.stop="openEvidenceForm(record)"
            >
              {{
                record.statusCode === "self_attested"
                  ? "编辑项目"
                  : record.archiveOrigin === "assistant"
                    ? "核对草稿并提交审核"
                    : "修改并提交审核"
              }}
            </button>
            <view
              v-if="
                record.resumeEligible &&
                ['verified', 'self_attested'].includes(record.status)
              "
              class="consent-scopes"
              @tap.stop
            >
              <text>授权范围</text>
              <button
                v-for="scope in record.evidenceId
                  ? consentOptions
                  : personalConsentOptions"
                :key="scope.value"
                :class="{ active: record.consentScopes?.includes(scope.value) }"
                @tap.stop="toggleConsent(record, scope.value)"
              >
                {{ scope.label }}
                {{
                  record.consentScopes?.includes(scope.value)
                    ? "· 已授权"
                    : "· 未授权"
                }}
              </button>
            </view>
            <text v-else-if="record.status === 'verified'" class="not-eligible">
              已核验，但缺少{{
                record.resumeEligibilityIssues?.join("、") || "完整档案信息"
              }}；{{
                record.kind === "project"
                  ? "补齐后可授权用于简历"
                  : "补齐后需重新核验，才能用于简历"
              }}
            </text>
            <text
              v-else-if="
                record.status === 'self_attested' &&
                record.resumeEligibilityIssues?.length
              "
              class="not-eligible"
            >
              {{
                record.resumeEligibilityIssues?.length
                  ? `补齐${record.resumeEligibilityIssues.join("、")}后可授权用于个人简历和投递`
                  : ""
              }}
            </text>
            <text v-else class="not-eligible">
              核验通过且档案完整后可用于简历
            </text>
          </view>
        </view>
      </view>
    </template>

    <template v-else-if="activeTab === 'evidence'">
      <view class="section-heading">
        <text class="section-title">按来源查看证据</text>
        <text class="section-note"
          >待核验记录暂不进入简历；学生自述项目可由本人授权使用</text
        >
      </view>
      <scroll-view class="filters" scroll-x :show-scrollbar="false">
        <button
          v-for="option in kindOptions"
          :key="option.value"
          :class="{ active: kindFilter === option.value }"
          @tap="kindFilter = option.value"
        >
          {{ option.label }}
        </button>
      </scroll-view>
      <view class="record-list">
        <view
          v-for="record in visibleRecords"
          :key="record.id"
          class="record compact-record"
          @tap="openEvidenceDetail(record)"
        >
          <view class="record-heading">
            <view class="record-labels">
              <text class="kind">{{ kindLabels[record.kind] }}</text>
              <text class="status" :class="`status-${record.status}`">{{
                record.statusLabel || statusLabels[record.status]
              }}</text>
              <text
                class="evidence-level"
                :class="
                  record.evidenceLevel
                    ? `evidence-${record.evidenceLevel.toLowerCase()}`
                    : 'evidence-unrated'
                "
              >
                {{
                  evidenceLevelText(
                    record.evidenceLevel,
                    record.evidenceLevelLabel,
                  )
                }}
              </text>
            </view>
            <text class="date">{{ record.date }}</text>
          </view>
          <text class="record-title">{{ record.title }}</text>
          <text class="source">{{ record.source }}</text>
          <text class="summary">{{ record.summary }}</text>
          <view class="contribution"
            ><text>本人参与</text><text>{{ record.contribution }}</text></view
          >
          <view class="files">
            <text v-for="file in record.files" :key="file" class="file">{{
              file
            }}</text>
            <text
              v-for="link in record.evidenceLinks"
              :key="link"
              class="file evidence-link"
              @tap.stop="copyEvidenceLink(link)"
              >{{ link }}</text
            >
          </view>
          <view class="record-footer">
            <text v-if="record.reviewer" class="reviewer"
              >✓ {{ record.reviewer }}</text
            >
            <text v-else-if="record.status === 'verified'" class="reviewer">
              ✓ {{ record.sourceRecord ? "学校档案已核验" : "已核验" }}
            </text>
            <text v-else-if="record.status === 'self_attested'" class="waiting">
              学生自述
            </text>
            <text v-else class="waiting">○ 等待核验或补充</text>
            <view
              v-if="
                record.resumeEligible &&
                ['verified', 'self_attested'].includes(record.status)
              "
              class="consent-scopes"
              @tap.stop
            >
              <text>授权范围</text>
              <button
                v-for="scope in record.evidenceId
                  ? consentOptions
                  : personalConsentOptions"
                :key="scope.value"
                :class="{ active: record.consentScopes?.includes(scope.value) }"
                @tap.stop="toggleConsent(record, scope.value)"
              >
                {{ scope.label }}
                {{
                  record.consentScopes?.includes(scope.value)
                    ? "· 已授权"
                    : "· 未授权"
                }}
              </button>
            </view>
            <text v-else-if="record.status === 'verified'" class="not-eligible">
              已核验，但缺少{{
                record.resumeEligibilityIssues?.join("、") || "完整档案信息"
              }}；{{
                record.kind === "project"
                  ? "补齐后可授权用于简历"
                  : "补齐后需重新核验"
              }}
            </text>
            <text
              v-else-if="
                record.status === 'self_attested' &&
                record.resumeEligibilityIssues?.length
              "
              class="not-eligible"
            >
              补齐{{
                record.resumeEligibilityIssues?.join("、") || "必要信息"
              }}后可授权用于个人简历和投递
            </text>
          </view>
        </view>
      </view>
    </template>

    <template v-else>
      <view class="video-resume-panel">
        <view class="video-panel-heading">
          <view class="video-title-group">
            <text class="video-kicker">成长记录 · 能力展示</text>
            <text class="section-title">数字能力简历视频</text>
            <text class="section-note"
              >选择毕业去向，为你整理约 2 分钟的视频简历。</text
            >
          </view>
          <text v-if="videoJob?.status === 'ready'" class="video-ready-badge"
            >已生成</text
          >
        </view>
        <view class="video-options">
          <view class="video-field">
            <text class="video-field-label">毕业去向</text>
            <picker
              :range="videoDestinationOptions.map((option) => option.label)"
              :value="
                Math.max(
                  0,
                  videoDestinationOptions.findIndex(
                    (option) => option.value === videoDestinationCode,
                  ),
                )
              "
              :disabled="videoGenerating"
              @change="
                videoDestinationCode =
                  videoDestinationOptions[Number($event.detail.value)]?.value ||
                  'new_media'
              "
            >
              <view class="video-field-control">
                {{
                  videoDestinationOptions.find(
                    (option) => option.value === videoDestinationCode,
                  )?.label
                }}
                <text class="video-field-arrow">›</text>
              </view>
            </picker>
          </view>
          <view class="video-field">
            <text class="video-field-label">目标专业或岗位</text>
            <input
              v-model="videoTargetPosition"
              class="form-input video-position-input"
              :disabled="videoGenerating"
              placeholder="选填"
            />
          </view>
        </view>
        <button
          class="video-generate-button"
          :disabled="
            videoGenerating ||
            videoStatusLoading ||
            ['queued', 'generating'].includes(videoJob?.status || '')
          "
          @tap="generateVideoResume"
        >
          {{
            videoGenerating ||
            ["queued", "generating"].includes(videoJob?.status || "")
              ? "正在生成视频…"
              : videoJob?.status === "ready"
                ? "重新生成"
                : "生成视频简历"
          }}
        </button>
        <text v-if="videoJob?.status === 'queued'" class="video-status"
          >已排队，稍后开始渲染</text
        >
        <text v-else-if="videoJob?.status === 'generating'" class="video-status"
          >正在合成分镜、配音和字幕，请稍候</text
        >
        <text v-if="videoJob?.status === 'failed'" class="video-error">{{
          videoJob.error || "视频生成失败，请重试"
        }}</text>
        <text v-if="videoError" class="video-error">{{ videoError }}</text>
        <video
          v-if="videoJob?.status === 'ready' && videoFilePath"
          class="resume-video-player"
          :src="videoFilePath"
          controls
          show-center-play-btn
          object-fit="contain"
          :title="`${videoJob.destinationLabel}数字能力简历`"
        />
        <text v-else-if="videoJob?.status === 'ready'" class="video-status"
          >视频已生成，正在准备预览…</text
        >
      </view>

      <view class="section-heading resume-preview-heading">
        <text class="section-title">简历预览</text>
        <text class="section-note">内容与教师端看到的授权简历保持一致</text>
      </view>
      <view class="resume-paper">
        <view class="resume-profile">
          <text class="resume-name">{{ student?.name || "学生" }}</text>
          <text class="resume-target">{{
            student?.majorName || "专业信息暂缺"
          }}</text>
          <text class="resume-meta"
            >{{ student?.className || "" }} ·
            {{ student?.studentNo || "" }}</text
          >
        </view>
        <view class="resume-divider" />
        <view class="resume-records">
          <view class="resume-section">
            <text class="detail-label">教育经历</text>
            <view class="resume-item">
              <text class="record-title">{{
                student?.majorName || "专业信息暂缺"
              }}</text>
              <text class="summary"
                >{{ student?.className || "" }} · 在校档案</text
              >
              <text class="resume-source">学生信息</text>
            </view>
          </view>
          <view class="resume-section">
            <text class="detail-label">本人授权的项目作品</text>
            <view
              v-for="project in resumeProjects"
              :key="project.id"
              class="resume-item"
            >
              <view class="resume-item-heading">
                <text class="record-title">{{ project.title }}</text>
                <text class="date">{{ project.date }}</text>
              </view>
              <text v-if="project.contribution" class="summary"
                >本人贡献：{{ project.contribution }}</text
              >
              <text v-if="project.result" class="summary"
                >成果：{{ project.result }}</text
              >
              <text class="resume-source"
                >可追溯：{{
                  project.files.slice(0, 2).join("、") ||
                  project.evidenceLinks[0] ||
                  "核验记录"
                }}</text
              >
            </view>
            <text v-if="!resumeProjects.length" class="empty"
              >暂无已授权项目</text
            >
          </view>
          <view v-if="resumeEvidence.length" class="resume-section">
            <text class="detail-label">学习、证书与实践</text>
            <view
              v-for="record in resumeEvidence"
              :key="record.id"
              class="resume-item"
            >
              <view class="resume-item-heading">
                <text class="record-title">{{ record.title }}</text>
                <text class="date">{{ record.date }}</text>
              </view>
              <text class="summary"
                >{{ kindLabels[record.kind] }} · {{ record.contribution }}</text
              >
              <text v-if="record.result" class="summary"
                >成果：{{ record.result }}</text
              >
              <text class="resume-source"
                >可追溯：{{ record.source }} ·
                {{
                  record.files[0] || record.evidenceLinks[0] || "核验记录"
                }}</text
              >
            </view>
          </view>
          <text v-if="!resumeRecords.length" class="empty"
            >暂无已授权用于个人简历的核验记录</text
          >
          <text class="resume-source"
            >所有展示内容均关联到已核验且本人选择的成长证据</text
          >
        </view>
      </view>
      <button
        class="select-button"
        :disabled="exportingResumePdf"
        @tap="exportResume"
      >
        {{ exportingResumePdf ? "导出中…" : "导出简历 PDF" }}
      </button>
      <view class="privacy-note"
        >此预览与教师端一致，仅展示已核验且本人授权用于“个人简历”的记录。撤销授权后，对应内容将不再展示或导出。</view
      >
    </template>

    <view
      v-if="detailVisible && selectedEvidence"
      class="detail-mask"
      @tap="detailVisible = false"
    >
      <view class="detail-panel" @tap.stop>
        <text class="detail-title">{{ selectedEvidence.title }}</text>
        <view class="record-labels">
          <text class="kind">{{ kindLabels[selectedEvidence.kind] }}</text>
          <text class="status" :class="`status-${selectedEvidence.status}`">{{
            selectedEvidence.statusLabel ||
            statusLabels[selectedEvidence.status]
          }}</text>
          <text class="date">{{ selectedEvidence.date }}</text>
          <text
            class="evidence-level"
            :class="
              selectedEvidence.evidenceLevel
                ? `evidence-${selectedEvidence.evidenceLevel.toLowerCase()}`
                : 'evidence-unrated'
            "
          >
            {{
              evidenceLevelText(
                selectedEvidence.evidenceLevel,
                selectedEvidence.evidenceLevelLabel,
              )
            }}
          </text>
        </view>
        <text class="source">{{ selectedEvidence.source }}</text>
        <template v-if="selectedEvidence.summary">
          <text class="detail-label">内容说明</text>
          <text class="detail-copy">{{ selectedEvidence.summary }}</text>
        </template>
        <view v-if="selectedEvidence.contribution" class="contribution">
          <text>本人参与</text><text>{{ selectedEvidence.contribution }}</text>
        </view>
        <template v-if="selectedEvidence.participants.length">
          <text class="detail-label">参与者</text>
          <text class="detail-copy">{{
            selectedEvidence.participants.join("、")
          }}</text>
        </template>
        <template v-if="selectedEvidence.capabilityTags.length">
          <text class="detail-label">能力标签</text>
          <view class="capability-tags">
            <text
              v-for="tag in selectedEvidence.capabilityTags"
              :key="tag"
              class="capability-tag"
              >{{ tag }}</text
            >
          </view>
        </template>
        <template v-if="selectedEvidence.reviewer">
          <text class="detail-label">核验主体</text>
          <text class="detail-copy">
            {{ selectedEvidence.reviewer }}
            {{ selectedEvidence.reviewedAt?.slice(0, 10) || "" }}
          </text>
        </template>
        <template v-if="selectedEvidence.result">
          <text class="detail-label">成果结果</text>
          <text class="detail-copy">{{ selectedEvidence.result }}</text>
        </template>
        <template v-if="selectedEvidence.aiUsed">
          <text class="detail-label">AI 使用说明</text>
          <text class="detail-copy">{{
            selectedEvidence.aiUsage || "使用过生成式 AI"
          }}</text>
        </template>
        <view
          v-if="
            selectedEvidence.files.length ||
            selectedEvidence.evidenceLinks.length
          "
          class="files"
        >
          <text
            v-for="file in selectedEvidence.files"
            :key="file"
            class="file"
            >{{ file }}</text
          >
          <text
            v-for="link in selectedEvidence.evidenceLinks"
            :key="link"
            class="file evidence-link"
            @tap="copyEvidenceLink(link)"
            >{{ link }}</text
          >
        </view>
        <text v-if="selectedEvidence.reviewFeedback" class="detail-feedback">
          审核意见：{{ selectedEvidence.reviewFeedback }}
        </text>
        <text
          v-if="selectedEvidence.statusCode === 'pending'"
          class="detail-notice"
        >
          记录正在审核中，暂不能修改；如需调整，请等待审核结果。
        </text>
        <text
          v-else-if="
            selectedEvidence.statusCode === 'verified' &&
            selectedEvidence.evidenceId
          "
          class="detail-notice"
        >
          {{
            selectedEvidence.kind === "project"
              ? "修改后会撤销原简历授权；保存后可重新选择是否授权。"
              : "修改后会撤销原简历授权；教师核验通过后可重新授权。"
          }}
        </text>
        <view class="form-actions">
          <button @tap="detailVisible = false">关闭</button>
          <button
            v-if="canEditEvidence(selectedEvidence)"
            class="select-button"
            @tap="editEvidenceDetail"
          >
            {{
              selectedEvidence.kind === "project" &&
              selectedEvidence.statusCode !== "pending"
                ? "修改项目"
                : selectedEvidence.statusCode === "verified"
                  ? "修改并重新审核"
                  : "修改并提交审核"
            }}
          </button>
        </view>
      </view>
    </view>
    <view v-if="formVisible" class="form-mask">
      <view class="evidence-form">
        <text class="form-title">{{
          editingEvidenceId
            ? selectedEvidence?.kind === "project" &&
              selectedEvidence?.statusCode !== "pending"
              ? "编辑学生自述项目"
              : evidenceType === "project"
                ? "修改项目并重新提交审核"
                : "修改成长记录并重新提交审核"
            : "提交项目/成长记录"
        }}</text>
        <picker
          v-if="!selectedEvidence || selectedEvidence.kind !== 'project'"
          :range="['项目作品', '成长事件']"
          :value="evidenceType === 'project' ? 0 : 1"
          @change="
            evidenceType =
              Number($event.detail.value) === 0 ? 'project' : 'growth'
          "
        >
          <view class="form-picker"
            >{{ evidenceType === "project" ? "项目作品" : "成长事件" }} ·
            点击切换</view
          >
        </picker>
        <view v-else class="form-picker">项目作品 · 学生自述</view>
        <input
          v-model="evidenceTitle"
          class="form-input"
          placeholder="记录名称"
        />
        <view class="date-range">
          <picker
            mode="date"
            :value="evidenceStartDate"
            @change="evidenceStartDate = $event.detail.value"
          >
            <view class="form-picker">{{
              evidenceStartDate || "选择开始日期"
            }}</view>
          </picker>
          <text>至</text>
          <picker
            mode="date"
            :value="evidenceEndDate"
            @change="evidenceEndDate = $event.detail.value"
          >
            <view class="form-picker">{{
              evidenceEndDate || "选择结束日期"
            }}</view>
          </picker>
        </view>
        <textarea
          v-model="evidenceSummary"
          class="form-textarea"
          placeholder="项目/成长内容与结果"
          maxlength="5000"
        />
        <textarea
          v-model="evidenceContribution"
          class="form-textarea"
          placeholder="本人承担的工作和贡献"
          maxlength="3000"
        />
        <textarea
          v-model="participantsText"
          class="form-textarea"
          placeholder="参与者（每行一位，优先填写角色；如组员、指导教师）"
          maxlength="2000"
        />
        <textarea
          v-model="evidenceResult"
          class="form-textarea"
          placeholder="成果（必填；事实、数字应能从原始证据中核验）"
          maxlength="3000"
        />
        <textarea
          v-model="capabilityTagsText"
          class="form-textarea"
          placeholder="能力标签（每行一项，例如：内容策划、视频剪辑、质量意识）"
          maxlength="2000"
        />
        <view class="ai-row">
          <text>使用过生成式 AI</text>
          <switch :checked="aiUsed" @change="aiUsed = $event.detail.value" />
        </view>
        <input
          v-if="aiUsed"
          v-model="aiUsageSummary"
          class="form-input"
          placeholder="AI 使用说明（选填）"
        />
        <view class="file-row">
          <button class="select-button" @tap="chooseEvidenceFiles">
            选择成果佐证文件
          </button>
          <button
            class="select-button link-toggle-button"
            :class="{ active: showEvidenceLinks }"
            @tap="showEvidenceLinks = !showEvidenceLinks"
          >
            {{ showEvidenceLinks ? "收起佐证链接" : "添加佐证链接" }}
          </button>
          <text v-for="file in selectedFiles" :key="file.path" class="file">{{
            file.name
          }}</text>
        </view>
        <textarea
          v-if="showEvidenceLinks"
          v-model="evidenceLinksText"
          class="form-textarea"
          placeholder="佐证链接（选填，每行一条 HTTP/HTTPS 链接，最多 10 条）"
          maxlength="20480"
        />
        <text class="privacy-note"
          >文件和链接都可作为佐证材料；点击已保存的链接可复制。</text
        >
        <text
          v-if="
            editingEvidenceId && selectedEvidence?.statusCode === 'verified'
          "
          class="privacy-note"
        >
          提交修改后，原简历授权将自动撤销；教师重新核验通过后，可再次授权。
        </text>
        <text class="privacy-note">
          每条记录都必须提供原始证据文件或链接。学生自述项目无需教师审核；完整项目可由本人授权用于个人简历和求职/升学投递。
        </text>
        <text v-if="formError" class="form-error">{{ formError }}</text>
        <view class="form-actions">
          <button :disabled="saving" @tap="formVisible = false">取消</button>
          <button class="select-button" :disabled="saving" @tap="saveEvidence">
            {{
              saving
                ? "保存中…"
                : selectedEvidence?.kind === "project" &&
                    selectedEvidence.statusCode !== "pending"
                  ? "保存项目"
                  : evidenceType === "project"
                    ? "保存学生自述项目"
                    : "提交教师核验"
            }}
          </button>
        </view>
      </view>
    </view>
    <view class="page-footer">
      学生自述项目无需教师审核；完整项目可由本人授权用于个人简历和求职/升学投递
    </view>
  </view>
</template>

<style scoped>
.resume-page {
  min-height: 100vh;
  box-sizing: border-box;
  padding: 28rpx 28rpx 56rpx;
  background: #f3f6fa;
  color: #233b57;
}
.hero {
  padding: 32rpx;
  border-radius: 26rpx;
  color: #fff;
  background: linear-gradient(125deg, #173f70, #347cb8 75%, #5a9bd0);
}
.eyebrow {
  display: block;
  opacity: 0.8;
  font-size: 21rpx;
  letter-spacing: 1rpx;
}
.title {
  display: block;
  margin-top: 13rpx;
  font-size: 40rpx;
  font-weight: 750;
}
.subtitle {
  display: block;
  margin-top: 8rpx;
  opacity: 0.9;
  font-size: 23rpx;
  line-height: 1.6;
}
.sample-name {
  display: inline-block;
  margin-top: 20rpx;
  padding: 8rpx 14rpx;
  border: 1px solid rgb(255 255 255 / 35%);
  border-radius: 24rpx;
  font-size: 21rpx;
}
.demo-notice {
  display: flex;
  flex-direction: column;
  gap: 7rpx;
  margin: 18rpx 0;
  padding: 18rpx 20rpx;
  border: 1px solid #f0d7a2;
  border-radius: 15rpx;
  background: #fff8e9;
  color: #81612d;
  font-size: 22rpx;
  line-height: 1.55;
}
.notice-title {
  font-weight: 700;
}
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10rpx;
}
.stat {
  display: flex;
  min-height: 104rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  border: 1px solid #e3eaf2;
  border-radius: 16rpx;
  background: #fff;
}
.stat-number {
  color: #285d91;
  font-size: 32rpx;
  font-weight: 750;
}
.stat-label {
  margin-top: 5rpx;
  color: #72849a;
  font-size: 20rpx;
}
.tabs {
  display: flex;
  gap: 5rpx;
  margin: 22rpx 0;
  padding: 6rpx;
  border: 1px solid #e1e9f3;
  border-radius: 18rpx;
  background: #eaf0f8;
}
.tabs button,
.filters button {
  margin: 0;
  padding: 0 8rpx;
  border: 0;
  border-radius: 13rpx;
  background: transparent;
  color: #4a6580;
  font-size: 22rpx;
  line-height: 62rpx;
  white-space: nowrap;
}
.tabs button {
  flex: 1;
}
.tabs button.active,
.filters button.active {
  background: #fff;
  color: #215b9a;
  font-weight: 700;
  box-shadow: 0 3rpx 10rpx rgb(30 65 103 / 10%);
}
.section-heading {
  display: flex;
  flex-direction: column;
  gap: 5rpx;
  margin: 8rpx 2rpx 14rpx;
}
.section-title {
  color: #233b57;
  font-size: 30rpx;
  font-weight: 700;
}
.section-note {
  color: #8292a5;
  font-size: 21rpx;
  line-height: 1.5;
}
.video-resume-panel {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
  padding: 26rpx;
  margin: 22rpx 0 30rpx;
  border: 1px solid #dce8f4;
  border-radius: 24rpx;
  background: linear-gradient(180deg, #fff 0%, #f8fbff 100%);
  box-shadow: 0 8rpx 26rpx rgb(37 76 115 / 7%);
}
.video-panel-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12rpx;
}
.video-title-group {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8rpx;
  min-width: 0;
}
.video-kicker {
  color: #4381b4;
  font-size: 19rpx;
  font-weight: 700;
  letter-spacing: 1rpx;
}
.video-title-group .section-title {
  display: block;
}
.video-ready-badge {
  flex: none;
  padding: 8rpx 14rpx;
  border: 1px solid #c5e5d3;
  border-radius: 24rpx;
  background: #edf8f2;
  color: #438565;
  font-size: 19rpx;
}
.video-options {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}
.video-field-label {
  display: block;
  margin-bottom: 8rpx;
  color: #526c87;
  font-size: 21rpx;
  font-weight: 600;
}
.video-field-control {
  display: flex;
  box-sizing: border-box;
  min-height: 76rpx;
  align-items: center;
  justify-content: space-between;
  padding: 0 18rpx;
  border: 1px solid #dce6f0;
  border-radius: 14rpx;
  background: #fff;
  color: #304d6b;
  font-size: 23rpx;
}
.video-field-arrow {
  color: #7892ad;
  font-size: 38rpx;
  line-height: 1;
}
.video-position-input {
  min-height: 76rpx;
  margin: 0;
  border-color: #dce6f0;
  border-radius: 14rpx;
  background: #fff;
}
.video-generate-button {
  width: 100%;
  padding: 0 18rpx;
  margin: 0;
  border: 0;
  border-radius: 15rpx;
  background: linear-gradient(110deg, #246aa7, #418bc1);
  box-shadow: 0 6rpx 14rpx rgb(39 105 161 / 18%);
  color: #fff;
  font-size: 25rpx;
  font-weight: 700;
  line-height: 82rpx;
}
.video-generate-button::after {
  border: 0;
}
.video-generate-button[disabled] {
  opacity: 0.62;
}
.video-status,
.video-error {
  display: block;
  padding: 13rpx 16rpx;
  border-radius: 12rpx;
  background: #edf5fc;
  color: #52789b;
  font-size: 21rpx;
  line-height: 1.5;
}
.video-error {
  background: #fff2ef;
  color: #a55347;
  overflow-wrap: anywhere;
}
.resume-video-player {
  display: block;
  width: 100%;
  height: 400rpx;
  overflow: hidden;
  border-radius: 18rpx;
  background: #111b27;
}
.record-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}
.record {
  padding: 22rpx;
  border: 1px solid #e2e9f1;
  border-radius: 18rpx;
  background: #fff;
}
.record-heading,
.record-labels,
.record-footer,
.resume-item-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10rpx;
}
.record-labels {
  justify-content: flex-start;
}
.kind,
.status {
  padding: 5rpx 10rpx;
  border-radius: 20rpx;
  background: #edf4fc;
  color: #4e7398;
  font-size: 19rpx;
}
.evidence-level {
  padding: 5rpx 10rpx;
  border: 1px solid transparent;
  border-radius: 20rpx;
  font-size: 19rpx;
}
.evidence-a {
  border-color: #b7ddca;
  background: #edf8f2;
  color: #438565;
}
.evidence-b {
  border-color: #c6d9ee;
  background: #eff5fc;
  color: #4b739e;
}
.evidence-c {
  border-color: #eed9ae;
  background: #fff7e8;
  color: #9c762f;
}
.evidence-d,
.evidence-unrated {
  border-color: #e2d4d4;
  background: #f8f1f1;
  color: #946666;
}
.status {
  background: #eef7f2;
  color: #4d8c6b;
}
.status-review {
  background: #fff4e2;
  color: #a9792a;
}
.status-self {
  background: #f1eef8;
  color: #78689e;
}
.date {
  flex: none;
  color: #8b9aac;
  font-size: 20rpx;
}
.record-title {
  display: block;
  margin-top: 14rpx;
  color: #304d6b;
  font-size: 27rpx;
  font-weight: 700;
  line-height: 1.45;
}
.source {
  display: block;
  margin-top: 5rpx;
  color: #8a9aad;
  font-size: 20rpx;
  line-height: 1.5;
}
.summary,
.result {
  display: block;
  margin-top: 11rpx;
  color: #697e94;
  font-size: 22rpx;
  line-height: 1.65;
}
.contribution {
  display: flex;
  gap: 10rpx;
  margin-top: 10rpx;
  padding: 12rpx;
  border-radius: 10rpx;
  background: #f7f9fc;
  color: #697e94;
  font-size: 21rpx;
  line-height: 1.55;
}
.contribution text:first-child {
  flex: none;
  color: #4f6c88;
  font-weight: 650;
}
.result {
  margin-top: 9rpx;
}
.files {
  display: flex;
  flex-wrap: wrap;
  gap: 8rpx;
  margin-top: 12rpx;
}
.file {
  padding: 6rpx 9rpx;
  border: 1px solid #e8eef4;
  border-radius: 7rpx;
  background: #f6f8fb;
  color: #71839a;
  font-size: 19rpx;
}
.record-footer {
  flex-wrap: wrap;
  padding-top: 12rpx;
  margin-top: 12rpx;
  border-top: 1px solid #eff2f6;
}
.consent-scopes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8rpx;
  width: 100%;
  margin-top: 10rpx;
  color: #607890;
  font-size: 19rpx;
}
.consent-scopes button {
  padding: 5rpx 9rpx;
  border: 1px solid #dfe7ef;
  border-radius: 20rpx;
  background: #f7f9fc;
  color: #6b7f95;
  font-size: 18rpx;
  line-height: 1.4;
}
.consent-scopes button.active {
  border-color: #b7ddca;
  background: #edf8f2;
  color: #438565;
}
.reviewer,
.waiting,
.not-eligible {
  color: #4d9675;
  font-size: 19rpx;
}
.waiting,
.not-eligible {
  color: #b4863f;
}
.select-button {
  margin: 0;
  padding: 0 15rpx;
  border: 1px solid #c9dced;
  border-radius: 20rpx;
  background: #f2f7fc;
  color: #315f8c;
  font-size: 20rpx;
  line-height: 48rpx;
}
.link-toggle-button.active {
  border-color: #9dcbb5;
  background: #eaf6ef;
  color: #397c58;
}
.select-button::after {
  border: 0;
}
.filters {
  width: 100%;
  margin-bottom: 14rpx;
  white-space: nowrap;
}
.filters button {
  display: inline-block;
  min-width: 90rpx;
  padding: 0 17rpx;
  margin-right: 8rpx;
  border: 1px solid #e1e9f3;
  background: #fff;
}
.resume-paper {
  padding: 30rpx 25rpx;
  border: 1px solid #e1e7ee;
  border-radius: 16rpx;
  background: #fff;
  box-shadow: 0 7rpx 24rpx rgb(38 68 100 / 5%);
}
.resume-profile {
  display: flex;
  flex-direction: column;
}
.resume-name {
  display: block;
  color: #223b59;
  font-size: 38rpx;
  font-weight: 750;
}
.resume-target {
  display: block;
  margin-top: 8rpx;
  color: #71839a;
  font-size: 22rpx;
}
.resume-meta {
  display: block;
  margin-top: 6rpx;
  color: #8b9aac;
  font-size: 20rpx;
}
.resume-divider {
  height: 1px;
  margin: 21rpx 0;
  background: #e8edf3;
}
.resume-records {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}
.resume-section {
  padding-bottom: 14rpx;
  border-bottom: 1px solid #edf1f5;
}
.resume-item {
  padding-bottom: 17rpx;
  border-bottom: 1px solid #edf1f5;
}
.resume-item:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}
.resume-item .record-title {
  flex: 1;
  margin-top: 0;
  font-size: 24rpx;
}
.resume-item .summary {
  font-size: 21rpx;
}
.resume-source {
  display: block;
  margin-top: 8rpx;
  color: #4d8c6b;
  font-size: 19rpx;
  line-height: 1.5;
}
.empty {
  display: block;
  padding: 20rpx 0;
  color: #8393a6;
  font-size: 22rpx;
  line-height: 1.6;
}
.privacy-note {
  margin-top: 14rpx;
  padding: 14rpx 16rpx;
  border-radius: 10rpx;
  background: #f1f7f3;
  color: #59806a;
  font-size: 21rpx;
  line-height: 1.55;
}
.page-footer {
  padding: 24rpx 0 4rpx;
  color: #9aa7b6;
  font-size: 19rpx;
  text-align: center;
}
.button-demo {
  border: 1px solid #d5e2f2;
  background: #f1f7ff;
  color: #215b9a;
}
.error-notice {
  border-color: #efcaca;
  background: #fff2f2;
  color: #9c4545;
}
.form-mask {
  position: fixed;
  z-index: 20;
  inset: 0;
  display: flex;
  align-items: flex-end;
  background: rgb(17 33 51 / 45%);
}
.detail-mask {
  position: fixed;
  z-index: 21;
  inset: 0;
  display: flex;
  align-items: flex-end;
  background: rgb(17 33 51 / 45%);
}
.detail-panel {
  width: 100%;
  max-height: 84vh;
  box-sizing: border-box;
  padding: 28rpx;
  overflow: auto;
  border-radius: 24rpx 24rpx 0 0;
  background: #fff;
}
.detail-title {
  display: block;
  margin-bottom: 14rpx;
  color: #233b57;
  font-size: 30rpx;
  font-weight: 700;
  line-height: 1.5;
}
.detail-label {
  display: block;
  margin-top: 16rpx;
  color: #4f6c88;
  font-size: 21rpx;
  font-weight: 700;
}
.detail-copy {
  display: block;
  margin-top: 6rpx;
  color: #697e94;
  font-size: 22rpx;
  line-height: 1.65;
  white-space: pre-wrap;
}
.detail-feedback,
.detail-notice {
  display: block;
  margin-top: 14rpx;
  padding: 13rpx 15rpx;
  border-radius: 10rpx;
  background: #fff7e9;
  color: #936c31;
  font-size: 21rpx;
  line-height: 1.55;
}
.detail-notice {
  background: #f1f7fc;
  color: #56738f;
}
.evidence-form {
  width: 100%;
  max-height: 88vh;
  box-sizing: border-box;
  padding: 28rpx;
  overflow: auto;
  border-radius: 24rpx 24rpx 0 0;
  background: #fff;
}
.form-title {
  display: block;
  margin-bottom: 18rpx;
  color: #233b57;
  font-size: 30rpx;
  font-weight: 700;
}
.form-input,
.form-textarea,
.form-picker {
  box-sizing: border-box;
  width: 100%;
  min-height: 76rpx;
  padding: 18rpx;
  margin: 10rpx 0;
  border: 1px solid #e1e8f0;
  border-radius: 12rpx;
  background: #fbfcfe;
  color: #304d6b;
  font-size: 23rpx;
}
.date-range {
  display: flex;
  align-items: center;
  gap: 12rpx;
}
.date-range picker {
  flex: 1;
  min-width: 0;
}
.form-textarea {
  min-height: 130rpx;
}
.ai-row,
.form-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
  margin: 14rpx 0;
  color: #607890;
  font-size: 22rpx;
}
.file-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8rpx;
  margin: 12rpx 0;
}
.form-error {
  display: block;
  color: #b34343;
  font-size: 21rpx;
}
.form-actions button {
  flex: 1;
  margin: 0;
}
.form-actions .select-button {
  flex: 2;
}
@media (max-width: 380px) {
  .resume-page {
    padding-right: 20rpx;
    padding-left: 20rpx;
  }
  .stat {
    min-height: 94rpx;
  }
  .stat-number {
    font-size: 28rpx;
  }
  .stat-label {
    font-size: 18rpx;
  }
}
</style>
