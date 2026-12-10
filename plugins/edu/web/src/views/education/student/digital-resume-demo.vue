<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage } from "element-plus";
import {
  ArrowLeft,
  ArrowRight,
  Briefcase,
  Check,
  CircleCheck,
  Clock,
  Collection,
  Document,
  Download,
  Link,
  MagicStick,
  User,
  Warning,
} from "@element-plus/icons-vue";
import {
  getDigitalResumePreview,
  getDigitalResumeReviewQueue,
  getDigitalResumeVideo,
  getDigitalResumeVideoFile,
  reviewDigitalResumeEvidence,
  type DigitalResumeItem,
  type DigitalResumeVideoJob,
} from "@plugins/edu/web/src/api/eduStudentDigitalResume";

defineOptions({ name: "EduStudentDigitalResume" });

type ProjectStatus =
  | "verified"
  | "review"
  | "draft"
  | "returned"
  | "rejected"
  | "recorded"
  | "self_attested";
type EvidenceKind = "assignment" | "certificate" | "internship" | "growth";
type EvidenceStatus = ProjectStatus | "self";
type ReviewDecision = "approve" | "return" | "reject";
type Project = {
  id: string;
  title: string;
  category: string;
  date: string;
  evidenceLevel: DigitalResumeItem["evidenceLevel"];
  evidenceLevelLabel: string;
  summary: string;
  role: string;
  result: string;
  participants: string[];
  capabilityTags: string[];
  originalEvidence: string[];
  reviewedAt?: string;
  aiUsage: string;
  skills: string[];
  status: ProjectStatus;
  evidence: string[];
  evidenceLinks: string[];
  reviewer?: string;
  reviewFeedback?: string;
  evidenceId?: string | null;
  sourceType?: string;
  sourceId?: string;
  consentGranted?: boolean;
};
type GrowthEvidence = {
  id: string;
  kind: EvidenceKind;
  title: string;
  date: string;
  evidenceLevel: DigitalResumeItem["evidenceLevel"];
  evidenceLevelLabel: string;
  source: string;
  summary: string;
  contribution: string;
  result: string;
  participants: string[];
  capabilityTags: string[];
  originalEvidence: string[];
  reviewedAt?: string;
  evidence: string[];
  evidenceLinks: string[];
  skills: string[];
  status: EvidenceStatus;
  reviewer?: string;
  reviewFeedback?: string;
  resumeEligible: boolean;
  evidenceId?: string | null;
  sourceType?: string;
  sourceId?: string;
  consentGranted?: boolean;
};
type ReviewQueueItem = {
  id: string;
  title: string;
  category: string;
  date: string;
  evidenceLevel: DigitalResumeItem["evidenceLevel"];
  evidenceLevelLabel: string;
  summary: string;
  contribution: string;
  participants: string[];
  result: string;
  capabilityTags: string[];
  originalEvidence: string[];
  evidence: string[];
  evidenceLinks: string[];
  aiUsage?: string;
  projectId?: string;
  evidenceId?: string;
};
type AuditEntry = {
  id: string;
  time: string;
  actor: string;
  action: string;
  target: string;
};
type TimelineItem = {
  id: string;
  title: string;
  date: string;
  category: string;
  summary: string;
  status: EvidenceStatus;
  evidenceCount: number;
  evidenceLevel: DigitalResumeItem["evidenceLevel"];
  evidenceLevelLabel: string;
  reviewer?: string;
  projectId?: string;
  evidenceId?: string;
};

const route = useRoute();
const router = useRouter();
const studentId = computed(() => String(route.params.id || ""));
const activeTab = ref("overview");
const projectFilter = ref<"all" | ProjectStatus>("all");
const evidenceFilter = ref<"all" | EvidenceKind>("all");
const evidenceStatusFilter = ref<"all" | EvidenceStatus>("all");
const student = ref<{
  id: string;
  studentNo: string;
  name: string;
  className: string;
  majorName: string;
}>();
const loading = ref(false);
const loadError = ref("");
const detailVisible = ref(false);
const evidenceDetailVisible = ref(false);
const reviewDialogVisible = ref(false);
const selectedProject = ref<Project>();
const selectedEvidence = ref<GrowthEvidence>();
const selectedReviewItem = ref<ReviewQueueItem>();
const reviewFeedback = ref("");
const reviewSubmitting = ref(false);
const auditLog = ref<AuditEntry[]>([]);

const projects = ref<Project[]>([]);
const growthEvidence = ref<GrowthEvidence[]>([]);
const videoResume = ref<DigitalResumeVideoJob | null>(null);
const videoResumeUrl = ref("");
const videoResumeError = ref("");
let workspaceLoadRequest = 0;
let videoPollTimer: number | undefined;
let videoResumeUrlJobId = "";
let videoRequestId = 0;

function clearVideoResumeUrl() {
  if (videoResumeUrl.value) URL.revokeObjectURL(videoResumeUrl.value);
  videoResumeUrl.value = "";
  videoResumeUrlJobId = "";
}

function scheduleVideoResumeRefresh(requestedStudentId: string) {
  if (videoPollTimer !== undefined) window.clearTimeout(videoPollTimer);
  videoPollTimer = window.setTimeout(() => {
    void loadTeacherVideoResume(requestedStudentId);
  }, 10_000);
}

async function loadTeacherVideoResume(requestedStudentId: string) {
  const requestId = ++videoRequestId;
  try {
    const response = await getDigitalResumeVideo(requestedStudentId);
    if (
      requestId !== videoRequestId ||
      requestedStudentId !== studentId.value
    ) {
      return;
    }
    const job = response.data;
    videoResume.value = job;
    videoResumeError.value = "";
    if (!job || !job.hasVideo) {
      clearVideoResumeUrl();
    } else if (videoResumeUrlJobId !== job.id) {
      clearVideoResumeUrl();
      const file = await getDigitalResumeVideoFile(job.id);
      if (
        requestId !== videoRequestId ||
        requestedStudentId !== studentId.value
      ) {
        return;
      }
      videoResumeUrl.value = URL.createObjectURL(file);
      videoResumeUrlJobId = job.id;
    }
  } catch {
    if (requestId === videoRequestId) {
      const hasKnownVideoResume = videoResume.value !== null;
      videoResume.value = null;
      videoResumeError.value = hasKnownVideoResume
        ? "视频简历状态加载失败，请稍后刷新重试。"
        : "";
      clearVideoResumeUrl();
    }
  } finally {
    if (requestedStudentId === studentId.value) {
      scheduleVideoResumeRefresh(requestedStudentId);
    }
  }
}

function displayDatePart(value: string) {
  if (!value) return "";
  const date = value.slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(date)
    ? `${date.slice(0, 7).replace("-", ".")}`
    : value;
}

function displayDate(value: string) {
  const [start, end] = value.split(" – ", 2);
  return end === undefined
    ? displayDatePart(value)
    : `${displayDatePart(start)} – ${displayDatePart(end)}`;
}

function evidenceLevelType(level: DigitalResumeItem["evidenceLevel"]) {
  if (level === "A") return "success";
  if (level === "B") return "primary";
  if (level === "C") return "warning";
  return "info";
}

function evidenceLevelText(
  level: DigitalResumeItem["evidenceLevel"],
  label: string,
) {
  return level ? `${level}级 · ${label}` : label;
}

function statusFromApi(status: DigitalResumeItem["status"]): EvidenceStatus {
  return status === "pending" ? "review" : status;
}

function projectStatusFromApi(
  status: DigitalResumeItem["status"],
): ProjectStatus {
  return status === "pending" ? "review" : status;
}

function loadWorkspaceItems(items: DigitalResumeItem[]) {
  projects.value = items
    .filter((item) => item.kind === "project")
    .map((item) => ({
      id: item.id,
      evidenceId: item.evidenceId,
      sourceType: item.sourceType,
      sourceId: item.sourceId,
      title: item.title,
      category: item.aiUsed ? "智能体协作项目" : item.source,
      date: displayDate(item.date),
      evidenceLevel: item.evidenceLevel,
      evidenceLevelLabel: item.evidenceLevelLabel,
      summary: item.summary,
      role: item.contribution,
      result: item.result,
      participants: item.participants,
      capabilityTags: item.capabilityTags,
      originalEvidence: item.originalEvidence,
      reviewedAt: item.reviewedAt,
      aiUsage: item.aiUsage,
      skills: [],
      status: projectStatusFromApi(item.status),
      evidence: item.files,
      evidenceLinks: item.evidenceLinks,
      reviewer: item.reviewer,
      reviewFeedback: item.reviewFeedback,
      consentGranted: item.consentGranted,
    }));
  growthEvidence.value = items
    .filter(
      (item): item is DigitalResumeItem & { kind: EvidenceKind } =>
        item.kind !== "project",
    )
    .map((item) => ({
      id: item.id,
      evidenceId: item.evidenceId,
      sourceType: item.sourceType,
      sourceId: item.sourceId,
      kind: item.kind,
      title: item.title,
      date: displayDate(item.date),
      evidenceLevel: item.evidenceLevel,
      evidenceLevelLabel: item.evidenceLevelLabel,
      source: item.source,
      summary: item.summary,
      contribution: item.contribution,
      result: item.result,
      participants: item.participants,
      capabilityTags: item.capabilityTags,
      originalEvidence: item.originalEvidence,
      reviewedAt: item.reviewedAt,
      evidence: item.files,
      evidenceLinks: item.evidenceLinks,
      skills: [],
      status: statusFromApi(item.status),
      reviewer: item.reviewer,
      reviewFeedback: item.reviewFeedback,
      resumeEligible: item.resumeEligible,
      consentGranted: item.consentGranted,
    }));
}

async function loadResumeWorkspace() {
  const requestId = ++workspaceLoadRequest;
  const requestedStudentId = studentId.value;
  loading.value = true;
  loadError.value = "";
  student.value = undefined;
  projects.value = [];
  growthEvidence.value = [];
  auditLog.value = [];
  try {
    const response = await getDigitalResumeReviewQueue(requestedStudentId);
    if (requestId !== workspaceLoadRequest) return;
    const data = response.data;
    student.value = data.student;
    loadWorkspaceItems(data.records || data.items);
    auditLog.value = data.auditLog;
    void loadTeacherVideoResume(requestedStudentId);
  } catch (error) {
    if (requestId !== workspaceLoadRequest) return;
    projects.value = [];
    growthEvidence.value = [];
    auditLog.value = [];
    videoResume.value = null;
    videoResumeError.value = "";
    clearVideoResumeUrl();
    loadError.value =
      error instanceof Error ? error.message : "读取学生数字简历失败";
  } finally {
    if (requestId === workspaceLoadRequest) loading.value = false;
  }
}

watch(
  studentId,
  () => {
    if (videoPollTimer !== undefined) window.clearTimeout(videoPollTimer);
    videoRequestId++;
    videoResume.value = null;
    videoResumeError.value = "";
    clearVideoResumeUrl();
    void loadResumeWorkspace();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  if (videoPollTimer !== undefined) window.clearTimeout(videoPollTimer);
  videoRequestId++;
  clearVideoResumeUrl();
});

const verifiedProjects = computed(() =>
  projects.value.filter((project) => project.status === "verified"),
);
const resumeProjects = computed(() =>
  projects.value.filter(
    (project) =>
      ["verified", "self_attested"].includes(project.status) &&
      project.consentGranted,
  ),
);
const resumeEvidence = computed(() =>
  growthEvidence.value.filter(
    (record) =>
      record.status === "verified" &&
      record.resumeEligible &&
      record.consentGranted,
  ),
);
const timelineItems = computed<TimelineItem[]>(() =>
  [
    ...projects.value.map((project) => ({
      id: project.id,
      title: project.title,
      date: project.date,
      evidenceLevel: project.evidenceLevel,
      evidenceLevelLabel: project.evidenceLevelLabel,
      category: project.category,
      summary: project.summary,
      status: project.status,
      evidenceCount: project.evidence.length + project.evidenceLinks.length,
      reviewer: project.reviewer,
      projectId: project.id,
    })),
    ...growthEvidence.value.map((record) => ({
      id: record.id,
      title: record.title,
      date: record.date,
      evidenceLevel: record.evidenceLevel,
      evidenceLevelLabel: record.evidenceLevelLabel,
      category: evidenceKindLabel(record.kind),
      summary: record.summary,
      status: record.status,
      evidenceCount: record.evidence.length + record.evidenceLinks.length,
      reviewer: record.reviewer,
      evidenceId: record.id,
    })),
  ].sort((a, b) => timelineSortKey(b.date) - timelineSortKey(a.date)),
);
const visibleGrowthEvidence = computed(() =>
  growthEvidence.value.filter(
    (record) =>
      (evidenceFilter.value === "all" ||
        record.kind === evidenceFilter.value) &&
      (evidenceStatusFilter.value === "all" ||
        record.status === evidenceStatusFilter.value),
  ),
);
const evidenceCounts = computed(() => ({
  all: growthEvidence.value.length,
  assignment: growthEvidence.value.filter(
    (record) => record.kind === "assignment",
  ).length,
  certificate: growthEvidence.value.filter(
    (record) => record.kind === "certificate",
  ).length,
  internship: growthEvidence.value.filter(
    (record) => record.kind === "internship",
  ).length,
  growth: growthEvidence.value.filter((record) => record.kind === "growth")
    .length,
}));
const allEvidenceCount = computed(
  () => projects.value.length + growthEvidence.value.length,
);
const verifiedEvidenceCount = computed(
  () =>
    verifiedProjects.value.length +
    growthEvidence.value.filter((record) => record.status === "verified")
      .length,
);
const reviewEvidenceCount = computed(
  () =>
    projectCounts.value.review +
    growthEvidence.value.filter((record) => record.status === "review").length,
);
const selectedResumeEvidenceCount = computed(
  () => resumeProjects.value.length + resumeEvidence.value.length,
);
const visibleProjects = computed(() =>
  projectFilter.value === "all"
    ? projects.value
    : projects.value.filter(
        (project) => project.status === projectFilter.value,
      ),
);
const projectCounts = computed(() => ({
  all: projects.value.length,
  verified: verifiedProjects.value.length,
  selfAttested: projects.value.filter(
    (project) => project.status === "self_attested",
  ).length,
  review: projects.value.filter((project) => project.status === "review")
    .length,
  draft: projects.value.filter((project) => project.status === "draft").length,
  returned: projects.value.filter((project) => project.status === "returned")
    .length,
  rejected: projects.value.filter((project) => project.status === "rejected")
    .length,
}));

function statusLabel(status: EvidenceStatus) {
  return {
    verified: "已核验",
    review: "待核验",
    draft: "草稿",
    returned: "退回补充",
    rejected: "未通过",
    recorded: "校内档案",
    self: "学生自述",
    self_attested: "学生自述",
  }[status];
}

function statusType(status: EvidenceStatus) {
  return status === "verified"
    ? "success"
    : status === "review" || status === "returned" || status === "self_attested"
      ? "warning"
      : status === "rejected"
        ? "danger"
        : "info";
}

function evidenceKindLabel(kind: EvidenceKind) {
  return {
    assignment: "课程作业",
    certificate: "技能证书",
    internship: "实习实践",
    growth: "成长事件",
  }[kind];
}

function timelineSortKey(date: string) {
  return date === "刚刚"
    ? Number.MAX_SAFE_INTEGER
    : Number(date.replace(".", ""));
}

const reviewQueue = computed<ReviewQueueItem[]>(() => [
  ...projects.value
    .filter((project) => project.status === "review")
    .map((project) => ({
      id: project.id,
      title: project.title,
      category: project.category,
      date: project.date,
      evidenceLevel: project.evidenceLevel,
      evidenceLevelLabel: project.evidenceLevelLabel,
      summary: project.summary,
      contribution: project.role,
      participants: project.participants,
      result: project.result,
      capabilityTags: project.capabilityTags,
      originalEvidence: project.originalEvidence,
      evidence: project.evidence,
      evidenceLinks: project.evidenceLinks,
      aiUsage: project.aiUsage,
      projectId: project.id,
      evidenceId: project.evidenceId || undefined,
    })),
  ...growthEvidence.value
    .filter((record) => record.status === "review")
    .map((record) => ({
      id: record.id,
      title: record.title,
      category: evidenceKindLabel(record.kind),
      date: record.date,
      evidenceLevel: record.evidenceLevel,
      evidenceLevelLabel: record.evidenceLevelLabel,
      summary: record.summary,
      contribution: record.contribution,
      participants: record.participants,
      result: record.result,
      capabilityTags: record.capabilityTags,
      originalEvidence: record.originalEvidence,
      evidence: record.evidence,
      evidenceLinks: record.evidenceLinks,
      evidenceId: record.evidenceId || undefined,
    })),
]);

function openReview(item: ReviewQueueItem) {
  selectedReviewItem.value = item;
  reviewFeedback.value = "";
  reviewDialogVisible.value = true;
}

async function submitReview(decision: ReviewDecision) {
  const item = selectedReviewItem.value;
  if (!item) return;
  if (decision !== "approve" && !reviewFeedback.value.trim()) {
    ElMessage.warning("退回或拒绝时请填写处理意见");
    return;
  }
  const action =
    decision === "approve"
      ? "核验通过"
      : decision === "return"
        ? "退回补充"
        : "核验未通过";
  if (!item.evidenceId) {
    ElMessage.error("该记录不支持在线核验，请刷新后重试");
    return;
  }
  reviewSubmitting.value = true;
  try {
    await reviewDigitalResumeEvidence(item.evidenceId, {
      decision,
      feedback: reviewFeedback.value.trim(),
    });
    await loadResumeWorkspace();
    reviewDialogVisible.value = false;
    selectedReviewItem.value = undefined;
    ElMessage.success(`${action}：${item.title}`);
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "核验提交失败");
  } finally {
    reviewSubmitting.value = false;
  }
}

function openProject(project: Project) {
  selectedProject.value = project;
  detailVisible.value = true;
}

function openEvidence(record: GrowthEvidence) {
  selectedEvidence.value = record;
  evidenceDetailVisible.value = true;
}

function openTimelineItem(item: TimelineItem) {
  const project = projects.value.find((entry) => entry.id === item.projectId);
  if (project) {
    openProject(project);
    return;
  }
  const record = growthEvidence.value.find(
    (entry) => entry.id === item.evidenceId,
  );
  if (record) openEvidence(record);
}

function backToPortrait() {
  const studentId = String(route.params.id || "demo");
  router.push(`/students/list/portrait/${encodeURIComponent(studentId)}`);
}

async function downloadResume() {
  try {
    const response = await getDigitalResumePreview(studentId.value);
    const url = URL.createObjectURL(response);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "student-digital-resume.html";
    anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    ElMessage.success("已导出已授权简历预览");
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : "简历导出失败");
  }
}
</script>

<template>
  <div class="digital-resume-page">
    <header class="demo-hero">
      <div class="hero-copy">
        <div class="hero-eyebrow"><MagicStick /> 学生成长证据中心</div>
        <h1>学生数字分身</h1>
        <p>让每一次学习、实践与智能体协作，都沉淀为可验证的成长证据。</p>
        <div class="hero-pills">
          <span><CircleCheck /> 真实作品可追溯</span>
          <span><User /> 学生贡献可说明</span>
          <span><CircleCheck /> 简历授权由学生决定</span>
        </div>
      </div>
      <div class="hero-actions">
        <el-button plain @click="backToPortrait"
          ><ArrowLeft /> 返回学生画像</el-button
        >
      </div>
    </header>

    <el-alert
      class="demo-alert"
      :type="loadError ? 'error' : 'info'"
      :closable="false"
      show-icon
      :title="
        loadError ||
        (loading
          ? '正在读取该学生真实成长证据…'
          : '此页面展示真实业务档案与学生本人提交记录；教师仅可核验当前关联学生，简历用途授权由学生本人控制。')
      "
    />

    <section class="student-card surface-card">
      <div class="student-identity">
        <el-avatar :size="68" class="student-avatar">{{
          student?.name?.slice(0, 1) || "学"
        }}</el-avatar>
        <div class="identity-copy">
          <div class="identity-name">
            <h2>{{ student?.name || "学生档案" }}</h2>
            <el-tag type="success" effect="light" round>在籍</el-tag>
            <el-tag effect="plain" round>学生数字简历</el-tag>
          </div>
          <p>
            {{ student?.majorName || "专业信息暂缺" }} ·
            {{ student?.className || "班级信息暂缺" }}
            <span>学号：{{ student?.studentNo || "—" }}</span>
          </p>
          <div class="identity-meta">
            <span><User /> 仅关联班主任可核验</span>
            <span><Clock /> 证据来源可追溯</span>
            <span><Collection /> 操作记录 {{ auditLog.length }} 条</span>
          </div>
        </div>
      </div>
    </section>

    <section class="metric-grid">
      <article class="metric-card surface-card metric-blue">
        <div class="metric-icon"><Briefcase /></div>
        <div class="metric-label">成长证据</div>
        <div class="metric-value">{{ allEvidenceCount }}<small>项</small></div>
        <div class="metric-foot">
          <span class="dot dot-blue" />项目、作业、证书、实习与成长事件
        </div>
      </article>
      <article class="metric-card surface-card metric-green">
        <div class="metric-icon"><CircleCheck /></div>
        <div class="metric-label">已核验证据</div>
        <div class="metric-value">
          {{ verifiedEvidenceCount }}<small>项</small>
        </div>
        <div class="metric-foot">
          <span class="dot dot-green" />可作为可信成长记录
        </div>
      </article>
      <article class="metric-card surface-card metric-orange">
        <div class="metric-icon"><Clock /></div>
        <div class="metric-label">等待教师核验</div>
        <div class="metric-value">
          {{ reviewEvidenceCount }}<small>项</small>
        </div>
        <div class="metric-foot">
          <span class="dot dot-orange" />核验前不会进入正式简历
        </div>
      </article>
      <article class="metric-card surface-card metric-purple">
        <div class="metric-icon"><Document /></div>
        <div class="metric-label">简历已选证据</div>
        <div class="metric-value">
          {{ selectedResumeEvidenceCount }}<small>项</small>
        </div>
        <div class="metric-foot">
          <span class="dot dot-purple" />仅展示已核验且本人选择的内容
        </div>
      </article>
    </section>

    <section class="main-panel surface-card">
      <el-tabs v-model="activeTab" class="demo-tabs">
        <el-tab-pane name="overview">
          <template #label
            ><span class="tab-label"><MagicStick /> 成长总览</span></template
          >
          <div class="overview-grid">
            <div class="overview-main">
              <div class="section-heading">
                <div>
                  <h3>我的成长时间线</h3>
                  <p>
                    汇总项目、课程作业、证书、实习实践与成长事件；记录来源、核验状态和佐证。
                  </p>
                </div>
              </div>
              <div class="growth-timeline">
                <article
                  v-for="item in timelineItems"
                  :key="item.id"
                  class="timeline-entry"
                >
                  <div class="timeline-rail">
                    <span
                      class="timeline-node"
                      :class="{
                        'verified-node': item.status === 'verified',
                        'pending-node': item.status === 'review',
                        'self-node': item.status === 'self',
                        'returned-node':
                          item.status === 'returned' ||
                          item.status === 'rejected',
                      }"
                    >
                      <Check v-if="item.status === 'verified'" />
                      <Clock v-else-if="item.status === 'review'" />
                      <Warning
                        v-else-if="
                          item.status === 'returned' ||
                          item.status === 'rejected'
                        "
                      />
                      <User v-else />
                    </span>
                  </div>
                  <div class="timeline-content">
                    <div class="entry-top">
                      <time>{{ item.date }}</time>
                      <el-tag
                        :type="statusType(item.status)"
                        size="small"
                        effect="plain"
                        >{{ statusLabel(item.status) }}</el-tag
                      >
                      <el-tag size="small" effect="plain">{{
                        item.category
                      }}</el-tag>
                      <el-tag
                        :type="evidenceLevelType(item.evidenceLevel)"
                        size="small"
                        effect="plain"
                      >
                        {{
                          evidenceLevelText(
                            item.evidenceLevel,
                            item.evidenceLevelLabel,
                          )
                        }}
                      </el-tag>
                    </div>
                    <button class="entry-title" @click="openTimelineItem(item)">
                      {{ item.title }} <ArrowRight />
                    </button>
                    <p>{{ item.summary }}</p>
                    <div class="entry-evidence">
                      <span
                        ><Document /> {{ item.evidenceCount }} 项佐证材料</span
                      >
                      <span v-if="item.reviewer"
                        ><CircleCheck /> {{ item.reviewer }}</span
                      >
                      <span v-else-if="item.status === 'verified'"
                        ><CircleCheck /> 已核验</span
                      >
                      <span v-else-if="item.status === 'self_attested'"
                        ><User /> 学生自述</span
                      >
                      <span v-else><Clock /> 等待核验或补充</span>
                    </div>
                  </div>
                </article>
              </div>
              <el-button
                class="view-all-button"
                link
                type="primary"
                @click="activeTab = 'evidence'"
              >
                按来源管理成长证据 <ArrowRight />
              </el-button>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane name="review">
          <template #label
            ><span class="tab-label"
              ><CircleCheck /> 教师核验
              <el-badge
                :value="reviewQueue.length"
                :hidden="!reviewQueue.length"
            /></span>
            ></template
          >
          <div class="section-heading project-heading">
            <div>
              <h3>成长证据核验工作台</h3>
              <p>
                核对学生提交的项目、参与贡献与佐证材料；通过后仍需学生本人授权，才会进入简历。
              </p>
            </div>
            <el-tag type="warning" effect="light"
              ><Clock /> {{ reviewQueue.length }} 项待处理</el-tag
            >
          </div>
          <el-alert
            class="evidence-source-alert"
            type="info"
            :closable="false"
            show-icon
            title="核验处理会写入正式档案和审计记录；只有当前关联班主任可执行核验。"
          />
          <div v-if="reviewQueue.length" class="review-queue">
            <article
              v-for="item in reviewQueue"
              :key="item.id"
              class="review-card"
            >
              <div class="review-card-heading">
                <div>
                  <el-tag size="small" effect="plain">{{
                    item.category
                  }}</el-tag>
                  <el-tag
                    :type="evidenceLevelType(item.evidenceLevel)"
                    size="small"
                    effect="plain"
                  >
                    {{
                      evidenceLevelText(
                        item.evidenceLevel,
                        item.evidenceLevelLabel,
                      )
                    }}
                  </el-tag>
                  <time>{{ item.date }}</time>
                </div>
                <el-tag type="warning" size="small" effect="light"
                  >待核验</el-tag
                >
              </div>
              <h4>{{ item.title }}</h4>
              <p>{{ item.summary }}</p>
              <div v-if="item.contribution" class="review-contribution">
                <strong>学生贡献</strong>{{ item.contribution }}
              </div>
              <div v-if="item.participants.length" class="review-contribution">
                <strong>参与者</strong>{{ item.participants.join("、") }}
              </div>
              <div v-if="item.result" class="review-contribution">
                <strong>成果</strong>{{ item.result }}
              </div>
              <div v-if="item.capabilityTags.length" class="project-skill-tags">
                <el-tag
                  v-for="skill in item.capabilityTags"
                  :key="skill"
                  size="small"
                  effect="plain"
                  >{{ skill }}</el-tag
                >
              </div>
              <div v-if="item.aiUsage" class="review-ai-usage">
                <MagicStick /> {{ item.aiUsage }}
              </div>
              <div class="evidence-files">
                <span
                  v-for="file in item.evidence"
                  :key="file"
                  class="evidence-file-chip"
                  ><Document /> {{ file }}</span
                >
                <a
                  v-for="link in item.evidenceLinks"
                  :key="link"
                  :href="link"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="evidence-file-chip evidence-link-chip"
                  ><Link /> {{ link }}</a
                >
              </div>
              <div class="review-card-actions">
                <span><Warning /> 待核验前不会进入简历</span>
                <el-button type="primary" @click="openReview(item)"
                  >核对并处理 <ArrowRight
                /></el-button>
              </div>
            </article>
          </div>
          <el-empty v-else description="当前没有待核验的成长证据" />

          <section class="audit-panel">
            <div class="section-heading compact-heading">
              <div>
                <h3>操作审计记录</h3>
                <p>记录学生提交、教师核验和简历用途授权变更。</p>
              </div>
            </div>
            <div v-if="auditLog.length" class="audit-list">
              <article
                v-for="entry in auditLog"
                :key="entry.id"
                class="audit-entry"
              >
                <div class="audit-marker"><Clock /></div>
                <div class="audit-entry-copy">
                  <strong>{{ entry.action }}</strong>
                  <span>{{ entry.target }}</span>
                </div>
                <div class="audit-entry-meta">
                  <span>{{ entry.actor }}</span>
                  <time>{{ entry.time }}</time>
                </div>
              </article>
            </div>
          </section>
        </el-tab-pane>

        <el-tab-pane name="evidence">
          <template #label
            ><span class="tab-label"
              ><Collection /> 成长证据
              <el-badge :value="evidenceCounts.all" /></span
          ></template>
          <div class="section-heading project-heading">
            <div>
              <h3>多来源成长证据</h3>
              <p>
                逐步汇入课程作业、职业证书、实习实践和成长事件；每条记录保留来源、本人贡献、佐证及核验状态。
              </p>
            </div>
          </div>
          <el-alert
            class="evidence-source-alert"
            type="info"
            :closable="false"
            show-icon
            title="页面实时读取已发布学生作品、作业提交、校内证书/荣誉/技能/职务与审核通过的实习记录；学生自述项目单独展示，不进入教师核验队列。"
          />
          <div class="evidence-filters">
            <el-radio-group v-model="evidenceFilter" size="default">
              <el-radio-button value="all"
                >全部 {{ evidenceCounts.all }}</el-radio-button
              >
              <el-radio-button value="assignment"
                >课程作业 {{ evidenceCounts.assignment }}</el-radio-button
              >
              <el-radio-button value="certificate"
                >证书 {{ evidenceCounts.certificate }}</el-radio-button
              >
              <el-radio-button value="internship"
                >实习实践 {{ evidenceCounts.internship }}</el-radio-button
              >
              <el-radio-button value="growth"
                >成长事件 {{ evidenceCounts.growth }}</el-radio-button
              >
            </el-radio-group>
            <el-select
              v-model="evidenceStatusFilter"
              class="evidence-status-filter"
              aria-label="按核验状态筛选"
            >
              <el-option label="所有状态" value="all" />
              <el-option label="已核验" value="verified" />
              <el-option label="学生自述" value="self_attested" />
              <el-option label="待核验" value="review" />
              <el-option label="学生自述" value="self" />
              <el-option label="草稿" value="draft" />
              <el-option label="退回补充" value="returned" />
              <el-option label="未通过" value="rejected" />
              <el-option label="校内档案" value="recorded" />
            </el-select>
          </div>
          <div v-if="visibleGrowthEvidence.length" class="evidence-grid">
            <article
              v-for="record in visibleGrowthEvidence"
              :key="record.id"
              class="evidence-card"
            >
              <div class="evidence-card-head">
                <span class="evidence-kind-icon"><Document /></span>
                <div class="evidence-title-copy">
                  <div class="evidence-title-tags">
                    <el-tag size="small" effect="plain">{{
                      evidenceKindLabel(record.kind)
                    }}</el-tag>
                    <el-tag
                      :type="statusType(record.status)"
                      size="small"
                      effect="light"
                      >{{ statusLabel(record.status) }}</el-tag
                    >
                    <el-tag
                      :type="evidenceLevelType(record.evidenceLevel)"
                      size="small"
                      effect="plain"
                    >
                      {{
                        evidenceLevelText(
                          record.evidenceLevel,
                          record.evidenceLevelLabel,
                        )
                      }}
                    </el-tag>
                  </div>
                  <h4>{{ record.title }}</h4>
                  <span>{{ record.source }} · {{ record.date }}</span>
                </div>
              </div>
              <p class="evidence-summary">{{ record.summary }}</p>
              <div class="evidence-contribution">
                <strong>本人参与</strong>{{ record.contribution }}
              </div>
              <div v-if="record.reviewFeedback" class="review-feedback">
                <Warning /> {{ record.reviewFeedback }}
              </div>
              <div class="evidence-files">
                <span
                  v-for="file in record.evidence"
                  :key="file"
                  class="evidence-file-chip"
                  ><Document /> {{ file }}</span
                >
              </div>
              <div class="evidence-card-footer">
                <span
                  v-if="record.reviewer"
                  class="verified-by"
                  :class="{ 'waiting-by': record.status !== 'verified' }"
                  ><CircleCheck />
                  {{ record.status === "verified" ? "核验人" : "处理人" }} ·
                  {{ record.reviewer }}</span
                >
                <span
                  v-else-if="record.status === 'verified'"
                  class="verified-by"
                  ><CircleCheck /> 已核验</span
                >
                <span
                  v-else-if="record.status === 'self_attested'"
                  class="verified-by waiting-by"
                  ><User /> 学生自述</span
                >
                <span v-else class="verified-by waiting-by"
                  ><Clock /> 等待核验</span
                >
                <el-button link type="primary" @click="openEvidence(record)"
                  >证据详情 <ArrowRight
                /></el-button>
              </div>
            </article>
          </div>
          <el-empty v-else description="当前筛选下暂无成长证据" />
        </el-tab-pane>

        <el-tab-pane name="projects">
          <template #label
            ><span class="tab-label"
              ><Briefcase /> 项目作品
              <el-badge :value="projects.length" /></span
          ></template>
          <div class="section-heading project-heading">
            <div>
              <h3>项目与实践成果</h3>
              <p>包括课程实训、校园实践和学生与智能体协作完成的项目。</p>
            </div>
            <span class="submission-note">
              学生自述项目无需教师审核，独立展示并按本人授权使用
            </span>
          </div>
          <div class="filter-row">
            <el-radio-group v-model="projectFilter" size="default">
              <el-radio-button value="all"
                >全部 {{ projectCounts.all }}</el-radio-button
              >
              <el-radio-button value="verified"
                >已核验 {{ projectCounts.verified }}</el-radio-button
              >
              <el-radio-button value="self_attested"
                >学生自述 {{ projectCounts.selfAttested }}</el-radio-button
              >
              <el-radio-button value="review"
                >待核验 {{ projectCounts.review }}</el-radio-button
              >
              <el-radio-button value="draft"
                >草稿 {{ projectCounts.draft }}</el-radio-button
              >
              <el-radio-button value="returned"
                >退回 {{ projectCounts.returned }}</el-radio-button
              >
              <el-radio-button value="rejected"
                >未通过 {{ projectCounts.rejected }}</el-radio-button
              >
            </el-radio-group>
            <span class="filter-hint"
              ><CircleCheck />
              已核验或学生自述、且获学生授权的项目可用于简历</span
            >
          </div>
          <div class="project-grid">
            <article
              v-for="project in visibleProjects"
              :key="project.id"
              class="project-card"
            >
              <div
                class="project-cover"
                :class="
                  project.id === 'p2'
                    ? 'cover-workshop'
                    : project.status === 'review'
                      ? 'cover-design'
                      : 'cover-growth'
                "
              >
                <span class="cover-label"
                  ><MagicStick
                    v-if="project.category === '智能体协作项目'"
                  /><Briefcase v-else /> {{ project.category }}</span
                >
                <div class="cover-graphic"><span /><span /><span /></div>
                <span class="cover-date">{{ project.date }}</span>
              </div>
              <div class="project-body">
                <div class="project-title-line">
                  <h4>{{ project.title }}</h4>
                  <el-tag
                    :type="statusType(project.status)"
                    size="small"
                    effect="light"
                    >{{ statusLabel(project.status) }}</el-tag
                  >
                  <el-tag
                    :type="evidenceLevelType(project.evidenceLevel)"
                    size="small"
                    effect="plain"
                  >
                    {{
                      evidenceLevelText(
                        project.evidenceLevel,
                        project.evidenceLevelLabel,
                      )
                    }}
                  </el-tag>
                </div>
                <p class="project-summary">{{ project.summary }}</p>
                <div class="project-role">
                  <User /><span>{{ project.role }}</span>
                </div>
                <div class="project-skill-tags">
                  <el-tag
                    v-for="skill in project.skills"
                    :key="skill"
                    size="small"
                    effect="plain"
                    >{{ skill }}</el-tag
                  >
                </div>
                <div
                  v-if="project.category === '智能体协作项目'"
                  class="ai-usage"
                >
                  <MagicStick /><span>{{ project.aiUsage }}</span>
                </div>
                <div v-if="project.reviewFeedback" class="review-feedback">
                  <Warning /> {{ project.reviewFeedback }}
                </div>
                <div class="project-card-footer">
                  <span
                    v-if="project.reviewer"
                    class="verified-by"
                    :class="{ 'waiting-by': project.status !== 'verified' }"
                    ><CircleCheck />
                    {{ project.status === "verified" ? "核验人" : "处理人" }} ·
                    {{ project.reviewer }}</span
                  >
                  <span
                    v-else-if="project.status === 'verified'"
                    class="verified-by"
                    ><CircleCheck /> 已核验</span
                  >
                  <span
                    v-else-if="project.status === 'self_attested'"
                    class="verified-by waiting-by"
                    ><User /> 学生自述</span
                  >
                  <span
                    v-else
                    class="verified-by"
                    :class="{ 'waiting-by': project.status !== 'draft' }"
                    ><Clock />
                    {{
                      project.status === "review"
                        ? "等待指导教师核验"
                        : project.status === "returned"
                          ? "已退回补充"
                          : project.status === "rejected"
                            ? "未通过核验"
                            : "尚未提交核验"
                    }}</span
                  >
                  <el-button link type="primary" @click="openProject(project)"
                    >查看详情 <ArrowRight
                  /></el-button>
                </div>
              </div>
            </article>
          </div>
          <div v-if="!visibleProjects.length" class="empty-projects">
            <el-empty description="当前筛选下暂无项目" />
          </div>
        </el-tab-pane>

        <el-tab-pane name="resume">
          <template #label
            ><span class="tab-label"><Document /> 数字简历</span></template
          >
          <div class="resume-workspace">
            <section class="resume-controls">
              <div class="section-heading">
                <div>
                  <h3>学生已授权内容</h3>
                  <p>仅展示已核验且由学生本人授权用于简历的记录。</p>
                </div>
                <el-tag type="success" effect="light">
                  {{ selectedResumeEvidenceCount }} 项
                </el-tag>
              </div>
              <div class="resume-evidence-group">
                <h4>已授权项目</h4>
                <div class="resume-evidence-list">
                  <div
                    v-for="project in resumeProjects"
                    :key="project.id"
                    class="resume-evidence"
                  >
                    <div class="evidence-icon"><Briefcase /></div>
                    <div class="evidence-copy">
                      <strong>{{ project.title }}</strong>
                      <span>{{ project.category }} · {{ project.date }}</span>
                    </div>
                    <el-tag type="success" size="small" effect="plain"
                      >已授权</el-tag
                    >
                  </div>
                  <el-empty
                    v-if="!resumeProjects.length"
                    description="暂无已授权项目"
                    :image-size="48"
                  />
                </div>
              </div>
              <div class="resume-evidence-group">
                <h4>已授权成长证据</h4>
                <div class="resume-evidence-list">
                  <div
                    v-for="record in resumeEvidence"
                    :key="record.id"
                    class="resume-evidence"
                  >
                    <div class="evidence-icon"><Document /></div>
                    <div class="evidence-copy">
                      <strong>{{ record.title }}</strong>
                      <span
                        >{{ evidenceKindLabel(record.kind) }} ·
                        {{ record.date }}</span
                      >
                    </div>
                    <el-tag type="success" size="small" effect="plain"
                      >已授权</el-tag
                    >
                  </div>
                  <el-empty
                    v-if="!resumeEvidence.length"
                    description="暂无已授权成长证据"
                    :image-size="48"
                  />
                </div>
              </div>
              <div class="resume-privacy">
                <el-icon><CircleCheck /></el-icon
                ><span>学生可在小程序中查看、管理或撤销简历授权。</span>
              </div>
            </section>
            <section
              v-if="videoResume || videoResumeError"
              class="video-resume-preview"
            >
              <el-alert
                v-if="videoResumeError"
                type="error"
                :closable="false"
                :title="videoResumeError"
              />
              <template v-else-if="videoResume">
                <div class="preview-toolbar">
                  <div>
                    <strong>数字能力简历视频</strong>
                    <span>
                      {{ videoResume.destinationLabel }}
                      <template v-if="videoResume.targetPosition">
                        · {{ videoResume.targetPosition }}
                      </template>
                    </span>
                  </div>
                  <el-tag
                    :type="
                      videoResume.status === 'ready'
                        ? 'success'
                        : videoResume.status === 'failed'
                          ? 'danger'
                          : 'warning'
                    "
                    effect="light"
                  >
                    {{
                      videoResume.status === "ready"
                        ? "已生成"
                        : videoResume.status === "failed"
                          ? "生成失败"
                          : videoResume.status === "queued"
                            ? "排队中"
                            : "生成中"
                    }}
                  </el-tag>
                </div>
                <video
                  v-if="videoResume.status === 'ready' && videoResumeUrl"
                  class="video-resume-player"
                  :src="videoResumeUrl"
                  controls
                  playsinline
                />
                <el-alert
                  v-else-if="videoResume.status === 'failed'"
                  type="error"
                  :closable="false"
                  :title="
                    videoResume.error || '视频生成失败，请学生重新发起生成。'
                  "
                />
                <el-alert
                  v-else
                  type="info"
                  :closable="false"
                  :title="
                    videoResume.status === 'queued'
                      ? '学生已发起生成，任务正在排队。'
                      : `视频正在合成，约 ${Math.round(videoResume.durationSeconds / 60)} 分钟，页面会自动刷新状态。`
                  "
                />
              </template>
            </section>
            <section class="resume-preview-wrap">
              <div class="preview-toolbar">
                <div>
                  <strong>简历预览</strong>
                  <span>仅含学生已授权的核验记录</span>
                </div>
                <el-button link type="primary" @click="downloadResume"
                  ><Download /> 导出</el-button
                >
              </div>
              <div class="resume-paper">
                <div class="paper-topline" />
                <div class="paper-profile">
                  <el-avatar :size="54" class="paper-avatar">{{
                    student?.name?.slice(0, 1) || "学"
                  }}</el-avatar>
                  <div>
                    <h2>{{ student?.name || "学生" }}</h2>
                    <p>{{ student?.majorName || "专业信息暂缺" }}</p>
                    <span
                      >{{ student?.className || "" }} ·
                      {{ student?.studentNo || "" }}</span
                    >
                  </div>
                </div>
                <div class="paper-section">
                  <h3>教育经历</h3>
                  <div class="paper-row">
                    <div>
                      <strong>{{ student?.majorName || "专业信息暂缺" }}</strong
                      ><span>{{ student?.className || "" }} · 在校档案</span>
                    </div>
                    <small>学生信息</small>
                  </div>
                </div>
                <div class="paper-section">
                  <h3>
                    项目作品
                    <el-tag type="success" size="small" effect="plain"
                      >证据已核验</el-tag
                    >
                  </h3>
                  <div
                    v-for="project in resumeProjects"
                    :key="project.id"
                    class="paper-row paper-project"
                  >
                    <div>
                      <strong>{{ project.title }}</strong
                      ><span>{{ project.role }}</span>
                      <p>{{ project.result }}</p>
                      <div class="paper-sources">
                        <Link /> 可追溯：{{
                          project.evidence.slice(0, 2).join("、") ||
                          project.evidenceLinks[0] ||
                          "核验记录"
                        }}
                      </div>
                    </div>
                    <small>{{ project.date }}</small>
                  </div>
                </div>
                <div v-if="resumeEvidence.length" class="paper-section">
                  <h3>学习、证书与实践</h3>
                  <div
                    v-for="record in resumeEvidence"
                    :key="record.id"
                    class="paper-row paper-project"
                  >
                    <div>
                      <strong>{{ record.title }}</strong
                      ><span
                        >{{ evidenceKindLabel(record.kind) }} ·
                        {{ record.contribution }}</span
                      >
                      <p>{{ record.result }}</p>
                      <div class="paper-sources">
                        <Link /> 可追溯：{{ record.source }} ·
                        {{
                          record.evidence[0] ||
                          record.evidenceLinks[0] ||
                          "核验记录"
                        }}
                      </div>
                    </div>
                    <small>{{ record.date }}</small>
                  </div>
                </div>
                <div class="paper-footer">
                  <CircleCheck />
                  所有展示内容均关联到已核验且本人选择的成长证据
                </div>
              </div>
            </section>
          </div>
        </el-tab-pane>
      </el-tabs>
    </section>

    <div class="demo-footnote">
      <Warning />
      教师可在此查看成长记录、处理待核验项目；项目提交及简历授权由学生本人完成。
    </div>

    <el-dialog
      v-model="detailVisible"
      :title="selectedProject?.title || '项目详情'"
      width="min(760px, 94vw)"
      class="demo-dialog"
    >
      <template v-if="selectedProject">
        <div class="detail-badges">
          <el-tag :type="statusType(selectedProject.status)" effect="light">{{
            statusLabel(selectedProject.status)
          }}</el-tag
          ><el-tag effect="plain">{{ selectedProject.category }}</el-tag
          ><el-tag
            :type="evidenceLevelType(selectedProject.evidenceLevel)"
            effect="plain"
            >{{
              evidenceLevelText(
                selectedProject.evidenceLevel,
                selectedProject.evidenceLevelLabel,
              )
            }}</el-tag
          ><span>{{ selectedProject.date }}</span>
        </div>
        <p class="detail-summary">{{ selectedProject.summary }}</p>
        <div v-if="selectedProject.role" class="detail-block">
          <h4><User /> 我的个人贡献</h4>
          <p>{{ selectedProject.role }}</p>
        </div>
        <div v-if="selectedProject.participants.length" class="detail-block">
          <h4><User /> 参与者</h4>
          <p>{{ selectedProject.participants.join("、") }}</p>
        </div>
        <div v-if="selectedProject.capabilityTags.length" class="detail-block">
          <h4><MagicStick /> 能力标签</h4>
          <div class="project-skill-tags">
            <el-tag
              v-for="skill in selectedProject.capabilityTags"
              :key="skill"
              size="small"
              effect="plain"
              >{{ skill }}</el-tag
            >
          </div>
        </div>
        <div v-if="selectedProject.aiUsage" class="detail-block">
          <h4><MagicStick /> AI 协作说明</h4>
          <p>{{ selectedProject.aiUsage }}</p>
        </div>
        <div
          v-if="
            selectedProject.evidence.length ||
            selectedProject.evidenceLinks.length
          "
          class="detail-block"
        >
          <h4><Document /> 项目成果与证据</h4>
          <div class="detail-files">
            <span v-for="file in selectedProject.evidence" :key="file"
              ><Document /> {{ file }}</span
            >
            <a
              v-for="link in selectedProject.evidenceLinks"
              :key="link"
              :href="link"
              target="_blank"
              rel="noopener noreferrer"
              ><Link /> {{ link }}</a
            >
          </div>
        </div>
        <el-alert
          v-if="selectedProject.status === 'review'"
          type="warning"
          :closable="false"
          title="教师核验完成前，本项目不会进入正式简历。"
        />
        <el-alert
          v-else-if="
            selectedProject.status === 'returned' ||
            selectedProject.status === 'rejected'
          "
          :type="selectedProject.status === 'returned' ? 'warning' : 'error'"
          :closable="false"
          :title="`${statusLabel(selectedProject.status)}：${selectedProject.reviewFeedback || '请查看核验意见'}`"
        />
        <div
          v-else-if="
            selectedProject.status === 'verified' && selectedProject.reviewer
          "
          class="review-stamp"
        >
          <CircleCheck /> {{ selectedProject.reviewer }} 核验通过
        </div>
      </template>
      <template #footer
        ><el-button @click="detailVisible = false">关闭</el-button
        ><el-button
          v-if="selectedProject?.status === 'verified'"
          type="primary"
          @click="
            detailVisible = false;
            activeTab = 'resume';
          "
          >查看简历中的呈现</el-button
        ></template
      >
    </el-dialog>

    <el-dialog
      v-model="reviewDialogVisible"
      :title="selectedReviewItem?.title || '教师核验'"
      width="min(720px, 94vw)"
      class="demo-dialog"
      :close-on-click-modal="false"
    >
      <template v-if="selectedReviewItem">
        <div class="detail-badges">
          <el-tag type="warning" effect="light">待核验</el-tag>
          <el-tag effect="plain">{{ selectedReviewItem.category }}</el-tag>
          <el-tag
            :type="evidenceLevelType(selectedReviewItem.evidenceLevel)"
            effect="plain"
          >
            {{
              evidenceLevelText(
                selectedReviewItem.evidenceLevel,
                selectedReviewItem.evidenceLevelLabel,
              )
            }}
          </el-tag>
          <span>{{ selectedReviewItem.date }}</span>
        </div>
        <div v-if="selectedReviewItem.summary" class="detail-block">
          <h4><Document /> 成长内容与结果</h4>
          <p>{{ selectedReviewItem.summary }}</p>
        </div>
        <div v-if="selectedReviewItem.contribution" class="detail-block">
          <h4><User /> 学生本人贡献</h4>
          <p>{{ selectedReviewItem.contribution }}</p>
        </div>
        <div v-if="selectedReviewItem.participants.length" class="detail-block">
          <h4><User /> 参与者</h4>
          <p>{{ selectedReviewItem.participants.join("、") }}</p>
        </div>
        <div v-if="selectedReviewItem.result" class="detail-block">
          <h4><CircleCheck /> 成果</h4>
          <p>{{ selectedReviewItem.result }}</p>
        </div>
        <div
          v-if="selectedReviewItem.capabilityTags.length"
          class="detail-block"
        >
          <h4><MagicStick /> 能力标签</h4>
          <div class="project-skill-tags">
            <el-tag
              v-for="skill in selectedReviewItem.capabilityTags"
              :key="skill"
              size="small"
              effect="plain"
              >{{ skill }}</el-tag
            >
          </div>
        </div>
        <div v-if="selectedReviewItem.aiUsage" class="detail-block">
          <h4><MagicStick /> AI 协作说明</h4>
          <p>{{ selectedReviewItem.aiUsage }}</p>
        </div>
        <div
          v-if="
            selectedReviewItem.evidence.length ||
            selectedReviewItem.evidenceLinks.length
          "
          class="detail-block"
        >
          <h4><Link /> 关联佐证材料</h4>
          <div class="detail-files">
            <span v-for="file in selectedReviewItem.evidence" :key="file"
              ><Document /> {{ file }}</span
            >
            <a
              v-for="link in selectedReviewItem.evidenceLinks"
              :key="link"
              :href="link"
              target="_blank"
              rel="noopener noreferrer"
              ><Link /> {{ link }}</a
            >
          </div>
        </div>
        <el-alert
          class="review-alert"
          type="info"
          :closable="false"
          title="通过核验仅表示证据已核对；学生还需单独授权，记录才会出现在其简历中。"
        />
        <el-form label-position="top" class="review-form">
          <el-form-item label="处理意见（退回或未通过时必填）">
            <el-input
              v-model="reviewFeedback"
              type="textarea"
              :rows="3"
              maxlength="400"
              show-word-limit
              placeholder="说明核验依据，或指出需要补充、修正的内容"
            />
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <div class="dialog-actions">
          <el-button
            type="danger"
            plain
            :loading="reviewSubmitting"
            :disabled="reviewSubmitting"
            @click="submitReview('reject')"
            >不予通过</el-button
          >
          <el-button
            :loading="reviewSubmitting"
            :disabled="reviewSubmitting"
            @click="submitReview('return')"
            >退回补充</el-button
          >
          <el-button
            type="primary"
            :loading="reviewSubmitting"
            :disabled="reviewSubmitting"
            @click="submitReview('approve')"
            ><CircleCheck /> 通过核验</el-button
          >
        </div>
      </template>
    </el-dialog>

    <el-dialog
      v-model="evidenceDetailVisible"
      :title="selectedEvidence?.title || '成长证据详情'"
      width="min(720px, 94vw)"
      class="demo-dialog"
    >
      <template v-if="selectedEvidence">
        <div class="detail-badges">
          <el-tag effect="plain">{{
            evidenceKindLabel(selectedEvidence.kind)
          }}</el-tag>
          <el-tag :type="statusType(selectedEvidence.status)" effect="light">{{
            statusLabel(selectedEvidence.status)
          }}</el-tag>
          <el-tag
            :type="evidenceLevelType(selectedEvidence.evidenceLevel)"
            effect="plain"
          >
            {{
              evidenceLevelText(
                selectedEvidence.evidenceLevel,
                selectedEvidence.evidenceLevelLabel,
              )
            }}
          </el-tag>
          <span>{{ selectedEvidence.date }}</span>
        </div>
        <div class="detail-block">
          <h4><Collection /> 记录来源</h4>
          <p>{{ selectedEvidence.source }}</p>
        </div>
        <div
          v-if="selectedEvidence.summary || selectedEvidence.result"
          class="detail-block"
        >
          <h4><Document /> 成长内容与成果</h4>
          <p v-if="selectedEvidence.summary">{{ selectedEvidence.summary }}</p>
          <p v-if="selectedEvidence.result">{{ selectedEvidence.result }}</p>
        </div>
        <div v-if="selectedEvidence.contribution" class="detail-block">
          <h4><User /> 本人参与和贡献</h4>
          <p>{{ selectedEvidence.contribution }}</p>
        </div>
        <div v-if="selectedEvidence.participants.length" class="detail-block">
          <h4><User /> 参与者</h4>
          <p>{{ selectedEvidence.participants.join("、") }}</p>
        </div>
        <div v-if="selectedEvidence.capabilityTags.length" class="detail-block">
          <h4><MagicStick /> 能力标签</h4>
          <div class="project-skill-tags">
            <el-tag
              v-for="skill in selectedEvidence.capabilityTags"
              :key="skill"
              size="small"
              effect="plain"
              >{{ skill }}</el-tag
            >
          </div>
        </div>
        <div
          v-if="
            selectedEvidence.evidence.length ||
            selectedEvidence.evidenceLinks.length
          "
          class="detail-block"
        >
          <h4><Link /> 关联佐证材料</h4>
          <div class="detail-files">
            <span v-for="file in selectedEvidence.evidence" :key="file"
              ><Document /> {{ file }}</span
            >
            <a
              v-for="link in selectedEvidence.evidenceLinks"
              :key="link"
              :href="link"
              target="_blank"
              rel="noopener noreferrer"
              ><Link /> {{ link }}</a
            >
          </div>
        </div>
        <div v-if="selectedEvidence.skills.length" class="detail-block">
          <h4><MagicStick /> 能力线索</h4>
          <div class="project-skill-tags">
            <el-tag
              v-for="skill in selectedEvidence.skills"
              :key="skill"
              size="small"
              effect="plain"
              >{{ skill }}</el-tag
            >
          </div>
        </div>
        <el-alert
          v-if="
            selectedEvidence.status === 'returned' ||
            selectedEvidence.status === 'rejected'
          "
          :type="selectedEvidence.status === 'returned' ? 'warning' : 'error'"
          :closable="false"
          :title="`${statusLabel(selectedEvidence.status)}：${selectedEvidence.reviewFeedback || '请查看核验意见'}`"
        />
        <div
          v-else-if="
            selectedEvidence.status === 'verified' && selectedEvidence.reviewer
          "
          class="review-stamp"
        >
          <CircleCheck /> {{ selectedEvidence.reviewer }} 核验通过
          {{ selectedEvidence.reviewedAt || "" }}
        </div>
        <el-alert
          v-else-if="
            selectedEvidence.status === 'review' ||
            selectedEvidence.status === 'self'
          "
          type="warning"
          :closable="false"
          :title="
            selectedEvidence.status === 'self'
              ? '这是学生自述或反思线索，需进一步核实后才能作为正式简历证据。'
              : '记录尚未完成核验，当前不会进入正式简历。'
          "
        />
      </template>
      <template #footer>
        <el-button @click="evidenceDetailVisible = false">关闭</el-button>
        <el-button
          v-if="
            selectedEvidence?.status === 'verified' &&
            selectedEvidence.resumeEligible
          "
          type="primary"
          @click="
            evidenceDetailVisible = false;
            activeTab = 'resume';
          "
          >查看简历中的呈现</el-button
        >
      </template>
    </el-dialog>
  </div>
</template>

<style lang="scss" scoped>
.digital-resume-page {
  width: 100%;
  padding: 24px;
  margin: 0 auto;
  color: #1d3557;
  box-sizing: border-box;
}

.digital-resume-page :deep(svg) {
  display: inline-block;
  width: 1em;
  height: 1em;
  flex: none;
  vertical-align: middle;
}

.digital-resume-page :deep(.el-empty__image svg) {
  display: block;
  width: 100%;
  height: 100%;
}

.surface-card {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.demo-hero {
  position: relative;
  display: flex;
  min-height: 184px;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 28px 34px;
  margin-bottom: 14px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 82% 18%, rgb(142 204 255 / 28%), transparent 26%),
    linear-gradient(118deg, #163f72, #2468a8 62%, #4a91d2);
  border-radius: 16px;
  box-shadow: 0 14px 28px rgb(27 78 130 / 16%);
}

.hero-copy,
.hero-actions {
  position: relative;
  z-index: 1;
}

.hero-eyebrow {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #d3e8ff;
  font-size: 13px;
  letter-spacing: 0.6px;
}

.hero-eyebrow span {
  padding: 2px 7px;
  color: #fff;
  font-size: 10px;
  letter-spacing: 1px;
  background: rgb(255 255 255 / 18%);
  border: 1px solid rgb(255 255 255 / 25%);
  border-radius: 10px;
}

.demo-hero h1 {
  margin: 9px 0 5px;
  font-size: 29px;
  letter-spacing: 1px;
}

.demo-hero p {
  margin: 0;
  color: #e0edfa;
  font-size: 14px;
}

.hero-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 20px;
  color: #f0f7ff;
  font-size: 12px;
}

.hero-pills span,
.hero-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.hero-actions {
  flex-wrap: wrap;
  justify-content: flex-end;
}

.hero-actions :deep(.el-button) {
  min-height: 38px;
}

.hero-actions :deep(.el-button--default.is-plain) {
  color: #fff;
  background: rgb(255 255 255 / 10%);
  border-color: rgb(255 255 255 / 42%);
}

.demo-alert {
  margin-bottom: 16px;
  border-radius: 10px;
}

.student-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 20px 24px;
  margin-bottom: 16px;
}

.student-identity {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 16px;
}

.student-avatar,
.paper-avatar {
  flex: none;
  color: #fff;
  font-weight: 700;
  background: linear-gradient(135deg, #2468a8, #67a8d9);
}

.identity-copy {
  min-width: 0;
}

.identity-name {
  display: flex;
  align-items: center;
  gap: 8px;
}

.identity-name h2 {
  margin: 0 4px 0 0;
  font-size: 20px;
}

.identity-copy > p {
  margin: 6px 0 9px;
  color: #667b96;
  font-size: 13px;
}

.identity-copy > p span {
  margin-left: 12px;
  color: #91a0b2;
}

.identity-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 15px;
  color: #7e8ea3;
  font-size: 12px;
}

.identity-meta span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 18px;
}

.metric-card {
  position: relative;
  min-height: 134px;
  padding: 17px 19px;
  overflow: hidden;
}

.metric-card::after {
  position: absolute;
  right: -24px;
  bottom: -44px;
  width: 110px;
  height: 110px;
  content: "";
  background: var(--metric-tint);
  border-radius: 50%;
}

.metric-blue {
  --metric-tint: #edf6ff;
  --metric-color: #4386c5;
}
.metric-green {
  --metric-tint: #eef9f4;
  --metric-color: #4a9b78;
}
.metric-orange {
  --metric-tint: #fff6e9;
  --metric-color: #d29337;
}
.metric-purple {
  --metric-tint: #f4f0ff;
  --metric-color: #8266c4;
}

.metric-icon {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  color: var(--metric-color);
  background: var(--metric-tint);
  border-radius: 9px;
}

.metric-label {
  position: absolute;
  top: 22px;
  left: 60px;
  color: #7c8da3;
  font-size: 12px;
}

.metric-value {
  position: relative;
  z-index: 1;
  margin-top: 7px;
  color: #243f60;
  font-size: 27px;
  font-weight: 700;
  line-height: 1.15;
}

.metric-value small {
  margin-left: 4px;
  color: #8292a5;
  font-size: 12px;
  font-weight: 400;
}

.metric-foot {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 9px;
  color: #8998aa;
  font-size: 11px;
}

.dot {
  width: 6px;
  height: 6px;
  flex: none;
  border-radius: 50%;
}

.dot-blue {
  background: #4386c5;
}
.dot-green {
  background: #4a9b78;
}
.dot-orange {
  background: #d29337;
}
.dot-purple {
  background: #8266c4;
}

.main-panel {
  padding: 0 20px 22px;
}

.demo-tabs :deep(.el-tabs__header) {
  margin-bottom: 19px;
}

.demo-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background-color: #edf1f6;
}

.demo-tabs :deep(.el-tabs__item) {
  height: 54px;
  color: #71839b;
  font-size: 14px;
}

.demo-tabs :deep(.el-tabs__item.is-active) {
  color: #2468a8;
  font-weight: 600;
}

.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
}

.overview-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}

.overview-main {
  min-width: 0;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.section-heading h3 {
  margin: 0;
  color: #253f60;
  font-size: 17px;
}

.section-heading p {
  margin: 5px 0 0;
  color: #8594a8;
  font-size: 12px;
  line-height: 1.6;
}

.compact-heading {
  margin-bottom: 12px;
}

.compact-heading h3 {
  font-size: 14px;
}

.compact-heading p {
  font-size: 10px;
}

.growth-timeline {
  padding: 0 4px;
}

.timeline-entry {
  display: grid;
  grid-template-columns: 30px minmax(0, 1fr);
  gap: 9px;
}

.timeline-rail {
  position: relative;
  display: flex;
  justify-content: center;
}

.timeline-rail::after {
  position: absolute;
  top: 27px;
  bottom: -1px;
  width: 1px;
  content: "";
  background: #e1eaf2;
}

.timeline-entry:last-child .timeline-rail::after {
  display: none;
}

.timeline-node {
  position: relative;
  z-index: 1;
  display: grid;
  width: 22px;
  height: 22px;
  margin-top: 3px;
  place-items: center;
  border-radius: 50%;
}

.verified-node {
  color: #fff;
  background: #55a17e;
}

.pending-node {
  color: #bf8429;
  background: #fff1d8;
}

.self-node {
  color: #7866a7;
  background: #f0ecfa;
}

.returned-node {
  color: #a76f35;
  background: #fff1df;
}

.timeline-content {
  min-width: 0;
  padding: 0 0 20px 7px;
}

.entry-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
  margin-bottom: 7px;
}

.entry-top time {
  margin-right: 2px;
  color: #8998aa;
  font-size: 12px;
}

.entry-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0;
  color: #2d4d70;
  font-size: 14px;
  font-weight: 650;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.entry-title:hover {
  color: #2468a8;
}

.timeline-content > p {
  margin: 6px 0 9px;
  color: #71839a;
  font-size: 12px;
  line-height: 1.7;
}

.entry-evidence {
  display: flex;
  flex-wrap: wrap;
  gap: 13px;
  color: #8292a5;
  font-size: 11px;
}

.entry-evidence span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.view-all-button {
  margin-left: 38px;
}

.project-heading {
  margin: 3px 0 14px;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 0 16px;
  margin-bottom: 16px;
  border-top: 1px solid #f0f3f7;
  border-bottom: 1px solid #f0f3f7;
}

.filter-hint {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #8494a8;
  font-size: 11px;
}

.filter-hint .el-icon {
  color: #4e9a77;
}

.evidence-source-alert {
  margin: 4px 0 14px;
}

.evidence-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 0 15px;
  margin-bottom: 15px;
  border-bottom: 1px solid #f0f3f7;
}

.evidence-filters .el-radio-group {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.evidence-status-filter {
  width: 150px;
}

.evidence-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}

.review-queue {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-top: 16px;
}

.review-card {
  min-width: 0;
  padding: 16px;
  background: #fff;
  border: 1px solid #e7edf4;
  border-radius: 12px;
}

.review-card-heading,
.review-card-heading > div,
.review-card-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.review-card-heading time {
  margin-left: 8px;
  color: #91a0b1;
  font-size: 10px;
}

.review-card h4 {
  margin: 13px 0 7px;
  color: #385676;
  font-size: 13px;
}

.review-card > p {
  margin: 0;
  color: #71839a;
  font-size: 11px;
  line-height: 1.7;
}

.review-contribution,
.review-ai-usage,
.review-feedback {
  display: flex;
  gap: 7px;
  padding: 9px;
  margin-top: 10px;
  color: #71839a;
  font-size: 10px;
  line-height: 1.6;
  background: #f8fafc;
  border-radius: 7px;
}

.review-contribution strong {
  flex: none;
  color: #5a7390;
}

.review-ai-usage {
  color: #78689e;
  background: #f7f4fd;
}

.review-feedback {
  color: #9a6b30;
  background: #fff8eb;
  border: 1px solid #f4e8d2;
}

.review-card-actions {
  padding-top: 10px;
  margin-top: 10px;
  border-top: 1px solid #f0f3f7;
}

.review-card-actions > span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #9a8b72;
  font-size: 10px;
}

.audit-panel {
  padding-top: 20px;
  margin-top: 24px;
  border-top: 1px solid #edf1f5;
}

.audit-list {
  display: flex;
  flex-direction: column;
}

.audit-entry {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid #f0f3f7;
}

.audit-marker {
  display: grid;
  width: 28px;
  height: 28px;
  flex: none;
  place-items: center;
  color: #5e8fb9;
  background: #eef5fb;
  border-radius: 50%;
}

.audit-entry-copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 3px;
}

.audit-entry-copy strong {
  color: #526b87;
  font-size: 11px;
}

.audit-entry-copy span,
.audit-entry-meta {
  color: #98a5b5;
  font-size: 10px;
}

.audit-entry-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 3px;
}

.evidence-card {
  min-width: 0;
  padding: 16px;
  background: #fff;
  border: 1px solid #e7edf4;
  border-radius: 12px;
  transition:
    box-shadow 0.18s,
    transform 0.18s;
}

.evidence-card:hover {
  box-shadow: 0 8px 20px rgb(43 75 110 / 8%);
  transform: translateY(-2px);
}

.evidence-card-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.evidence-kind-icon {
  display: grid;
  width: 36px;
  height: 36px;
  flex: none;
  place-items: center;
  color: #4d83b6;
  background: #edf5fd;
  border-radius: 9px;
}

.evidence-title-copy {
  min-width: 0;
  flex: 1;
}

.evidence-title-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.evidence-title-copy h4 {
  margin: 7px 0 4px;
  color: #385676;
  font-size: 13px;
  line-height: 1.5;
}

.evidence-title-copy > span {
  color: #91a0b1;
  font-size: 10px;
}

.evidence-summary {
  margin: 13px 0 9px;
  color: #71839a;
  font-size: 11px;
  line-height: 1.7;
}

.evidence-contribution {
  display: flex;
  gap: 7px;
  padding: 8px 9px;
  color: #71839a;
  font-size: 10px;
  line-height: 1.6;
  background: #f8fafc;
  border-radius: 7px;
}

.evidence-contribution strong {
  flex: none;
  color: #5a7390;
}

.evidence-files {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.evidence-file-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 100%;
  padding: 5px 7px;
  overflow: hidden;
  color: #71839a;
  font-size: 9px;
  text-overflow: ellipsis;
  white-space: nowrap;
  background: #f5f8fb;
  border: 1px solid #e8eef4;
  border-radius: 5px;
}

.evidence-card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 9px;
  margin-top: 10px;
  border-top: 1px solid #f0f3f7;
}

.project-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.project-card {
  min-width: 0;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e7edf4;
  border-radius: 12px;
  transition:
    box-shadow 0.18s,
    transform 0.18s;
}

.project-card:hover {
  box-shadow: 0 10px 24px rgb(38 75 118 / 10%);
  transform: translateY(-2px);
}

.project-cover {
  position: relative;
  display: flex;
  height: 128px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 13px 15px;
  overflow: hidden;
  color: #fff;
}

.cover-growth {
  background: linear-gradient(125deg, #356c9d, #72a8c9);
}

.cover-workshop {
  background: linear-gradient(125deg, #4f796c, #9fb88c);
}

.cover-design {
  background: linear-gradient(125deg, #7a68a7, #b798bd);
}

.cover-label,
.cover-date {
  position: relative;
  z-index: 1;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 8px;
  font-size: 10px;
  background: rgb(255 255 255 / 18%);
  border: 1px solid rgb(255 255 255 / 24%);
  border-radius: 6px;
  backdrop-filter: blur(4px);
}

.cover-date {
  background: rgb(0 0 0 / 12%);
  border-color: transparent;
}

.cover-graphic {
  position: absolute;
  right: 20%;
  bottom: -13px;
  display: flex;
  align-items: flex-end;
  gap: 8px;
  height: 85px;
  transform: rotate(-12deg);
}

.cover-graphic span {
  width: 30px;
  height: 65px;
  background: rgb(255 255 255 / 16%);
  border: 1px solid rgb(255 255 255 / 22%);
  border-radius: 7px 7px 2px 2px;
}

.cover-graphic span:nth-child(2) {
  height: 82px;
}

.cover-graphic span:nth-child(3) {
  height: 48px;
}

.project-body {
  padding: 14px 15px 11px;
}

.project-title-line {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.project-title-line h4 {
  margin: 0;
  color: #2d496a;
  font-size: 14px;
  line-height: 1.55;
}

.project-summary {
  min-height: 40px;
  margin: 8px 0;
  color: #8090a4;
  font-size: 11px;
  line-height: 1.7;
}

.project-role {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 8px 9px;
  color: #5e7793;
  font-size: 11px;
  line-height: 1.6;
  background: #f7f9fc;
  border-radius: 7px;
}

.project-role .el-icon {
  flex: none;
  margin-top: 2px;
  color: #5d8dbb;
}

.project-skill-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin: 9px 0;
}

.ai-usage {
  display: flex;
  gap: 6px;
  padding: 8px 9px;
  color: #78689e;
  font-size: 10px;
  line-height: 1.65;
  background: #f7f4fd;
  border: 1px solid #eee8f8;
  border-radius: 7px;
}

.ai-usage .el-icon {
  flex: none;
  margin-top: 2px;
}

.project-card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 9px;
  margin-top: 9px;
  border-top: 1px solid #f0f3f7;
}

.verified-by {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #4d9675;
  font-size: 10px;
}

.waiting-by {
  color: #c28b39;
}

.empty-projects {
  padding: 25px 0;
}

.resume-workspace {
  display: grid;
  grid-template-columns: minmax(280px, 0.85fr) minmax(0, 1.15fr);
  gap: 22px;
  align-items: start;
}

.resume-controls {
  padding: 18px;
  background: #fbfcfe;
  border: 1px solid #eaf0f6;
  border-radius: 12px;
}

.resume-controls > .section-heading {
  align-items: flex-start;
}

.resume-controls > .section-heading h3 {
  font-size: 16px;
}

.resume-controls > .section-heading .el-tag {
  flex: none;
}

.resume-evidence-list {
  display: flex;
  width: 100%;
  flex-direction: column;
  gap: 8px;
}

.resume-evidence {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 9px;
  background: #fff;
  border: 1px solid #e8edf4;
  border-radius: 8px;
}

.resume-evidence-group h4 {
  margin: 0 0 8px;
  color: #526b85;
  font-size: 12px;
}

.resume-evidence-group + .resume-evidence-group {
  margin-top: 16px;
}

.evidence-icon {
  display: grid;
  width: 30px;
  height: 30px;
  flex: none;
  place-items: center;
  color: #4d83b6;
  background: #edf5fd;
  border-radius: 8px;
}

.evidence-copy {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 3px;
}

.evidence-copy strong {
  overflow: hidden;
  color: #435d7c;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.evidence-copy span {
  color: #98a5b5;
  font-size: 10px;
}

.resume-privacy {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  padding-top: 13px;
  margin-top: 15px;
  color: #7c927e;
  font-size: 11px;
  line-height: 1.6;
  border-top: 1px solid #edf1f5;
}

.resume-privacy .el-icon {
  flex: none;
  margin-top: 2px;
  color: #50a078;
}

.resume-preview-wrap {
  overflow: hidden;
  background: #f3f6fa;
  border: 1px solid #e5ebf2;
  border-radius: 12px;
}

.video-resume-preview {
  display: grid;
  gap: 12px;
  padding: 14px;
  margin-bottom: 16px;
  background: #fff;
  border: 1px solid #e5ebf2;
  border-radius: 12px;
}

.video-resume-preview .preview-toolbar {
  padding: 0 0 10px;
  border-bottom: 1px solid #e8edf3;
}

.video-resume-player {
  display: block;
  width: 100%;
  max-height: 480px;
  background: #101820;
  border-radius: 8px;
}

.preview-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  background: #fff;
  border-bottom: 1px solid #e8edf3;
}

.preview-toolbar > div {
  display: flex;
  align-items: center;
  gap: 10px;
}

.preview-toolbar strong {
  color: #455e7a;
  font-size: 12px;
}

.preview-toolbar span {
  color: #98a5b5;
  font-size: 10px;
}

.resume-paper {
  max-width: 540px;
  min-height: 520px;
  padding: 26px 30px;
  margin: 16px auto;
  color: #263c55;
  background: #fff;
  box-shadow: 0 5px 18px rgb(37 61 88 / 10%);
}

.paper-topline {
  height: 3px;
  margin-bottom: 21px;
  background: #2b679b;
}

.paper-profile {
  display: flex;
  align-items: center;
  gap: 13px;
  padding-bottom: 16px;
  border-bottom: 1px solid #dfe7ef;
}

.paper-profile h2 {
  margin: 0 0 4px;
  color: #18395d;
  font-size: 21px;
}

.paper-profile p,
.paper-profile span {
  margin: 0;
  color: #708197;
  font-size: 10px;
  line-height: 1.6;
}

.paper-section {
  margin-top: 19px;
}

.paper-section h3 {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-bottom: 6px;
  margin: 0 0 7px;
  color: #28618f;
  font-size: 12px;
  border-bottom: 1px solid #e3eaf1;
}

.paper-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 7px 0;
}

.paper-row > div {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
}

.paper-row strong {
  color: #334d69;
  font-size: 11px;
}

.paper-row span,
.paper-row p,
.paper-row small {
  margin: 0;
  color: #77889c;
  font-size: 9px;
  line-height: 1.6;
}

.paper-row small {
  flex: none;
}

.paper-project {
  border-bottom: 1px dashed #e6ebf0;
}

.paper-sources {
  display: flex;
  align-items: center;
  gap: 4px;
  color: #559174;
  font-size: 9px;
}

.paper-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.paper-tags span {
  padding: 4px 7px;
  color: #57728f;
  font-size: 9px;
  background: #f2f6fa;
  border-radius: 4px;
}

.paper-footer {
  display: flex;
  align-items: center;
  gap: 5px;
  padding-top: 12px;
  margin-top: 18px;
  color: #77927f;
  font-size: 9px;
  border-top: 1px solid #e8edf2;
}

.demo-footnote {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 12px 4px 0;
  color: #93a0af;
  font-size: 11px;
}

.detail-badges {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.detail-badges > span:last-child {
  margin-left: auto;
  color: #8a99aa;
  font-size: 12px;
}

.detail-summary {
  margin: 0 0 17px;
  color: #60758e;
  font-size: 13px;
  line-height: 1.8;
}

.detail-block {
  padding: 13px 0;
  border-top: 1px solid #edf1f5;
}

.detail-block h4 {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 7px;
  color: #425d7b;
  font-size: 13px;
}

.detail-block h4 .el-icon {
  color: #4e83b5;
}

.detail-block p {
  margin: 0;
  color: #71839a;
  font-size: 12px;
  line-height: 1.8;
}

.detail-files {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.detail-files span,
.detail-files a {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 7px 9px;
  color: #5f7893;
  font-size: 11px;
  background: #f5f8fb;
  border: 1px solid #e8eef4;
  border-radius: 6px;
  text-decoration: none;
  overflow-wrap: anywhere;
}

.review-stamp {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px;
  color: #4d9675;
  font-size: 12px;
  background: #f0f8f3;
  border-radius: 7px;
}

.review-alert {
  margin: 4px 0;
}

.review-form {
  margin-top: 13px;
}

.review-form :deep(.el-form-item) {
  margin-bottom: 15px;
}

.review-form :deep(.el-form-item__label) {
  padding-bottom: 4px;
  color: #5a7089;
  font-size: 12px;
  font-weight: 600;
}

.dialog-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 1100px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .digital-resume-page {
    padding: 14px;
  }

  .demo-hero,
  .student-card {
    align-items: flex-start;
    flex-direction: column;
    padding: 22px;
  }

  .hero-actions {
    justify-content: flex-start;
  }

  .hero-pills {
    gap: 9px 14px;
  }

  .student-card {
    gap: 17px;
  }

  .student-identity {
    align-items: flex-start;
  }

  .identity-name {
    flex-wrap: wrap;
  }

  .identity-meta {
    gap: 8px 12px;
  }

  .main-panel {
    padding: 0 13px 16px;
  }

  .resume-workspace {
    grid-template-columns: 1fr;
  }

  .project-grid {
    grid-template-columns: 1fr;
  }

  .evidence-grid,
  .review-queue {
    grid-template-columns: 1fr;
  }

  .project-heading {
    align-items: flex-start;
    flex-direction: column;
  }

  .filter-row {
    align-items: flex-start;
    flex-direction: column;
  }

  .evidence-filters {
    align-items: flex-start;
    flex-direction: column;
  }

  .evidence-status-filter {
    width: 100%;
  }

  .audit-entry {
    align-items: flex-start;
  }

  .audit-entry-meta {
    align-items: flex-start;
  }
}

@media (max-width: 520px) {
  .metric-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 9px;
  }

  .metric-card {
    min-height: 126px;
    padding: 13px;
  }

  .metric-label {
    top: 19px;
    left: 52px;
    font-size: 10px;
  }

  .section-heading {
    align-items: flex-start;
  }

  .identity-copy > p span {
    display: block;
    margin: 4px 0 0;
  }

  .resume-paper {
    padding: 20px 17px;
  }

  .paper-row {
    flex-direction: column;
    gap: 3px;
  }
}
</style>
