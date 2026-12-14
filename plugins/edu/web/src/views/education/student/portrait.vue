<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  Calendar,
  CircleCheck,
  Clock,
  Document,
  Medal,
  OfficeBuilding,
  Reading,
  User,
  Wallet,
  Warning,
} from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import {
  downloadStudentResume,
  editStudentPortrait,
  generateStudentPortrait,
  getLatestStudentPortrait,
  getStudentProfile,
} from "@plugins/edu/web/src/api/education";
import KnowledgeMarkdownEditor from "@/components/KnowledgeMarkdownEditor/index.vue";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { enrollmentStatusTagType } from "@plugins/edu/web/src/views/admissions/shared/utils/enrollmentStatus";
import ChartBox from "./ChartBox.vue";
import StudentPortraitVersions from "./StudentPortraitVersions.vue";

defineOptions({ name: "EduStudentPortrait" });

const route = useRoute();
const router = useRouter();

function goBackToList() {
  return router.push(String(route.meta.activePath || "/students/list"));
}
function openDigitalResume() {
  return router.push(
    `/students/list/digital-resume-demo/${encodeURIComponent(studentId.value)}`,
  );
}
const loading = ref(false);
const generating = ref(false);
const resumeLoading = ref(false);
const editing = ref(false);
const saving = ref(false);
const editText = ref("");
const editError = ref("");
const editablePortrait = ref<{ id: string; text: string }>();
const editBase = ref<{ id: string; text: string }>();
const versionsDialog = ref<InstanceType<typeof StudentPortraitVersions>>();
const loadError = ref("");
const snapshotError = ref("");
const canGenerate = computed(() => hasPerms("student:update"));
const data = ref<any>({});
const studentId = computed(() => String(route.params.id || ""));
const scopeStale = ref(false);
const LATEST_SCORE_COUNT = 6;

const initials = computed(() =>
  (data.value.studentName || data.value.student?.student_name || "?").slice(
    0,
    1,
  ),
);

const metrics = computed(() => data.value.metrics || {});
const campusRecords = computed(() => data.value.campusRecords || {});
const disciplines = computed(() => campusRecords.value.disciplines || []);
const honors = computed(() => campusRecords.value.honors || []);
const classPositions = computed(() => campusRecords.value.classPositions || []);
const dormChecks = computed(() => campusRecords.value.dormChecks || []);
const departmentPositions = computed(
  () => campusRecords.value.departmentPositions || [],
);

function currentRole(
  list: { title?: string; org?: string; status?: string }[],
) {
  const active = list.find((item) => item.status === "在任");
  if (active) return [active.title, active.org].filter(Boolean).join(" · ");
  const latest = list[0];
  if (!latest) return "无";
  return `${latest.title || "-"}${latest.status ? `（${latest.status}）` : ""}`;
}

const currentClassRole = computed(() => currentRole(classPositions.value));
const currentDeptRole = computed(() => currentRole(departmentPositions.value));

function positionPeriod(item: { start?: string; end?: string }) {
  if (!item.start) return "-";
  return item.end ? `${item.start} 至 ${item.end}` : `${item.start} 至今`;
}

function conductTag(status: string) {
  if (["在任", "市级", "院级"].includes(status)) return "success";
  if (["已处理", "校级", "警告"].includes(status)) return "warning";
  if (["生效中", "记过", "通报批评"].includes(status)) return "danger";
  return "info";
}

const barOption = computed(() => {
  const rows = (data.value.courseScores || []).filter(
    (r: any) => Number.isFinite(r.value),
  );
  return {
    tooltip: { trigger: "axis" },
    grid: { left: 90, right: 24, top: 16, bottom: 24 },
    xAxis: { type: "value", max: Math.max(100, ...rows.map((r: any) => r.fullScore)), name: "分数" },
    yAxis: { type: "category", data: rows.map((r: any) => r.name) },
    series: [
      {
        type: "bar",
        data: rows.map((r: any) => ({
          value: r.value,
          itemStyle: { color: r.value < r.fullScore * 0.6 ? "#c03636" : "#2468a8" },
          label: r.value === 0 ? { show: true, position: "right", color: "#c03636" } : undefined,
        })),
        barWidth: 16,
      },
    ],
  };
});

function milestoneType(status: string) {
  if (["是", "有效"].includes(status)) return "success";
  if (["培训中", "实习中", "意向"].includes(status)) return "warning";
  if (status === "否") return "danger";
  return "info";
}

function numberScore(value: unknown) {
  if (value == null || String(value).trim() === "") return null;
  const score = Number(value);
  return Number.isFinite(score) ? score : null;
}

function formatMoney(value: unknown) {
  return Number(value || 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatFeeDate(value: unknown) {
  if (!value) return "";
  const text = String(value);
  return text.length >= 10 ? text.slice(0, 10) : text;
}

function portraitFromProfile(payload: Record<string, any>) {
  const student = payload.student || {};
  const guardians = payload.guardians || [];
  const grades = payload.grades || [];
  const latestGrades = grades.slice(0, LATEST_SCORE_COUNT);
  const attendance = payload.attendance || [];
  const certificates = payload.certificates || [];
  const skills = payload.skills || [];
  const employment = payload.employment || [];
  const leaves = payload.leaves || [];
  const scores = latestGrades
    .map((row: Record<string, any>) => ({
      name: row.course || "课程",
      value: numberScore(row.total_score),
      fullScore: numberScore(row.maximum_score) || 100,
      exam: row.assessment_group || "",
    }))
    .filter((row: { value: number | null }) => row.value != null);
  const present = attendance.filter(
    (row: Record<string, any>) => row.status === "出勤",
  ).length;
  const guardianText = guardians
    .map(
      (row: Record<string, any>) =>
        `${row.guardian_name || row.full_name || "监护人"}${row.relation ? `（${row.relation}）` : ""}`,
    )
    .join("、");
  const latestJob = employment[0];
  const records = [
    ...certificates.map((row: Record<string, any>) => ({
      title: row.title,
      category: row.category || "证书",
      date: row.issue_date,
      result: row.status || row.level || "",
      note: row.issuer || row.certificate_no || "",
    })),
    ...skills.map((row: Record<string, any>) => ({
      title: row.title,
      category: "技能",
      date: row.assessment_date,
      result: row.level || "",
      note: row.note || row.assessor || "",
    })),
  ];
  const activities = [
    ...(payload.recent_interviews || []).map(
      (row: { id: string; date: string; title: string }) => ({
        id: row.id,
        date: row.date,
        type: "访谈",
        title: row.title,
        detail: "班务日志",
      }),
    ),
    ...certificates.map((row: Record<string, any>) => ({
      date: row.issue_date,
      type: "证书",
      title: row.title,
      detail: [row.issuer, row.level].filter(Boolean).join(" · "),
    })),
    ...latestGrades.map((row: Record<string, any>) => ({
      date: "",
      type: "学业",
      title: `${row.course || "课程"} ${row.total_score ?? "-"}`,
      detail: row.assessment_group || "",
    })),
    ...attendance
      .filter((row: Record<string, any>) => row.status && row.status !== "出勤")
      .map((row: Record<string, any>) => ({
        date: row.date,
        type: "考勤",
        title: `${row.student_group || "班级"} ${row.status}`,
        detail: row.remark || "",
      })),
    ...leaves.map((row: Record<string, any>) => ({
      date: row.from_date,
      type: "请假",
      title: row.reason || "请假",
      detail: [row.status, row.to_date].filter(Boolean).join(" · "),
    })),
    ...employment.map((row: Record<string, any>) => ({
      date: row.start_date,
      type: "就业",
      title: [row.company, row.position].filter(Boolean).join(" · "),
      detail: row.status || row.note || "",
    })),
  ]
    .filter((item) => item.title)
    .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
  const canViewFees = Boolean(payload.capabilities?.fees);
  const spendings = canViewFees
    ? (payload.fees || [])
        .map((row: Record<string, any>) => {
          const outstanding = Number(row.outstanding_amount || 0);
          const paid = outstanding <= 0;
          const total = Number(row.grand_total || 0);
          const received = Number(row.paid_amount || 0);
          return {
            id: row.id || row.name,
            date: formatFeeDate(row.bill_date),
            type: row.item_name || "学费",
            title: `${formatMoney(total)} · ${
              paid ? "已缴清" : `欠费 ${formatMoney(outstanding)}`
            }`,
            detail: [
              row.period_label,
              row.bill_no,
              `实收 ${formatMoney(received)}`,
            ]
              .filter(Boolean)
              .join(" · "),
            status: paid ? "已缴" : "未缴",
          };
        })
        .filter((item: { title?: string }) => item.title)
        .sort((a: { date?: string }, b: { date?: string }) =>
          String(b.date || "").localeCompare(String(a.date || "")),
        )
    : [];
  const passed =
    scores.length > 0 &&
    scores.every((row: { value: number; fullScore: number }) => row.value >= row.fullScore * 0.6);
  return {
    ready: true,
    studentName: student.student_name || student.full_name || "学生",
    avatarUrl: student.avatar_url || undefined,
    student: {
      name: student.student_no || "-",
      enrollment_status: student.enrollment_status,
      joining_date: student.joining_date,
      student_mobile_number: student.student_mobile_number,
    },
    enrollment: {
      program: student.major_name,
      student_batch_name: student.cohort ? `${student.cohort}级` : "",
      academic_term: "",
    },
    studentGroup: student.class_name || student.student_group_name,
    advisor: student.head_teacher_name,
    generatedAt: "",
    achieved: [],
    nextPlans: [],
    basics: [
      ["专业", student.major_name || "-"],
      ["班级", student.class_name || student.student_group_name || "-"],
      ["届", student.cohort ? `${student.cohort}级` : "-"],
      ["入学日期", student.joining_date || "-"],
      ["监护人", guardianText || "-"],
      ["联系电话", student.student_mobile_number || "-"],
    ],
    metrics: {
      attendanceRate: attendance.length
        ? Math.round((present / attendance.length) * 100)
        : null,
      avgScore: scores.length
        ? Math.round(
            scores.reduce(
              (sum: number, row: { value: number }) => sum + row.value,
              0,
            ) / scores.length,
          )
        : null,
      certificateCount: certificates.length + skills.length,
      employmentStatus: latestJob?.status || "未登记",
    },
    courseScores: scores,
    gradeTotal: grades.length,
    guardianText,
    records,
    activities,
    spendings,
    canViewFees,
    milestones: [
      {
        name: "最近成绩均已及格",
        status: scores.length ? (passed ? "是" : "否") : "未录入",
      },
    ],
    campusRecords: campusRecordsFromProfile(payload),
  };
}

function postRecord(row: Record<string, any>) {
  const today = new Date().toISOString().slice(0, 10);
  const end = row.valid_to || "";
  return {
    title: row.title,
    org: row.org_name || "",
    start: row.valid_from,
    end,
    status: !end || end > today ? "在任" : "已卸任",
    note: row.note || "",
  };
}

function campusRecordsFromProfile(payload: Record<string, any>) {
  const posts = payload.posts || [];
  return {
    disciplines: payload.disciplines || [],
    honors: (payload.honors || []).map((row: Record<string, any>) => ({
      title: row.title,
      level: row.honor_level || "",
      date: row.awarded_date,
      issuer: row.issuer || "",
      note: row.note || "",
    })),
    classPositions: posts
      .filter((row: Record<string, any>) => row.post_kind === "class")
      .map(postRecord),
    departmentPositions: posts
      .filter((row: Record<string, any>) => row.post_kind === "department")
      .map(postRecord),
    dormChecks: payload.dormChecks || [],
  };
}

function applySnapshot(
  view: Record<string, any>,
  snapshot: Record<string, any>,
) {
  if (snapshot.changed_interview_count !== undefined)
    view.changedInterviews = snapshot.changed_interview_count;
  editablePortrait.value = {
    id: snapshot.id,
    text: snapshot.editable_text ?? snapshot.plain_text,
  };
  const texts = (kind: string) =>
    (snapshot.items || [])
      .filter((row: { item_kind_key: string }) => row.item_kind_key === kind)
      .sort(
        (a: { sort_no: number }, b: { sort_no: number }) =>
          a.sort_no - b.sort_no,
      )
      .map((row: { content: string }) => row.content);
  view.generatedAt = snapshot.generated_at
    ? new Date(snapshot.generated_at).toLocaleString("zh-CN", { hour12: false })
    : "";
  view.achieved = texts("strength");
  view.nextPlans = texts("task");
}

let loadRequest = 0;
async function load() {
  const id = studentId.value;
  if (!id) return;
  const request = ++loadRequest;
  loading.value = true;
  loadError.value = "";
  snapshotError.value = "";
  editablePortrait.value = undefined;
  data.value = {};
  try {
    const { data: payload } = await getStudentProfile(id, true, true);
    if (request !== loadRequest || id !== studentId.value) return;
    const view = portraitFromProfile(payload || {});
    try {
      const portrait = await getLatestStudentPortrait(id);
      scopeStale.value = Boolean(portrait.data?.requires_regeneration);
      if (request !== loadRequest || id !== studentId.value) return;
      if (portrait.data) applySnapshot(view, portrait.data);
    } catch (error) {
      if (request !== loadRequest || id !== studentId.value) return;
      snapshotError.value = getHttpErrorMessage(error, "画像读取失败");
    }
    data.value = view;
  } catch (error) {
    if (request === loadRequest && id === studentId.value)
      loadError.value = getHttpErrorMessage(error, "学生档案加载失败");
  } finally {
    if (request === loadRequest) loading.value = false;
  }
}

let generationRequest = 0;
async function generate() {
  if (!studentId.value || !data.value.ready) return;
  const sourceId = studentId.value,
    request = ++generationRequest;
  generating.value = true;
  try {
    const { data: snapshot } = await generateStudentPortrait(sourceId);
    if (request !== generationRequest || sourceId !== studentId.value) return;
    snapshotError.value = "";
    data.value.changedInterviews = 0;
    applySnapshot(data.value, snapshot);
    await versionsDialog.value?.open(snapshot);
    ElMessage.success("画像已更新，版本已保存");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "画像生成失败"));
  } finally {
    if (request === generationRequest) generating.value = false;
  }
}

/** 按档案导出简历：打开预览并自动调起打印（可选另存 PDF）。 */
async function openResume() {
  if (!studentId.value || resumeLoading.value || !hasPerms("student:list")) return;
  resumeLoading.value = true;
  try {
    const blob = await downloadStudentResume(studentId.value);
    const html = await blob.text();
    const printHook =
      "<scr" +
      "ipt>window.addEventListener('load',function(){window.focus();window.print();});</scr" +
      "ipt>";
    const printable = html.includes("</body>")
      ? html.replace("</body>", `${printHook}</body>`)
      : `${html}${printHook}`;
    const url = URL.createObjectURL(
      new Blob([printable], { type: "text/html;charset=utf-8" })
    );
    const opened = window.open(url, "_blank");
    if (!opened) {
      const link = document.createElement("a");
      link.href = url;
      link.download = `${data.value.studentName || "学生"}-简历.html`;
      link.click();
      ElMessage.warning("浏览器拦截了新窗口，已改为下载 HTML；打开后可自行打印");
    }
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "简历导出失败"));
  } finally {
    resumeLoading.value = false;
  }
}

function openEditor() {
  if (!editablePortrait.value) return;
  editBase.value = editablePortrait.value;
  editText.value = editBase.value.text;
  editError.value = "";
  editing.value = true;
}

async function saveEdit() {
  const base = editBase.value;
  const id = studentId.value;
  if (!base || saving.value || editText.value.trim() === base.text.trim()) return;
  saving.value = true;
  editError.value = "";
  try {
    const { data: snapshot } = await editStudentPortrait(id, base.id, editText.value);
    if (id !== studentId.value || editBase.value !== base) return;
    applySnapshot(data.value, snapshot);
    editing.value = false;
    ElMessage.success("已保存为新画像版本");
  } catch (error) {
    if (id === studentId.value && editBase.value === base)
      editError.value = getHttpErrorMessage(error, "画像保存失败");
  } finally {
    if (editBase.value === base) saving.value = false;
  }
}

watch(studentId, () => {
  generationRequest++;
  generating.value = false;
  editing.value = false;
  saving.value = false;
  editBase.value = undefined;
  void load();
});
onMounted(load);
</script>

<template>
  <div v-loading="loading" class="student-portrait-page">
    <section class="portrait-hero">
      <h1>学生AI成长画像</h1>
      <div class="hero-actions">
        <el-button @click="goBackToList">返回列表</el-button>
        <el-button
          v-if="hasPerms('student:list')"
          @click="openDigitalResume"
          >数字分身</el-button
        >
        <el-button
          v-if="canGenerate"
          :disabled="!editablePortrait || generating"
          @click="openEditor"
        >
          编辑画像
        </el-button>
        <el-button
          data-action="primary"
          v-if="canGenerate"
          type="primary"
          :loading="generating"
          :disabled="!data.ready"
          @click="generate"
        >
          生成画像
        </el-button>
        <el-button
          v-if="hasPerms('student:list')"
          data-list-action="download"
          :loading="resumeLoading"
          :disabled="!data.ready || generating"
          @click="openResume"
        >
          导出简历
        </el-button>
      </div>
    </section>
    <el-alert v-if="scopeStale" class="portrait-alert" type="warning" :closable="false"
      title="画像取数范围已变化，现有画像仍为历史内容，请重新生成。" />
    <el-alert
      v-if="snapshotError"
      class="portrait-alert"
      type="warning"
      :closable="false"
      :title="snapshotError"
    />

    <el-alert
      v-if="data.changedInterviews"
      class="portrait-alert"
      type="info"
      :closable="false"
      :title="`有 ${data.changedInterviews} 条访谈依据已新增或变化，可重新生成画像。`"
    />
    <StudentPortraitVersions
      ref="versionsDialog"
      :student-id="studentId"
      @changed="load"
    />
    <el-dialog
      v-model="editing"
      title="编辑画像"
      width="min(1080px, 94vw)"
      destroy-on-close
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
    >
      <p>直接编辑整份报告。「已形成优势」和「下一步成长建议」各保留一个章节，每条内容单独列一行。若有「简历自我评价」章节，导出简历时会带上；删除该章节后仍保留上一版评价。</p>
      <KnowledgeMarkdownEditor
        v-model="editText"
        :disabled="saving"
        height="min(460px, 52vh)"
      />
      <el-alert v-if="editError" :title="editError" type="error" :closable="false" />
      <template #footer>
        <el-button :disabled="saving" @click="editing = false">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          :disabled="!editText.trim() || editText.trim() === editBase?.text.trim()"
          @click="saveEdit"
        >
          保存为新版本
        </el-button>
      </template>
    </el-dialog>
    <el-empty v-if="!loading && loadError" :description="loadError" />

    <template v-else-if="data.ready">
      <section class="portrait-zone zone-data">
        <header class="zone-head">
          <h2>在校数据</h2>
        </header>

        <section class="profile-grid">
          <article class="profile-card surface-card">
            <div class="profile-heading">
              <el-avatar :key="data.avatarUrl" :src="data.avatarUrl" :size="64" class="student-avatar">
                {{ initials }}
              </el-avatar>
              <div>
                <div class="name-line">
                  <h2>{{ data.studentName }}</h2>
                  <el-tag
                    size="small"
                    :type="
                      enrollmentStatusTagType(data.student?.enrollment_status)
                    "
                    effect="light"
                  >
                    {{ data.student?.enrollment_status || "在籍" }}
                  </el-tag>
                </div>
                <p>
                  {{ data.enrollment?.program || "-" }} ·
                  {{ data.studentGroup || "未分班" }}
                </p>
                <el-tag class="level-tag" size="small" effect="plain">
                  {{ data.enrollment?.student_batch_name || "-" }}
                </el-tag>
              </div>
            </div>
            <dl class="profile-details">
              <div>
                <dt>学号</dt>
                <dd>{{ data.student?.name }}</dd>
              </div>
              <div>
                <dt>入学日期</dt>
                <dd>{{ data.student?.joining_date || "-" }}</dd>
              </div>
              <div>
                <dt>责任教师</dt>
                <dd>{{ data.advisor || "-" }}</dd>
              </div>
              <div>
                <dt>监护人</dt>
                <dd :title="data.guardianText">
                  {{ data.guardianText || "-" }}
                </dd>
              </div>
              <div>
                <dt>联系电话</dt>
                <dd>{{ data.student?.student_mobile_number || "-" }}</dd>
              </div>
              <div>
                <dt>住宿类型</dt>
                <dd>
                  {{
                    (data.basics || []).find(
                      (i: string[]) => i[0] === "住宿类型",
                    )?.[1] || "-"
                  }}
                </dd>
              </div>
              <div>
                <dt>班级职位</dt>
                <dd :title="currentClassRole">{{ currentClassRole }}</dd>
              </div>
              <div>
                <dt>学校部门职位</dt>
                <dd :title="currentDeptRole">{{ currentDeptRole }}</dd>
              </div>
            </dl>
          </article>

          <article class="metric-card surface-card tint-blue">
            <div class="metric-icon blue"><Calendar /></div>
            <div>
              <span>出勤率</span>
              <strong
                >{{ metrics.attendanceRate ?? "-"
                }}<small v-if="metrics.attendanceRate != null">
                  %</small
                ></strong
              >
            </div>
            <p>近阶段考勤切片</p>
          </article>
          <article class="metric-card surface-card tint-green">
            <div class="metric-icon green"><Medal /></div>
            <div>
              <span>学业均分</span>
              <strong
                >{{ metrics.avgScore ?? "-"
                }}<small v-if="metrics.avgScore != null"> 分</small></strong
              >
            </div>
            <p>最近 {{ LATEST_SCORE_COUNT }} 条已发布成绩</p>
          </article>
          <article class="metric-card surface-card tint-orange">
            <div class="metric-icon orange"><Document /></div>
            <div>
              <span>证书技能</span>
              <strong
                >{{ metrics.certificateCount ?? 0 }}<small> 项</small></strong
              >
            </div>
            <p>有效 / 在培证书</p>
          </article>
          <article class="metric-card surface-card tint-purple">
            <div class="metric-icon purple"><Reading /></div>
            <div>
              <span>就业状态</span>
              <strong class="status-strong">{{
                metrics.employmentStatus || "未登记"
              }}</strong>
            </div>
            <p>岗位 / 升学跟踪</p>
          </article>
        </section>

        <section class="data-split">
          <article class="surface-card panel-card">
            <div class="card-title">
              <div>
                <h3><Document /> 最近成绩</h3>
                <p v-if="(data.gradeTotal || 0) > LATEST_SCORE_COUNT">
                  共 {{ data.gradeTotal }} 条已发布成绩，这里只显示最近
                  {{ LATEST_SCORE_COUNT }} 条
                </p>
                <p v-else>已发布成绩</p>
              </div>
            </div>
            <ChartBox
              v-if="data.courseScores?.length"
              :option="barOption"
              height="240px"
            />
            <el-empty v-else description="暂无成绩" :image-size="64" />
            <div class="milestone-grid">
              <div
                v-for="item in data.milestones || []"
                :key="item.name"
                class="milestone-item"
              >
                <span>{{ item.name }}</span>
                <el-tag :type="milestoneType(item.status)" effect="light">{{
                  item.status
                }}</el-tag>
              </div>
            </div>
          </article>

          <div class="recent-pair">
            <article class="surface-card panel-card">
              <div class="card-title">
                <div>
                  <h3><Clock /> 最近动态</h3>
                  <p>班务日志访谈、证书、请假、考勤异常和最近成绩</p>
                </div>
              </div>
              <div class="timeline timeline-scroll">
                <div
                  v-for="item in data.activities || []"
                  :key="item.id || `${item.date}-${item.title}`"
                  class="timeline-item"
                >
                  <div class="timeline-dot" />
                  <div>
                    <div class="record-head">
                      <el-tag size="small" effect="plain">{{
                        item.type
                      }}</el-tag>
                      <time>{{ item.date }}</time>
                    </div>
                    <strong>{{ item.title }}</strong>
                    <p>{{ item.detail }}</p>
                  </div>
                </div>
                <el-empty
                  v-if="!(data.activities || []).length"
                  description="暂无动态"
                  :image-size="64"
                />
              </div>
            </article>

            <article class="surface-card panel-card">
              <div class="card-title">
                <div>
                  <h3><Wallet /> 最近花销</h3>
                  <p>学费、住宿、生活费等账单缴费情况</p>
                </div>
              </div>
              <div class="timeline timeline-scroll">
                <div
                  v-for="item in data.spendings || []"
                  :key="item.id || `${item.date}-${item.title}`"
                  class="timeline-item"
                >
                  <div
                    class="timeline-dot"
                    :class="{
                      'timeline-dot-warn': item.status === '未缴',
                    }"
                  />
                  <div>
                    <div class="record-head">
                      <el-tag
                        size="small"
                        :type="item.status === '未缴' ? 'warning' : 'success'"
                        effect="plain"
                      >
                        {{ item.type }}
                      </el-tag>
                      <time>{{ item.date }}</time>
                    </div>
                    <strong>{{ item.title }}</strong>
                    <p>{{ item.detail }}</p>
                  </div>
                </div>
                <el-empty
                  v-if="!(data.spendings || []).length"
                  :description="
                    data.canViewFees === false
                      ? '暂无收费查看权限'
                      : '暂无花销记录'
                  "
                  :image-size="64"
                />
              </div>
            </article>
          </div>
        </section>

        <section class="conduct-grid">
          <article class="surface-card conduct-card">
            <div class="card-title">
              <div>
                <h3><OfficeBuilding /> 查寝</h3>
                <p>{{ dormChecks.length }} 条缺寝记录</p>
              </div>
            </div>
            <ul v-if="dormChecks.length" class="conduct-list">
              <li
                v-for="item in dormChecks"
                :key="`${item.date}-${item.room}-${item.status}`"
              >
                <div class="conduct-head">
                  <strong>{{ item.status }}</strong>
                  <el-tag
                    size="small"
                    :type="item.status === '未归' ? 'danger' : 'warning'"
                    effect="light"
                  >
                    {{ item.building }} {{ item.room }}
                  </el-tag>
                </div>
                <p>
                  {{ item.date }} · {{ item.bed_no }} 床 · {{ item.inspector }}
                </p>
                <span>{{ item.note || "按入住名单点名入档" }}</span>
              </li>
            </ul>
            <p v-else class="conduct-empty">近期无晚归 / 未归记录</p>
          </article>

          <article class="surface-card conduct-card">
            <div class="card-title">
              <div>
                <h3><Warning /> 违纪</h3>
                <p>{{ disciplines.length }} 条记录</p>
              </div>
            </div>
            <ul v-if="disciplines.length" class="conduct-list">
              <li
                v-for="item in disciplines"
                :key="`${item.date}-${item.title}`"
              >
                <div class="conduct-head">
                  <strong>{{ item.title }}</strong>
                  <el-tag
                    size="small"
                    :type="conductTag(item.status)"
                    effect="light"
                  >
                    {{ item.status }}
                  </el-tag>
                </div>
                <p>{{ item.level }} · {{ item.date }}</p>
                <span>{{ item.note }}</span>
              </li>
            </ul>
            <p v-else class="conduct-empty">暂无违纪记录</p>
          </article>

          <article class="surface-card conduct-card">
            <div class="card-title">
              <div>
                <h3><Medal /> 荣誉</h3>
                <p>{{ honors.length }} 条记录</p>
              </div>
            </div>
            <ul v-if="honors.length" class="conduct-list">
              <li v-for="item in honors" :key="`${item.date}-${item.title}`">
                <div class="conduct-head">
                  <strong>{{ item.title }}</strong>
                  <el-tag
                    size="small"
                    :type="conductTag(item.level)"
                    effect="light"
                  >
                    {{ item.level }}
                  </el-tag>
                </div>
                <p>{{ item.issuer }} · {{ item.date }}</p>
                <span>{{ item.note }}</span>
              </li>
            </ul>
            <p v-else class="conduct-empty">暂无荣誉记录</p>
          </article>

          <article class="surface-card conduct-card">
            <div class="card-title">
              <div>
                <h3><Medal /> 证书与技能</h3>
                <p>{{ (data.records || []).length }} 条记录</p>
              </div>
            </div>
            <ul v-if="(data.records || []).length" class="conduct-list">
              <li
                v-for="item in data.records"
                :key="`${item.category}-${item.date}-${item.title}`"
              >
                <div class="conduct-head">
                  <strong>{{ item.title }}</strong>
                  <el-tag size="small" effect="plain">{{
                    item.category
                  }}</el-tag>
                </div>
                <p>
                  {{ item.date || "-"
                  }}<template v-if="item.result"> · {{ item.result }}</template>
                </p>
                <span v-if="item.note">{{ item.note }}</span>
              </li>
            </ul>
            <p v-else class="conduct-empty">暂无证书与技能</p>
          </article>

          <article class="surface-card conduct-card">
            <div class="card-title">
              <div>
                <h3><User /> 班级职位</h3>
                <p>{{ classPositions.length }} 条记录</p>
              </div>
            </div>
            <ul v-if="classPositions.length" class="conduct-list">
              <li
                v-for="item in classPositions"
                :key="`${item.start}-${item.title}`"
              >
                <div class="conduct-head">
                  <strong>{{ item.title }}</strong>
                  <el-tag
                    size="small"
                    :type="conductTag(item.status)"
                    effect="light"
                  >
                    {{ item.status }}
                  </el-tag>
                </div>
                <p>{{ item.org }} · {{ positionPeriod(item) }}</p>
                <span>{{ item.note }}</span>
              </li>
            </ul>
            <p v-else class="conduct-empty">暂无班级职位</p>
          </article>

          <article class="surface-card conduct-card">
            <div class="card-title">
              <div>
                <h3><OfficeBuilding /> 学校部门职位</h3>
                <p>{{ departmentPositions.length }} 条记录</p>
              </div>
            </div>
            <ul v-if="departmentPositions.length" class="conduct-list">
              <li
                v-for="item in departmentPositions"
                :key="`${item.org}-${item.title}`"
              >
                <div class="conduct-head">
                  <strong>{{ item.title }}</strong>
                  <el-tag
                    size="small"
                    :type="conductTag(item.status)"
                    effect="light"
                  >
                    {{ item.status }}
                  </el-tag>
                </div>
                <p>{{ item.org }} · {{ positionPeriod(item) }}</p>
                <span>{{ item.note }}</span>
              </li>
            </ul>
            <p v-else class="conduct-empty">暂无学校部门职位</p>
          </article>
        </section>
      </section>

      <section class="portrait-zone zone-ai">
        <header class="zone-head">
          <div>
            <span class="zone-kicker">AI</span>
            <h2>成长研判</h2>
          </div>
          <p>优势和成长计划生成后立即展示，档案后来的变化不会改写这版评价。</p>
        </header>

        <section class="insight-grid">
          <article class="surface-card panel-card">
            <div class="card-title">
              <div>
                <h3>已形成优势</h3>
                <p>生成结果中的正向证据</p>
              </div>
            </div>
            <el-empty
              v-if="!(data.achieved || []).length"
              description="优势评价尚未生成"
              :image-size="64"
            />
            <ul v-else class="text-list text-scroll">
              <li v-for="item in data.achieved || []" :key="item">
                {{ item }}
              </li>
            </ul>
          </article>
          <article class="surface-card task-card">
            <div class="card-title">
              <div>
                <h3>下一步成长建议</h3>
                <p>成长班补足后续学习短板，毕业班对准专业求职</p>
              </div>
            </div>
            <div class="task-scroll">
              <el-empty
                v-if="!(data.nextPlans || []).length"
                description="成长计划尚未生成"
                :image-size="64"
              />
              <div v-else class="task-list">
                <div
                  v-for="(item, idx) in data.nextPlans || []"
                  :key="item"
                  class="task-item"
                >
                  <el-icon class="task-check"><CircleCheck /></el-icon>
                  <div class="task-copy">
                    <strong>{{ item }}</strong>
                    <span>成长计划 {{ Number(idx) + 1 }}</span>
                  </div>
                </div>
              </div>
            </div>
          </article>
        </section>
      </section>
    </template>
  </div>
</template>

<style lang="scss" scoped>
.student-portrait-page {
  box-sizing: border-box;
  width: 100%;
  padding: 24px;
  margin: 0 auto;
  color: #1d3557;
}

.portrait-hero {
  display: flex;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  min-height: 166px;
  padding: 30px 36px;
  margin-bottom: 18px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(circle at 88% 22%, rgb(121 190 255 / 38%), transparent 25%),
    linear-gradient(118deg, #163f72, #2468a8 62%, #4a91d2);
  border-radius: 16px;
  box-shadow: 0 14px 28px rgb(27 78 130 / 16%);
}

.portrait-alert {
  margin-bottom: 18px;
}

.portrait-hero h1 {
  margin: 0;
  font-size: 30px;
  letter-spacing: 1px;
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: flex-end;
}

.surface-card {
  background: var(--el-bg-color);
  border: 1px solid #e8eef6;
  border-radius: 14px;
  box-shadow: 0 6px 20px rgb(33 70 115 / 5%);
}

.portrait-zone {
  padding: 18px;
  margin-bottom: 22px;
  border-radius: 18px;
}

.zone-data {
  background: #f4f7fb;
  border: 1px solid #e3ebf3;
}

.zone-ai {
  background: linear-gradient(180deg, #f3f7fd, #f7f4ff 70%);
  border: 1px solid #e3e4f2;
}

.zone-head {
  display: flex;
  gap: 16px;
  align-items: flex-end;
  justify-content: space-between;
  margin-bottom: 16px;
}

.zone-head h2 {
  margin: 2px 0 0;
  font-size: 20px;
  color: #1d3557;
}

.zone-head p {
  max-width: 460px;
  margin: 0;
  font-size: 13px;
  line-height: 1.6;
  color: #7588a4;
}

.zone-kicker {
  font-size: 11px;
  font-weight: 700;
  color: #2468a8;
  letter-spacing: 1.4px;
}

.zone-ai .zone-kicker {
  color: #7659cc;
}

.profile-grid,
.data-split {
  display: grid;
  gap: 16px;
  margin-bottom: 16px;
}

.profile-grid {
  grid-template-columns: minmax(320px, 1.7fr) repeat(4, minmax(140px, 0.75fr));
}

.data-split {
  grid-template-columns: 1.1fr 1.3fr;
}

.recent-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  min-width: 0;
}

.recent-pair > .panel-card {
  min-width: 0;
  height: 100%;
}

.profile-card {
  padding: 23px 25px;
}

.profile-heading {
  display: flex;
  gap: 15px;
  align-items: center;
}

.student-avatar {
  flex: none;
  font-size: 20px;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #2468a8, #65a7e2);
}

.name-line {
  display: flex;
  gap: 8px;
  align-items: center;
}

.name-line h2 {
  margin: 0;
  font-size: 20px;
}

.profile-heading p {
  margin: 5px 0 7px;
  font-size: 13px;
  color: #6d7f98;
}

.level-tag {
  color: #2468a8;
  background: #eff7ff;
  border-color: #c8def2;
}

.profile-details {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px 10px;
  padding: 20px 0 0;
  margin: 19px 0 0;
  border-top: 1px solid #edf1f6;
}

.profile-details dt {
  margin-bottom: 5px;
  font-size: 12px;
  color: #8a9ab0;
}

.profile-details dd {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #435875;
  white-space: nowrap;
}

.metric-card {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 166px;
  padding: 21px;
  overflow: hidden;
}

.metric-card::after {
  position: absolute;
  right: -32px;
  bottom: -45px;
  width: 120px;
  height: 120px;
  content: "";
  background: var(--metric-tint, #edf6ff);
  border-radius: 50%;
}

.metric-card.tint-blue {
  --metric-tint: #edf6ff;
}

.metric-card.tint-green {
  --metric-tint: #eef9f5;
}

.metric-card.tint-orange {
  --metric-tint: #fff6e9;
}

.metric-card.tint-purple {
  --metric-tint: #f4f0ff;
}

.metric-icon {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 10px;
}

.metric-icon svg,
.inner-title svg {
  width: 17px;
  height: 17px;
}

.blue {
  color: #2468a8;
  background: #e9f3ff;
}

.green {
  color: #229d75;
  background: #e8f8f1;
}

.orange {
  color: #db8714;
  background: #fff3df;
}

.purple {
  color: #7659cc;
  background: #f0ebff;
}

.metric-card span {
  display: block;
  font-size: 13px;
  color: #7588a4;
}

.metric-card strong {
  display: block;
  margin-top: 4px;
  font-size: 25px;
}

.metric-card strong small {
  font-size: 12px;
  font-weight: 400;
  color: #7588a4;
}

.status-strong {
  font-size: 20px !important;
}

.metric-card p {
  z-index: 1;
  margin: 5px 0 0;
  font-size: 12px;
  color: #95a4b5;
}

.content-grid,
.insight-grid,
.conduct-grid {
  display: grid;
  gap: 16px;
  margin-bottom: 18px;
}

.conduct-grid {
  grid-template-columns: 1fr 1fr;
  grid-auto-rows: 20.5rem;
}

.conduct-card {
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  min-width: 0;
  height: 100%;
  padding: 22px 24px;
}

.card-title {
  flex: none;
}

.card-title > div {
  min-width: 0;
}

.conduct-list,
.conduct-empty {
  flex: 1 1 auto;
  min-height: 0;
  margin: 16px 0 0;
}

.conduct-list {
  padding: 0 6px 0 0;
  overflow-x: hidden;
  overflow-y: auto;
  list-style: none;
}

.conduct-list li + li {
  padding-top: 14px;
  margin-top: 14px;
  border-top: 1px dashed #e6eef6;
}

.conduct-head {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  justify-content: space-between;
}

.conduct-head strong {
  font-size: 14px;
  line-height: 1.5;
  color: #234564;
}

.conduct-list p {
  margin: 6px 0 0;
  font-size: 12px;
  color: #6d7f98;
}

.conduct-list span {
  display: block;
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: #8a9ab0;
}

.conduct-empty {
  font-size: 12px;
  line-height: 1.6;
  color: #8a9ab0;
}

.content-grid {
  grid-template-columns: 1.55fr 1fr;
}

.insight-grid {
  grid-template-columns: 1fr 1fr;
}

.task-card,
.panel-card {
  padding: 22px 24px;
}

.card-title,
.inner-title {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
}

.card-title h3,
.inner-title span {
  display: flex;
  flex: none;
  gap: 7px;
  align-items: center;
  margin: 0;
  font-size: 16px;
  line-height: 1.4;
  color: #234564;
  white-space: nowrap;
}

.card-title h3 svg,
.inner-title svg,
.conduct-card h3 svg {
  flex: none;
  width: 16px;
  height: 16px;
}

.card-title p {
  margin: 6px 0 0;
  font-size: 12px;
  color: #8898ac;
}

.task-list {
  display: grid;
  gap: 3px;
  margin-top: 8px;
}

.task-item {
  display: flex;
  gap: 9px;
  align-items: flex-start;
  padding: 10px 0;
  border-bottom: 1px dashed #e9eef4;
}

.task-item:last-child {
  border-bottom: 0;
}

.task-check {
  margin-top: 2px;
  font-size: 19px;
  color: #b8c5d3;
}

.task-copy {
  flex: 1;
  min-width: 0;
}

.task-copy strong {
  display: block;
  font-size: 13px;
  line-height: 1.5;
  color: #3e5976;
}

.task-copy span {
  display: block;
  margin-top: 4px;
  font-size: 11px;
  color: #98a6b7;
}

.text-list {
  padding-left: 18px;
  margin: 14px 0 0;
  font-size: 13px;
  line-height: 1.8;
  color: #435875;
}

.detail-card {
  padding: 3px 24px 24px;
}

.portrait-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
}

.portrait-tabs :deep(.el-tabs__item) {
  height: 54px;
  padding: 0 20px;
  font-weight: 500;
}

.tab-grid {
  display: grid;
  grid-template-columns: 1.2fr 0.8fr;
  gap: 30px;
  padding-top: 7px;
}

.inner-title {
  align-items: center;
  min-height: 35px;
  margin-bottom: 8px;
}

.inner-title em {
  font-size: 12px;
  font-style: normal;
  color: #98a6b7;
}

.timeline {
  display: grid;
  gap: 16px;
  align-content: start;
}

.timeline-scroll,
.task-scroll,
.text-scroll {
  max-height: 360px;
  padding-right: 6px;
  overflow: auto;
}

.timeline-item {
  display: grid;
  grid-template-columns: 14px 1fr;
  gap: 12px;
}

.timeline-dot {
  width: 10px;
  height: 10px;
  margin-top: 6px;
  background: #2468a8;
  border: 2px solid #d7e8f8;
  border-radius: 50%;
}

.timeline-dot-warn {
  background: #d9893b;
  border-color: #f3e1c8;
}

.record-head {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 6px;
}

.record-head time {
  font-size: 12px;
  color: #98a6b7;
}

.timeline-item strong {
  display: block;
  font-size: 14px;
  color: #2c5079;
}

.timeline-item p {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: #7c8ca3;
}

.milestone-grid {
  display: flex;
  justify-content: center;
  padding-top: 8px;
}

.milestone-item {
  display: inline-flex;
  gap: 12px;
  align-items: center;
  justify-content: center;
  padding: 14px 20px;
  background: #f7fafc;
  border-radius: 10px;
}

.basics-block {
  margin-top: 22px;
}

.kv-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px 16px;
}

.kv-item {
  display: flex;
  gap: 12px;
  justify-content: space-between;
  padding-bottom: 6px;
  font-size: 13px;
  border-bottom: 1px dashed #e9eef4;
}

.kv-item span {
  flex-shrink: 0;
  color: #8a9ab0;
}

.kv-item b {
  font-weight: 500;
  color: #435875;
  text-align: right;
}

@media (width <= 1500px) {
  .profile-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .profile-card {
    grid-column: 1 / -1;
  }
}

@media (width <= 1200px) {
  .profile-grid,
  .data-split,
  .recent-pair,
  .content-grid,
  .insight-grid,
  .conduct-grid,
  .tab-grid {
    grid-template-columns: 1fr;
  }

  .zone-head {
    flex-direction: column;
    align-items: flex-start;
  }

  .portrait-hero {
    flex-direction: column;
    align-items: flex-start;
  }
}

@media (width <= 768px) {
  .student-portrait-page {
    padding: 12px;
  }

  .portrait-hero {
    padding: 22px 20px;
  }

  .portrait-hero h1 {
    font-size: 24px;
  }

  .kv-grid,
  .profile-details {
    grid-template-columns: 1fr;
  }
}
</style>
