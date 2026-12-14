<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import { useQualityNavigation } from "./navigation";
import { formatDateTime } from "@/utils/datetime";
import { useRoute } from "vue-router";
import {
  computed,
  onBeforeUnmount,
  onMounted,
  onActivated,
  reactive,
  ref,
  watch
} from "vue";
import { ElMessage, ElMessageBox, type FormInstance } from "element-plus";
import {
  CircleCheck,
  DataAnalysis,
  DocumentChecked,
  Download,
  EditPen,
  Plus,
  RefreshRight,
  Search,
  Setting,
  TrendCharts,
  User,
  View,
  Warning
} from "@element-plus/icons-vue";
import { downloadQualityExport } from "@plugins/edu/web/src/api/educationQuality";
import { useUserStoreHook } from "@/store/modules/user";
import {
  defaultPerformanceWeights,
  defaultQualityWeights,
  performanceMetricMeta,
  qualityMetricMeta,
  teacherProfiles,
  organizationOptions
} from "@plugins/edu/web/src/views/education/teaching-quality/mock";
import {
  aggregateTask,
  archiveTask,
  createTask,
  deleteTask,
  hydrateTeachingQuality,
  metricContribution,
  publishTask,
  saveCollaborationScore,
  saveGlobalConfig,
  sumWeights,
  taskIsComplete,
  teachingQualityLoading,
  teachingQualityState,
  updateTask,
  updateTaskWeights,
  weightsAreValid
} from "@plugins/edu/web/src/views/education/teaching-quality/store";
import type {
  EvaluationLevel,
  EvaluationRecord,
  EvaluationTask,
  PeriodType,
  QualityMetricKey,
  TaskFormValue,
  TaskStatus,
  TeachingQualityConfig
} from "@plugins/edu/web/src/views/education/teaching-quality/types";

defineOptions({ name: "EduTeachingQualityEvaluation" });

const userStore = useUserStoreHook();
// 按权限键判断（不按角色名）：与后端 `education:quality:*` 对齐
const canManage = computed(() =>
  userStore.permissions.includes("education:quality:manage")
);
const canAggregate = computed(() =>
  userStore.permissions.includes("education:quality:aggregate")
);
const canPublish = computed(() =>
  userStore.permissions.includes("education:quality:publish")
);
const activeTab = useMenuView("tasks", ["overview", "tasks", "config"]);
const menuContext = { ...useRoute().query };
const detailTaskId =
  typeof menuContext.task_id === "string" ? menuContext.task_id : "";
const pageView = computed(() =>
  activeTab.value === "overview" && !detailTaskId ? "tasks" : activeTab.value
);
const { openTaskEvaluation, openQualityTasks, openQualityConfig } =
  useQualityNavigation();
const pageError = ref("");
const pageReady = ref(false);

async function showTaskOverview(taskId = selectedTaskId.value) {
  selectedTaskId.value = taskId;
  const task = teachingQualityState.tasks.find(item => item.id === taskId);
  if (task && detailTaskId !== taskId) await openTaskEvaluation(task);
}
async function openConfiguration() {
  try {
    await openQualityConfig();
  } catch (error) {
    ElMessage.error((error as Error).message);
  }
}
async function backToTasks() {
  try {
    await openQualityTasks();
  } catch (error) {
    ElMessage.error((error as Error).message);
  }
}
const taskStatusMeta: Record<
  TaskStatus,
  { label: string; type: "info" | "warning" | "success" | "danger" }
> = {
  draft: { label: "草稿", type: "info" },
  aggregating: { label: "数据汇总中", type: "warning" },
  pending: { label: "待确认", type: "warning" },
  published: { label: "已发布", type: "success" },
  archived: { label: "已归档", type: "info" }
};
const departments = computed(() => [
  "全校",
  ...Array.from(
    new Set(
      teacherProfiles
        .map(teacher => teacher.department)
        .filter(name => name && name !== "未分部门")
    )
  )
]);
const visibleTasks = computed(() =>
  canManage.value || canAggregate.value || canPublish.value
    ? teachingQualityState.tasks
    : teachingQualityState.tasks.filter(task =>
        ["published", "archived"].includes(task.status)
      )
);
const selectedTaskId = ref(detailTaskId || "");
const selectedTask = computed(() =>
  teachingQualityState.tasks.find(task => task.id === selectedTaskId.value)
);

watch(
  visibleTasks,
  tasks => {
    if (detailTaskId) return;
    if (!tasks.some(task => task.id === selectedTaskId.value)) {
      selectedTaskId.value = tasks[0]?.id || "";
    }
  },
  { deep: true }
);

const query = reactive({
  keyword: "",
  department: "",
  level: "" as EvaluationLevel | "",
  dataStatus: ""
});
const taskRecords = computed(() => {
  return teachingQualityState.records.filter(
    record => record.taskId === selectedTaskId.value
  );
});
const taskQuery = reactive({ keyword: "", status: "" });
const filteredTasks = computed(() =>
  visibleTasks.value.filter(
    task =>
      (!taskQuery.status || task.status === taskQuery.status) &&
      (!taskQuery.keyword.trim() ||
        `${task.title} ${task.periodLabel} ${task.orgName}`
          .toLowerCase()
          .includes(taskQuery.keyword.trim().toLowerCase()))
  )
);
const filteredRecords = computed(() => {
  const keyword = query.keyword.trim().toLowerCase();
  return taskRecords.value.filter(record => {
    const matchKeyword =
      !keyword ||
      [
        record.teacherName,
        record.employeeNo,
        record.department,
        record.subject
      ].some(value => value.toLowerCase().includes(keyword));
    const matchDepartment =
      !query.department || record.department === query.department;
    const matchLevel = !query.level || record.level === query.level;
    const matchData =
      !query.dataStatus ||
      (query.dataStatus === "complete"
        ? record.completeness === 100
        : record.completeness < 100);
    return matchKeyword && matchDepartment && matchLevel && matchData;
  });
});
const recordPagination = reactive({ page: 1, pageSize: 20 });
watch(
  () => [
    selectedTaskId.value,
    query.keyword,
    query.department,
    query.level,
    query.dataStatus,
    recordPagination.pageSize
  ],
  () => {
    recordPagination.page = 1;
  }
);
watch(
  () => filteredRecords.value.length,
  total => {
    recordPagination.page = Math.min(
      recordPagination.page,
      Math.max(1, Math.ceil(total / recordPagination.pageSize))
    );
  }
);
const overviewStats = computed(() => {
  const rows = taskRecords.value;
  const completed = rows.filter(record => record.teachingQualityScore !== null);
  const average = (key: "teachingQualityScore" | "performanceScore") => {
    const scores = rows
      .map(record => record[key])
      .filter((score): score is number => score !== null);
    return scores.length
      ? Number(
          (
            scores.reduce((sum, score) => sum + score, 0) / scores.length
          ).toFixed(1)
        )
      : 0;
  };
  return {
    teachers: rows.length,
    teachingAverage: average("teachingQualityScore"),
    performanceAverage: average("performanceScore"),
    excellentRate: completed.length
      ? Number(
          (
            (completed.filter(record => record.level === "A").length /
              completed.length) *
            100
          ).toFixed(1)
        )
      : 0,
    incomplete: rows.filter(record => record.completeness < 100).length
  };
});

function resetQuery() {
  Object.assign(query, {
    keyword: "",
    department: "",
    level: "",
    dataStatus: ""
  });
}

function statusMeta(status: TaskStatus) {
  return taskStatusMeta[status];
}

function levelTagType(level: EvaluationRecord["level"]) {
  if (level === "A") return "success";
  if (level === "B") return "primary";
  if (level === "C") return "warning";
  if (level === "D" || level === "E") return "danger";
  return "info";
}

function levelLabel(level: EvaluationRecord["level"]) {
  return {
    A: "优秀",
    B: "良好",
    C: "合格",
    D: "待改进",
    E: "不合格",
    "-": "待计算"
  }[level];
}

function scoreClass(score: number | null) {
  if (score === null) return "score-missing";
  if (score >= 90) return "score-excellent";
  if (score >= 80) return "score-good";
  if (score >= 70) return "score-pass";
  return "score-risk";
}

function formatScore(score: number | null) {
  return score === null ? "待计算" : Number(score).toFixed(1);
}

function metricScoreText(record: EvaluationRecord, key: QualityMetricKey) {
  const score = record.metricScores[key];
  if (score !== null) return formatScore(score);
  return key === "collaboration" ? "待评分" : "暂无数据";
}

function metricScoreHint(record: EvaluationRecord, key: QualityMetricKey) {
  if (key === "collaboration") {
    return "该项由教务人员人工评分，需填写分数和评价说明。";
  }
  const guidance: Partial<Record<QualityMetricKey, string>> = {
    classroom: "请核对评估周期内是否有已审核通过的听评课记录。",
    homework:
      "请核对评估周期内已发布或已关闭的作业任务，以及学生提交、教师批阅情况。",
    exam: "请核对评估周期内是否有已发布、可用于计算的考试成绩。",
    lessonPlan:
      "请核对评估周期内已发布或已关闭的教案检查任务及应交教案提交情况。",
    satisfaction: "请核对评估周期内是否有已结束的满意度调查及有效评价。"
  };
  return `${record.sourceSnapshots[key]?.summary || "评估周期内暂无可用于计算的数据。"} ${guidance[key] || "请核对对应业务记录。"} 完善业务数据后，由有权限的人员重新汇总评估。该项自动计算。`;
}

const detailVisible = ref(false);
const detailRecord = ref<EvaluationRecord>();
function openDetail(record: EvaluationRecord) {
  detailRecord.value = record;
  detailVisible.value = true;
}

function teachingFormula(record: EvaluationRecord, task: EvaluationTask) {
  return qualityMetricMeta
    .map(
      item =>
        `${item.shortLabel} ${record.metricScores[item.key] ?? "—"}×${task.qualityWeights[item.key]}%`
    )
    .join(" ＋ ");
}

function performanceFormula(record: EvaluationRecord, task: EvaluationTask) {
  if (record.employment.applicable) {
    return `教学质量 ${record.teachingQualityScore ?? "—"}×${task.performanceWeights.teachingQuality}% ＋ 教师考勤 ${record.attendance.score}×${task.performanceWeights.attendance}% ＋ 就业贡献 ${record.employment.score ?? "—"}×${task.performanceWeights.employment}%`;
  }
  const validWeight =
    task.performanceWeights.teachingQuality +
    task.performanceWeights.attendance;
  return `就业指标不适用；（教学质量 ${record.teachingQualityScore ?? "—"}×${task.performanceWeights.teachingQuality}% ＋ 教师考勤 ${record.attendance.score}×${task.performanceWeights.attendance}%）÷${validWeight}%`;
}

const collaborationVisible = ref(false);
const collaborationFormRef = ref<FormInstance>();
const collaborationRecord = ref<EvaluationRecord>();
const collaborationForm = reactive({ score: 85, remark: "" });
function openCollaboration(record: EvaluationRecord) {
  collaborationRecord.value = record;
  collaborationForm.score = record.metricScores.collaboration ?? 85;
  collaborationForm.remark = record.collaborationRemark;
  collaborationVisible.value = true;
}
async function submitCollaboration() {
  if (!collaborationRecord.value) return;
  if (
    collaborationForm.score < 0 ||
    collaborationForm.score > 100 ||
    !collaborationForm.remark.trim()
  ) {
    ElMessage.warning("请填写 0—100 分的工作配合评分和评价说明");
    return;
  }
  try {
    await saveCollaborationScore(
      collaborationRecord.value.id,
      collaborationForm.score,
      collaborationForm.remark.trim()
    );
    collaborationVisible.value = false;
    ElMessage.success("工作配合评分已保存，综合得分已由服务端重新计算");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "保存失败，请稍后重试");
  }
}

const taskFormVisible = ref(false);
const taskFormRef = ref<FormInstance>();
const editingTaskId = ref("");
const taskForm = reactive<TaskFormValue>({
  orgId: "",
  title: "",
  periodType: "semester",
  periodLabel: "",
  department: "全校",
  teacherIds: [],
  remark: ""
});
const availableTeachers = computed(() =>
  teacherProfiles.filter(
    teacher =>
      teacher.orgId === taskForm.orgId &&
      (taskForm.department === "全校" ||
        teacher.department === taskForm.department)
  )
);
watch(
  () => [taskForm.orgId, taskForm.department],
  () => {
    taskForm.teacherIds = taskForm.teacherIds.filter(id =>
      availableTeachers.value.some(teacher => teacher.id === id)
    );
  }
);

function openCreateTask() {
  editingTaskId.value = "";
  Object.assign(taskForm, {
    orgId: organizationOptions.length === 1 ? organizationOptions[0].value : "",
    title: "2026—2027 学年第一学期教学质量评估",
    periodType: "semester" as PeriodType,
    periodLabel: "2026—2027 学年第一学期",
    department: "全校",
    teacherIds: [],
    remark: "综合各业务系统数据，形成教师教学质量与绩效辅助评价。"
  });
  taskFormVisible.value = true;
}

function openEditTask(task: EvaluationTask) {
  editingTaskId.value = task.id;
  Object.assign(taskForm, {
    orgId: task.orgId,
    title: task.title,
    periodType: task.periodType,
    periodLabel: task.periodLabel,
    department: task.department,
    teacherIds: [...task.teacherIds],
    remark: task.remark
  });
  taskFormVisible.value = true;
}

const taskSaving = ref(false);
async function submitTask() {
  if (taskSaving.value) return;
  if (!taskForm.title.trim() || !taskForm.periodLabel.trim()) {
    ElMessage.warning("请填写任务名称和评估周期");
    return;
  }
  if (!taskForm.orgId) {
    ElMessage.warning("请选择归属机构");
    return;
  }
  const form = JSON.parse(JSON.stringify(taskForm)) as TaskFormValue;
  taskSaving.value = true;
  try {
    if (editingTaskId.value) {
      await updateTask(editingTaskId.value, form);
      ElMessage.success("评估任务已更新");
    } else {
      const task = await createTask(form, userStore.nickname || "教务科");
      selectedTaskId.value = task.id;
      resetQuery();
      taskFormVisible.value = false;
      if (canAggregate.value) {
        await handleAggregate(task);
      } else {
        ElMessage.success(
          `任务已创建，包含 ${task.teacherIds.length} 位教师；当前账号没有数据汇总权限，请交由有权限的人员汇总`
        );
      }
    }
    taskFormVisible.value = false;
  } catch (error) {
    ElMessage.error((error as Error)?.message || "保存失败，请稍后重试");
  } finally {
    taskSaving.value = false;
  }
}

let aggregateTimer: number | undefined;
const aggregationErrors = reactive<Record<string, string>>({});
async function handleAggregate(task: EvaluationTask) {
  if (!canAggregate.value || !["draft", "pending"].includes(task.status))
    return;
  if (
    !weightsAreValid(task.qualityWeights) ||
    !weightsAreValid(task.performanceWeights)
  ) {
    ElMessage.warning("任务权重合计必须为 100%，请先调整权重");
    return;
  }
  if (aggregateTimer) window.clearTimeout(aggregateTimer);
  const previousStatus = task.status;
  delete aggregationErrors[task.id];
  task.status = "aggregating";
  selectedTaskId.value = task.id;
  ElMessage.info("正在汇总听评课、作业、成绩、教案、满意度和考勤数据");
  try {
    await aggregateTask(task.id);
    await showTaskOverview(task.id);
    ElMessage.success("数据汇总完成，请核对缺失项并补录工作配合评分");
  } catch (error) {
    if (task.status === "aggregating") task.status = previousStatus;
    aggregationErrors[task.id] =
      (error as Error)?.message || "数据汇总失败，请稍后重试";
    ElMessage.error(aggregationErrors[task.id]);
  }
}

async function handleDeleteTask(task: EvaluationTask) {
  await ElMessageBox.confirm(
    `确认删除草稿任务“${task.title}”？`,
    "删除评估任务",
    {
      confirmButtonClass: "app-button-danger",
      type: "warning",
      confirmButtonText: "确认删除"
    }
  );
  try {
    if (await deleteTask(task.id)) ElMessage.success("草稿任务已删除");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "删除失败，请稍后重试");
  }
}

async function viewTaskResults(task: EvaluationTask) {
  try {
    await showTaskOverview(task.id);
  } catch (error) {
    ElMessage.error((error as Error).message);
  }
}

async function handlePublish(task: EvaluationTask) {
  if (!taskIsComplete(task.id)) {
    ElMessage.warning(
      "仍有教师存在缺失数据，请完善对应业务数据、完成工作配合评分并重新汇总后再发布"
    );
    return;
  }
  await ElMessageBox.confirm(
    "发布后任务权重和评估结果将被冻结，教师可以查看本人结果。确认发布？",
    "发布评估结果",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认发布"
    }
  );
  try {
    if (await publishTask(task.id)) ElMessage.success("评估结果已发布");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "发布失败，请稍后重试");
  }
}

async function handleArchive(task: EvaluationTask) {
  await ElMessageBox.confirm(
    "归档后任务将转为历史记录，仍可查询和导出。确认归档？",
    "归档评估任务",
    { confirmButtonClass: "app-button-success", confirmButtonText: "确认归档" }
  );
  try {
    if (await archiveTask(task.id)) ElMessage.success("评估任务已归档");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "归档失败，请稍后重试");
  }
}

const taskWeightVisible = ref(false);
const editingWeightTaskId = ref("");
const taskWeightForm = reactive<
  Pick<TeachingQualityConfig, "qualityWeights" | "performanceWeights">
>({
  qualityWeights: { ...defaultQualityWeights },
  performanceWeights: { ...defaultPerformanceWeights }
});
const taskQualityTotal = computed(() =>
  sumWeights(taskWeightForm.qualityWeights)
);
const taskPerformanceTotal = computed(() =>
  sumWeights(taskWeightForm.performanceWeights)
);
function openTaskWeights(task: EvaluationTask) {
  editingWeightTaskId.value = task.id;
  taskWeightForm.qualityWeights = { ...task.qualityWeights };
  taskWeightForm.performanceWeights = { ...task.performanceWeights };
  taskWeightVisible.value = true;
}
async function saveTaskWeights() {
  if (
    !weightsAreValid(taskWeightForm.qualityWeights) ||
    !weightsAreValid(taskWeightForm.performanceWeights)
  ) {
    ElMessage.warning("教学质量权重和绩效辅助权重都必须合计为 100%");
    return;
  }
  try {
    await updateTaskWeights(editingWeightTaskId.value, taskWeightForm);
    taskWeightVisible.value = false;
    ElMessage.success("任务权重已更新，评估得分已由服务端重新计算");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "保存失败，请稍后重试");
  }
}

const globalConfigForm = reactive<TeachingQualityConfig>({
  qualityWeights: { ...teachingQualityState.config.qualityWeights },
  performanceWeights: { ...teachingQualityState.config.performanceWeights },
  updatedAt: teachingQualityState.config.updatedAt
});
const globalQualityTotal = computed(() =>
  sumWeights(globalConfigForm.qualityWeights)
);
const globalPerformanceTotal = computed(() =>
  sumWeights(globalConfigForm.performanceWeights)
);
function syncGlobalConfig() {
  globalConfigForm.qualityWeights = {
    ...teachingQualityState.config.qualityWeights
  };
  globalConfigForm.performanceWeights = {
    ...teachingQualityState.config.performanceWeights
  };
  globalConfigForm.updatedAt = teachingQualityState.config.updatedAt;
}
function restoreDefaultWeights() {
  globalConfigForm.qualityWeights = { ...defaultQualityWeights };
  globalConfigForm.performanceWeights = { ...defaultPerformanceWeights };
  ElMessage.info("已恢复建议权重，点击“保存默认配置”后生效");
}
async function submitGlobalConfig() {
  if (
    !weightsAreValid(globalConfigForm.qualityWeights) ||
    !weightsAreValid(globalConfigForm.performanceWeights)
  ) {
    ElMessage.warning("两组权重必须分别合计为 100%，且单项应在 0—100% 之间");
    return;
  }
  try {
    await saveGlobalConfig(globalConfigForm);
    syncGlobalConfig();
    ElMessage.success("默认指标权重已保存到服务端，仅影响后续新建任务");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "保存失败，请稍后重试");
  }
}

async function restoreDemoData() {
  await ElMessageBox.confirm(
    "此操作会放弃当前页面上的未保存修改，并从服务端重新加载任务、权重与补录结果。确认继续？",
    "重新加载服务端数据",
    {
      confirmButtonClass: "app-button-warning",
      type: "warning",
      confirmButtonText: "确认重新加载"
    }
  );
  try {
    await loadPage();
    ElMessage.success("已重新加载服务端数据");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "加载失败，请稍后重试");
  }
}

async function exportCurrentTask() {
  const task = selectedTask.value;
  if (!task || !filteredRecords.value.length) {
    ElMessage.warning("当前没有可导出的评估结果");
    return;
  }
  try {
    const blob = await downloadQualityExport({ task_id: task.id });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${task.periodLabel}-教学质量评估.xlsx`;
    link.click();
    URL.revokeObjectURL(url);
    ElMessage.success("评估结果已导出");
  } catch (error) {
    ElMessage.error((error as Error)?.message || "导出失败，请稍后重试");
  }
}

function taskRecordCount(taskId: string) {
  const task = teachingQualityState.tasks.find(item => item.id === taskId);
  if (task) return task.recordCount;
  return teachingQualityState.records.filter(record => record.taskId === taskId)
    .length;
}
function taskIncompleteCount(taskId: string) {
  const task = teachingQualityState.tasks.find(item => item.id === taskId);
  if (task) return task.incompleteCount;
  return teachingQualityState.records.filter(
    record => record.taskId === taskId && record.completeness < 100
  ).length;
}

let initialized = false;
async function loadPage() {
  pageReady.value = false;
  pageError.value = "";
  try {
    await hydrateTeachingQuality(
      pageView.value === "overview" ? detailTaskId : undefined
    );
    if (detailTaskId) selectedTaskId.value = detailTaskId;
    syncGlobalConfig();
    pageReady.value = true;
  } catch (error) {
    pageError.value = (error as Error)?.message || "教学质量评估数据加载失败";
  } finally {
    initialized = true;
  }
}
onMounted(loadPage);
onActivated(() => {
  if (initialized && pageView.value !== "config") void loadPage();
});

onBeforeUnmount(() => {
  if (aggregateTimer) window.clearTimeout(aggregateTimer);
});
function searchList1() {
  return loadPage();
}

function resetList1() {
  resetQuery();
  return searchList1();
}
</script>

<template>
  <ReListPresentation>
    <div
      v-loading="teachingQualityLoading"
      class="quality-page list-page list-presentation-container"
    >
      <el-alert
        v-if="pageError"
        :title="pageError"
        type="error"
        :closable="false"
        show-icon
      >
        <el-button link @click="loadPage">重新加载</el-button>
        <el-button link @click="backToTasks">返回任务管理</el-button>
      </el-alert>
      <section v-if="pageReady" class="quality-views">
        <section v-if="pageView === 'overview'">
          <section class="context-bar" data-list-context="evaluation-task">
            <div>
              <span class="context-label">评估任务</span
              ><strong>{{ selectedTask?.title }}</strong>
            </div>
            <div v-if="selectedTask" class="context-meta">
              <el-tag :type="statusMeta(selectedTask.status).type">{{
                statusMeta(selectedTask.status).label
              }}</el-tag>
              <span>{{ selectedTask.periodLabel }}</span
              ><span>{{ selectedTask.orgName }}</span>
            </div>
            <el-button @click="backToTasks">返回任务管理</el-button>
          </section>

          <el-alert
            v-if="
              selectedTask?.status === 'pending' && overviewStats.incomplete
            "
            class="data-alert"
            type="warning"
            :closable="false"
            show-icon
            :title="`有 ${overviewStats.incomplete} 位教师的数据尚未完整，发布前需要补齐。`"
            description="工作配合显示“待评分”时由教务人员录入；自动指标显示“暂无数据”时，可点击查看说明，完善对应业务数据后重新汇总。综合分待所需指标齐全后计算。"
          />

          <section class="stat-grid">
            <article class="stat-card stat-blue">
              <div class="stat-icon"><User /></div>
              <div>
                <span>参评教师</span
                ><strong>{{ overviewStats.teachers }}</strong
                ><small>人</small>
              </div>
            </article>
            <article class="stat-card stat-cyan">
              <div class="stat-icon"><DataAnalysis /></div>
              <div>
                <span>教学质量均分</span
                ><strong>{{ overviewStats.teachingAverage }}</strong
                ><small>分</small>
              </div>
            </article>
            <article class="stat-card stat-green">
              <div class="stat-icon"><CircleCheck /></div>
              <div>
                <span>优秀率</span
                ><strong>{{ overviewStats.excellentRate }}</strong
                ><small>%</small>
              </div>
            </article>
            <article class="stat-card stat-purple">
              <div class="stat-icon"><TrendCharts /></div>
              <div>
                <span>绩效辅助均分</span
                ><strong>{{ overviewStats.performanceAverage }}</strong
                ><small>分</small>
              </div>
            </article>
            <article class="stat-card stat-orange">
              <div class="stat-icon"><Warning /></div>
              <div>
                <span>数据待补齐</span
                ><strong>{{ overviewStats.incomplete }}</strong
                ><small>人</small>
              </div>
            </article>
          </section>

          <section class="panel result-panel list-section">
            <ReListHeading data-list-key="index-0" />
            <section class="list-query-panel">
              <el-form inline class="filter-form list-filters">
                <el-form-item>
                  <el-input
                    v-model="query.keyword"
                    :prefix-icon="Search"
                    clearable
                    placeholder="请输入教师、工号、系部或学科"
                    style="width: 240px"
                  />
                </el-form-item>
                <el-form-item v-if="canManage" label="系部">
                  <el-select
                    v-model="query.department"
                    clearable
                    style="width: 150px"
                  >
                    <el-option
                      v-for="department in departments.filter(
                        item => item !== '全校'
                      )"
                      :key="department"
                      :label="department"
                      :value="department"
                    />
                  </el-select>
                </el-form-item>
                <el-form-item label="等级">
                  <el-select
                    v-model="query.level"
                    clearable
                    style="width: 120px"
                  >
                    <el-option label="A 优秀" value="A" />
                    <el-option label="B 良好" value="B" />
                    <el-option label="C 合格" value="C" />
                    <el-option label="D 待改进" value="D" />
                    <el-option label="E 不合格" value="E" />
                  </el-select>
                </el-form-item>
                <el-form-item label="数据状态">
                  <el-select
                    v-model="query.dataStatus"
                    clearable
                    style="width: 130px"
                  >
                    <el-option label="数据完整" value="complete" />
                    <el-option label="待补齐" value="incomplete" />
                  </el-select>
                </el-form-item>
                <el-form-item
                  ><div class="list-query-actions">
                    <el-button
                      data-list-query="search"
                      type="primary"
                      @click="searchList1"
                      >查询</el-button
                    >
                    <el-button data-list-query="reset" @click="resetList1"
                      >重置</el-button
                    >
                  </div></el-form-item
                >
              </el-form>

              <ReListTable
                :list-heading="false"
                list-key="index-0"
                list-width-mode="native"
                list-local
                :list-refresh="loadPage"
                :list-local-data="filteredRecords"
                :list-page="recordPagination.page"
                :list-page-size="recordPagination.pageSize"
                border
                stripe
                row-key="id"
                :empty-text="
                  selectedTask?.status === 'draft'
                    ? '任务已创建，请点击上方“汇总数据”生成评估结果'
                    : '当前筛选条件下暂无评估结果'
                "
              >
                <el-table-column
                  prop="teacherName"
                  fixed
                  label="教师"
                  width="170"
                >
                  <template #default="{ row }">
                    <div class="teacher-cell">
                      <el-avatar :size="34">{{
                        row.teacherName.slice(-1)
                      }}</el-avatar>
                      <div>
                        <b>{{ row.teacherName }}</b
                        ><small>{{ row.employeeNo }}</small>
                      </div>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="metricScores"
                  label="教学质量六维数据"
                  align="center"
                >
                  <el-table-column
                    prop="metricScores"
                    v-for="item in qualityMetricMeta"
                    :key="item.key"
                    :label="item.shortLabel"
                    width="92"
                    align="center"
                  >
                    <template #default="{ row }">
                      <button
                        v-if="
                          item.key === 'collaboration' &&
                          row.metricScores[item.key] === null &&
                          canManage
                        "
                        class="score-button score-missing"
                        @click="openCollaboration(row as EvaluationRecord)"
                      >
                        待评分
                      </button>
                      <el-tooltip
                        v-else-if="row.metricScores[item.key] === null"
                        :content="
                          metricScoreHint(row as EvaluationRecord, item.key)
                        "
                        placement="top"
                        :show-after="250"
                      >
                        <button
                          class="score-button score-missing"
                          :aria-label="`${item.shortLabel}：${metricScoreText(row as EvaluationRecord, item.key)}，查看说明`"
                          @click="openDetail(row as EvaluationRecord)"
                        >
                          {{
                            metricScoreText(row as EvaluationRecord, item.key)
                          }}
                        </button>
                      </el-tooltip>
                      <span
                        v-else
                        class="score-value"
                        :class="scoreClass(row.metricScores[item.key])"
                        >{{ formatScore(row.metricScores[item.key]) }}</span
                      >
                    </template>
                  </el-table-column>
                </el-table-column>
                <el-table-column
                  prop="teachingQualityScore"
                  label="综合结果"
                  align="center"
                >
                  <el-table-column
                    prop="teachingQualityScore"
                    label="教学质量"
                    width="100"
                    align="center"
                  >
                    <template #default="{ row }">
                      <strong class="total-score">{{
                        formatScore(row.teachingQualityScore)
                      }}</strong>
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="attendance"
                    label="教师考勤"
                    width="92"
                    align="center"
                  >
                    <template #default="{ row }">{{
                      row.attendance.score.toFixed(1)
                    }}</template>
                  </el-table-column>
                  <el-table-column
                    prop="employment"
                    label="就业贡献"
                    width="96"
                    align="center"
                  >
                    <template #default="{ row }">
                      <span v-if="row.employment.applicable">{{
                        row.employment.score === null
                          ? "暂无数据"
                          : formatScore(row.employment.score)
                      }}</span>
                      <el-tooltip v-else content="当前岗位不承担毕业生就业归属">
                        <el-tag type="info" size="small">不适用</el-tag>
                      </el-tooltip>
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="performanceScore"
                    label="绩效辅助"
                    width="100"
                    align="center"
                  >
                    <template #default="{ row }">
                      <strong class="performance-score">{{
                        formatScore(row.performanceScore)
                      }}</strong>
                    </template>
                  </el-table-column>
                </el-table-column>
                <el-table-column
                  prop="level"
                  label="等级 / 排名"
                  width="130"
                  align="center"
                >
                  <template #default="{ row }">
                    <el-tag :type="levelTagType(row.level)" effect="light">
                      {{ row.level }} {{ levelLabel(row.level) }}
                    </el-tag>
                    <small class="rank-text">
                      系部 {{ row.departmentRank || "—" }} · 全校
                      {{ row.schoolRank || "—" }}
                    </small>
                  </template>
                </el-table-column>
                <el-table-column label="数据完整度" width="118" align="center">
                  <template #default="{ row }">
                    <el-progress
                      :percentage="row.completeness"
                      :status="row.completeness === 100 ? 'success' : 'warning'"
                      :stroke-width="7"
                    />
                  </template>
                </el-table-column>
                <el-table-column
                  fixed="right"
                  label="操作"
                  width="180"
                  align="center"
                >
                  <template #default="{ row }">
                    <el-button
                      data-action="view"
                      link
                      type="primary"
                      :icon="View"
                      @click="openDetail(row as EvaluationRecord)"
                      >详情</el-button
                    >
                    <el-button
                      data-action="edit"
                      v-if="canManage && selectedTask?.status === 'pending'"
                      link
                      :icon="EditPen"
                      @click="openCollaboration(row as EvaluationRecord)"
                      >工作配合评分</el-button
                    >
                  </template>
                </el-table-column>

                <template #list-actions
                  ><div class="hero-actions">
                    <el-button
                      data-action="primary"
                      :icon="RefreshRight"
                      plain
                      @click="restoreDemoData"
                    >
                      重新加载服务端数据
                    </el-button>
                  </div>
                  <el-button
                    data-list-action="export"
                    :icon="Download"
                    @click="exportCurrentTask"
                    >导出评估结果</el-button
                  >
                  <template v-if="selectedTask">
                    <el-button
                      data-action="primary"
                      v-if="
                        canAggregate &&
                        ['draft', 'pending', 'aggregating'].includes(
                          selectedTask.status
                        )
                      "
                      type="success"
                      :icon="DataAnalysis"
                      :loading="selectedTask.status === 'aggregating'"
                      @click="handleAggregate(selectedTask)"
                      >汇总数据</el-button
                    >
                    <el-button
                      data-action="success"
                      v-if="canPublish && selectedTask.status === 'pending'"
                      type="primary"
                      :icon="CircleCheck"
                      @click="handlePublish(selectedTask)"
                      >发布结果</el-button
                    >
                    <el-button
                      data-action="success"
                      v-if="canPublish && selectedTask.status === 'published'"
                      @click="handleArchive(selectedTask)"
                      >归档</el-button
                    >
                    <el-button
                      data-action="edit"
                      v-if="
                        canAggregate &&
                        ['draft', 'pending'].includes(selectedTask.status)
                      "
                      :icon="Setting"
                      @click="openTaskWeights(selectedTask)"
                    >
                      任务权重
                    </el-button>
                  </template></template
                >
                <template #list-pagination>
                  <ReListPagination
                    v-model:current-page="recordPagination.page"
                    v-model:page-size="recordPagination.pageSize"
                    :total="filteredRecords.length"
                  />
                </template>
              </ReListTable>
            </section>
          </section>
        </section>

        <section v-else-if="pageView === 'tasks'">
          <section class="workflow-strip">
            <div
              v-for="(step, index) in [
                '创建并汇总',
                '补录核对',
                '发布结果',
                '归档'
              ]"
              :key="step"
              class="workflow-step"
            >
              <span>{{ index + 1 }}</span
              ><b>{{ step }}</b>
            </div>
          </section>
          <section class="panel list-section">
            <el-form class="list-filters" :inline="true" :model="taskQuery">
              <el-form-item label="关键字"
                ><el-input
                  v-model="taskQuery.keyword"
                  clearable
                  placeholder="请输入任务名称 / 周期 / 范围"
              /></el-form-item>
              <el-form-item label="状态"
                ><el-select
                  v-model="taskQuery.status"
                  clearable
                  style="width: 150px"
                >
                  <el-option
                    v-for="(meta, status) in taskStatusMeta"
                    :key="status"
                    :label="meta.label"
                    :value="status"
                  /> </el-select
              ></el-form-item>
              <el-form-item
                ><el-button
                  data-list-query="search"
                  type="primary"
                  @click="searchList1"
                  >查询</el-button
                >
                <el-button
                  data-list-query="reset"
                  @click="
                    taskQuery.keyword = '';
                    taskQuery.status = '';
                  "
                  >重置</el-button
                ></el-form-item
              >
            </el-form>

            <ReListTable
              list-key="index-1"
              :list-refresh="loadPage"
              :data="filteredTasks"
              border
              stripe
              row-key="id"
            >
              <el-table-column prop="title" label="任务名称" min-width="280">
                <template #default="{ row }">
                  <div class="task-title-cell">
                    <b>{{ row.title }}</b
                    ><small v-if="row.remark">{{ row.remark }}</small>
                  </div>
                </template>
              </el-table-column>
              <el-table-column
                prop="periodLabel"
                label="评估周期"
                width="210"
              />
              <el-table-column
                prop="orgName"
                label="归属机构"
                min-width="140"
              />
              <el-table-column
                prop="teacherIds"
                label="数据情况"
                width="150"
                align="center"
              >
                <template #default="{ row }">
                  <span>{{ row.teacherIds.length }} 位参与教师</span>
                  <small v-if="!taskRecordCount(row.id)" class="incomplete-text"
                    >尚未汇总结果</small
                  >
                  <small
                    v-if="taskIncompleteCount(row.id)"
                    class="incomplete-text"
                    >{{ taskIncompleteCount(row.id) }} 项待补齐</small
                  >
                  <small
                    v-else-if="taskRecordCount(row.id)"
                    class="complete-text"
                    >已汇总 {{ taskRecordCount(row.id) }} 人</small
                  >
                  <small
                    v-if="aggregationErrors[row.id]"
                    class="incomplete-text"
                    >最近一次汇总失败：{{ aggregationErrors[row.id] }}</small
                  >
                </template>
              </el-table-column>
              <el-table-column
                prop="status"
                label="状态"
                width="110"
                align="center"
              >
                <template #default="{ row }">
                  <el-tag :type="statusMeta(row.status).type">{{
                    statusMeta(row.status).label
                  }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="aggregatedAt" label="汇总时间" width="175">
                <template #default="{ row }">{{
                  formatDateTime(row.aggregatedAt, "尚未汇总")
                }}</template>
              </el-table-column>
              <el-table-column label="操作" min-width="330" fixed="right">
                <template #default="{ row }">
                  <el-button
                    data-action="view"
                    link
                    type="primary"
                    :icon="View"
                    @click="viewTaskResults(row as EvaluationTask)"
                    >查看评估</el-button
                  >
                  <el-button
                    data-action="edit"
                    v-if="
                      canAggregate && ['draft', 'pending'].includes(row.status)
                    "
                    link
                    :icon="Setting"
                    @click="openTaskWeights(row as EvaluationTask)"
                    >权重</el-button
                  >
                  <el-button
                    data-action="edit"
                    data-list-action="edit"
                    v-if="canManage && row.status === 'draft'"
                    link
                    @click="openEditTask(row as EvaluationTask)"
                    >编辑</el-button
                  >
                  <el-button
                    data-action="primary"
                    v-if="
                      ['draft', 'pending'].includes(row.status) && canAggregate
                    "
                    link
                    type="success"
                    @click="handleAggregate(row as EvaluationTask)"
                    >汇总数据</el-button
                  >
                  <el-button
                    data-action="success"
                    v-if="row.status === 'pending' && canPublish"
                    link
                    type="success"
                    @click="handlePublish(row as EvaluationTask)"
                    >发布</el-button
                  >
                  <el-button
                    data-action="success"
                    v-if="row.status === 'published' && canPublish"
                    link
                    @click="handleArchive(row as EvaluationTask)"
                    >归档</el-button
                  >
                  <el-button
                    data-list-action="delete"
                    v-if="canManage && row.status === 'draft'"
                    link
                    type="danger"
                    @click="handleDeleteTask(row as EvaluationTask)"
                    >删除</el-button
                  >
                </template>
              </el-table-column>

              <template #list-actions
                ><div class="hero-actions">
                  <el-button
                    data-action="primary"
                    :icon="RefreshRight"
                    plain
                    @click="restoreDemoData"
                  >
                    重新加载服务端数据
                  </el-button>
                  <el-button
                    data-list-action="create"
                    v-if="canManage"
                    type="primary"
                    :icon="Plus"
                    @click="openCreateTask"
                  >
                    新建评估任务
                  </el-button>
                </div>
                <el-button
                  v-if="canManage"
                  :icon="Setting"
                  @click="openConfiguration"
                  >指标配置</el-button
                ></template
              >
            </ReListTable>
          </section>
        </section>

        <section v-else-if="pageView === 'config' && canManage">
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="此处维护新建任务的默认权重"
            description="新任务会复制一份独立权重快照；已创建任务和已发布结果不会随默认配置变化。"
          />

          <section class="config-grid">
            <article class="panel weight-panel">
              <div class="panel-heading compact">
                <div>
                  <h2>教学质量六维权重</h2>
                  <p>六项指标共同计算教学质量综合分。</p>
                </div>
                <div
                  class="weight-total"
                  :class="{ invalid: globalQualityTotal !== 100 }"
                >
                  合计 <strong>{{ globalQualityTotal }}%</strong>
                </div>
              </div>
              <div class="weight-list">
                <div
                  v-for="item in qualityMetricMeta"
                  :key="item.key"
                  class="weight-row"
                >
                  <div>
                    <b>{{ item.label }}</b
                    ><small>{{ item.source }}</small>
                  </div>
                  <el-input-number
                    v-model="globalConfigForm.qualityWeights[item.key]"
                    :min="0"
                    :max="100"
                    :step="5"
                    controls-position="right"
                  />
                  <span>%</span>
                </div>
              </div>
            </article>
            <article class="panel weight-panel">
              <div class="panel-heading compact">
                <div>
                  <h2>绩效辅助权重</h2>
                  <p>用于生成绩效考核辅助分，不替代最终绩效认定。</p>
                </div>
                <div
                  class="weight-total"
                  :class="{ invalid: globalPerformanceTotal !== 100 }"
                >
                  合计 <strong>{{ globalPerformanceTotal }}%</strong>
                </div>
              </div>
              <div class="weight-list performance-list">
                <div
                  v-for="item in performanceMetricMeta"
                  :key="item.key"
                  class="weight-row"
                >
                  <div>
                    <b>{{ item.label }}</b
                    ><small>{{ item.description }}</small>
                  </div>
                  <el-input-number
                    v-model="globalConfigForm.performanceWeights[item.key]"
                    :min="0"
                    :max="100"
                    :step="5"
                    controls-position="right"
                  />
                  <span>%</span>
                </div>
              </div>
              <el-alert
                class="employment-note"
                type="warning"
                :closable="false"
                title="就业指标不适用时，按教学质量与教师考勤的剩余权重比例折算至 100%。"
              />
              <div class="config-actions">
                <el-button data-action="warning" @click="restoreDefaultWeights"
                  >恢复建议权重</el-button
                >
                <el-button
                  data-action="primary"
                  type="primary"
                  @click="submitGlobalConfig"
                  >保存默认配置</el-button
                >
              </div>
              <small class="updated-at"
                >上次保存：{{ teachingQualityState.config.updatedAt }}</small
              >
            </article>
          </section>

          <section class="panel source-panel list-section">
            <ReListTable
              list-key="index-2"
              list-local
              :data="qualityMetricMeta"
              border
            >
              <el-table-column prop="label" label="指标" width="170" />
              <el-table-column prop="source" label="数据来源" width="180" />
              <el-table-column
                prop="description"
                label="评分口径"
                min-width="380"
              />
              <el-table-column
                prop="manual"
                label="采集方式"
                width="120"
                align="center"
              >
                <template #default="{ row }">
                  <el-tag :type="row.manual ? 'warning' : 'success'">{{
                    row.manual ? "人工补录" : "自动汇总"
                  }}</el-tag>
                </template>
              </el-table-column>

              <template #list-actions
                ><div class="hero-actions">
                  <el-button
                    data-action="primary"
                    :icon="RefreshRight"
                    plain
                    @click="restoreDemoData"
                  >
                    重新加载服务端数据
                  </el-button>
                  <el-button @click="backToTasks">返回任务管理</el-button>
                </div>
              </template>
            </ReListTable>
          </section>
        </section>
      </section>

      <el-drawer v-model="detailVisible" title="教学质量评估详情" size="78%">
        <template v-if="detailRecord && selectedTask">
          <section class="detail-header">
            <div class="detail-person">
              <el-avatar :size="54">{{
                detailRecord.teacherName.slice(-1)
              }}</el-avatar>
              <div>
                <h2>{{ detailRecord.teacherName }}</h2>
                <p>
                  {{ detailRecord.employeeNo }} ·
                  {{ detailRecord.department }} ·
                  {{ detailRecord.subject }}
                </p>
              </div>
            </div>
            <div class="detail-score-block">
              <span>教学质量</span
              ><strong>{{
                formatScore(detailRecord.teachingQualityScore)
              }}</strong
              ><el-tag :type="levelTagType(detailRecord.level)"
                >{{ detailRecord.level }}
                {{ levelLabel(detailRecord.level) }}</el-tag
              >
            </div>
            <div class="detail-score-block performance">
              <span>绩效辅助</span
              ><strong>{{ formatScore(detailRecord.performanceScore) }}</strong
              ><small>仅作数据支撑</small>
            </div>
          </section>

          <el-alert
            v-if="detailRecord.alerts.length"
            type="warning"
            :closable="false"
            show-icon
            :title="detailRecord.alerts.join('；')"
          />

          <h3 class="detail-section-title">教学质量六维明细</h3>
          <section class="metric-detail-grid">
            <article
              v-for="item in qualityMetricMeta"
              :key="item.key"
              class="metric-card"
            >
              <div class="metric-card-top">
                <div>
                  <span>{{ item.label }}</span
                  ><small>{{
                    detailRecord.sourceSnapshots[item.key].source
                  }}</small>
                </div>
                <strong
                  :class="scoreClass(detailRecord.metricScores[item.key])"
                  >{{ metricScoreText(detailRecord, item.key) }}</strong
                >
              </div>
              <div class="contribution">
                <span
                  >任务权重 {{ selectedTask.qualityWeights[item.key] }}%</span
                ><b
                  >贡献
                  {{
                    metricContribution(detailRecord, selectedTask, item.key) ??
                    "—"
                  }}
                  分</b
                >
              </div>
              <p>
                {{
                  detailRecord.metricScores[item.key] === null
                    ? metricScoreHint(detailRecord, item.key)
                    : detailRecord.sourceSnapshots[item.key].summary
                }}
              </p>
              <footer>
                <span
                  >样本
                  {{ detailRecord.sourceSnapshots[item.key].sampleSize }}</span
                ><span
                  >更新
                  {{ detailRecord.sourceSnapshots[item.key].updatedAt }}</span
                >
              </footer>
            </article>
          </section>

          <h3 class="detail-section-title">绩效辅助数据</h3>
          <section class="performance-detail-grid">
            <article class="performance-card">
              <div>
                <span>教师考勤</span
                ><strong>{{ detailRecord.attendance.score }}</strong>
              </div>
              <p>{{ detailRecord.attendance.summary }}</p>
              <el-tag type="info"
                >权重 {{ selectedTask.performanceWeights.attendance }}%</el-tag
              >
            </article>
            <article class="performance-card">
              <div>
                <span>就业贡献</span
                ><strong>{{
                  detailRecord.employment.applicable
                    ? detailRecord.employment.score === null
                      ? "暂无数据"
                      : formatScore(detailRecord.employment.score)
                    : "不适用"
                }}</strong>
              </div>
              <p>{{ detailRecord.employment.summary }}</p>
              <el-tag
                :type="detailRecord.employment.applicable ? 'success' : 'info'"
                >{{ detailRecord.employment.role }}</el-tag
              >
            </article>
          </section>

          <section class="formula-box">
            <h3>计算说明</h3>
            <p>
              <b>教学质量：</b
              >{{ teachingFormula(detailRecord, selectedTask) }} ＝
              <strong>{{
                formatScore(detailRecord.teachingQualityScore)
              }}</strong>
            </p>
            <p>
              <b>绩效辅助：</b
              >{{ performanceFormula(detailRecord, selectedTask) }} ＝
              <strong>{{ formatScore(detailRecord.performanceScore) }}</strong>
            </p>
          </section>
          <section class="suggestion-box">
            <h3>改进建议</h3>
            <ul>
              <li v-for="item in detailRecord.suggestions" :key="item">
                {{ item }}
              </li>
            </ul>
          </section>
        </template>
      </el-drawer>

      <el-dialog
        v-model="collaborationVisible"
        title="平时工作配合评分"
        width="560px"
      >
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="该指标由教务科人工评价，保存后将自动重新计算综合分和排名。"
        />
        <el-descriptions
          v-if="collaborationRecord"
          :column="2"
          border
          class="dialog-descriptions"
        >
          <el-descriptions-item label="教师">{{
            collaborationRecord.teacherName
          }}</el-descriptions-item>
          <el-descriptions-item label="系部">{{
            collaborationRecord.department
          }}</el-descriptions-item>
        </el-descriptions>
        <el-form ref="collaborationFormRef" label-width="92px">
          <el-form-item label="评价得分" required
            ><el-input-number
              v-model="collaborationForm.score"
              :min="0"
              :max="100"
              :precision="1"
            /><span class="unit-text">分</span></el-form-item
          >
          <el-form-item label="评价说明" required
            ><el-input
              v-model="collaborationForm.remark"
              type="textarea"
              :rows="4"
              maxlength="300"
              show-word-limit
              placeholder="说明材料提交、会议参与、临时任务及跨部门协作情况"
          /></el-form-item>
        </el-form>
        <template #footer
          ><el-button
            data-action="neutral"
            @click="collaborationVisible = false"
            >取消</el-button
          ><el-button
            data-action="warning"
            type="primary"
            @click="submitCollaboration"
            >保存并重新计算</el-button
          ></template
        >
      </el-dialog>

      <el-dialog
        v-model="taskFormVisible"
        :title="editingTaskId ? '编辑评估任务' : '新建评估任务'"
        width="680px"
        :close-on-click-modal="!taskSaving"
        :close-on-press-escape="!taskSaving"
        :show-close="!taskSaving"
      >
        <el-alert
          v-if="!editingTaskId"
          type="info"
          :closable="false"
          title="新任务将复制当前默认权重，之后可在任务中单独调整。"
        />
        <el-form
          ref="taskFormRef"
          :model="taskForm"
          label-width="100px"
          class="task-form"
        >
          <el-form-item label="任务名称" required
            ><el-input v-model="taskForm.title" maxlength="80"
          /></el-form-item>
          <el-row :gutter="16"
            ><el-col :span="10"
              ><el-form-item label="评估类型" required
                ><el-select v-model="taskForm.periodType" style="width: 100%"
                  ><el-option label="学期评估" value="semester" /><el-option
                    label="学年评估"
                    value="academicYear" /></el-select></el-form-item></el-col
            ><el-col :span="14"
              ><el-form-item label="评估周期" required
                ><el-input
                  v-model="taskForm.periodLabel"
                  placeholder="如：2026—2027 学年第一学期" /></el-form-item></el-col
          ></el-row>
          <el-form-item label="归属机构" required
            ><el-select v-model="taskForm.orgId" style="width: 100%"
              ><el-option
                v-for="org in organizationOptions"
                :key="org.value"
                :label="org.label"
                :value="org.value" /></el-select
          ></el-form-item>
          <el-form-item label="指定教师"
            ><el-select
              v-model="taskForm.teacherIds"
              multiple
              collapse-tags
              collapse-tags-tooltip
              clearable
              style="width: 100%"
              placeholder="不选择则包含范围内全部在岗任课教师"
              ><el-option
                v-for="teacher in availableTeachers"
                :key="teacher.id"
                :label="`${teacher.name} · ${teacher.subject}`"
                :value="teacher.id" /></el-select
          ></el-form-item>
          <el-form-item label="任务说明"
            ><el-input
              v-model="taskForm.remark"
              type="textarea"
              :rows="3"
              maxlength="300"
              show-word-limit
          /></el-form-item>
        </el-form>
        <template #footer
          ><el-button
            data-action="neutral"
            :disabled="taskSaving"
            @click="taskFormVisible = false"
            >取消</el-button
          ><el-button
            data-action="primary"
            type="primary"
            :loading="taskSaving"
            @click="submitTask"
            >{{
              editingTaskId
                ? "保存修改"
                : canAggregate
                  ? "创建并汇总"
                  : "创建任务"
            }}</el-button
          ></template
        >
      </el-dialog>

      <el-dialog
        v-model="taskWeightVisible"
        title="调整任务权重快照"
        width="780px"
      >
        <el-alert
          type="warning"
          :closable="false"
          title="任务发布后权重将冻结；此处修改不会影响全局默认配置。"
        />
        <div class="dialog-weight-grid">
          <section>
            <div class="dialog-weight-title">
              <b>教学质量权重</b
              ><span :class="{ invalid: taskQualityTotal !== 100 }"
                >合计 {{ taskQualityTotal }}%</span
              >
            </div>
            <div
              v-for="item in qualityMetricMeta"
              :key="item.key"
              class="dialog-weight-row"
            >
              <span>{{ item.shortLabel }}</span
              ><el-input-number
                v-model="taskWeightForm.qualityWeights[item.key]"
                :min="0"
                :max="100"
                :step="5"
                controls-position="right"
              /><small>%</small>
            </div>
          </section>
          <section>
            <div class="dialog-weight-title">
              <b>绩效辅助权重</b
              ><span :class="{ invalid: taskPerformanceTotal !== 100 }"
                >合计 {{ taskPerformanceTotal }}%</span
              >
            </div>
            <div
              v-for="item in performanceMetricMeta"
              :key="item.key"
              class="dialog-weight-row"
            >
              <span>{{ item.label }}</span
              ><el-input-number
                v-model="taskWeightForm.performanceWeights[item.key]"
                :min="0"
                :max="100"
                :step="5"
                controls-position="right"
              /><small>%</small>
            </div>
          </section>
        </div>
        <template #footer
          ><el-button data-action="neutral" @click="taskWeightVisible = false"
            >取消</el-button
          ><el-button
            data-action="primary"
            type="primary"
            @click="saveTaskWeights"
            >保存任务权重</el-button
          ></template
        >
      </el-dialog>
    </div>
  </ReListPresentation>
</template>

<style scoped lang="scss">
.quality-page {
  --quality-primary: #2563eb;
  --quality-ink: #172033;

  min-height: 100%;
  color: var(--quality-ink);
}

.quality-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24px 28px;
  margin-bottom: 16px;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(
      circle at 82% 18%,
      rgb(255 255 255 / 18%) 0 90px,
      transparent 91px
    ),
    linear-gradient(120deg, #123a77 0%, #1759a8 48%, #1787a2 100%);
  border-radius: 14px;
  box-shadow: 0 12px 30px rgb(26 75 145 / 18%);

  h1 {
    margin: 8px 0 6px;
    font-size: 24px;
    letter-spacing: 0.5px;
  }

  p {
    max-width: 760px;
    margin: 0;
    line-height: 1.7;
    color: rgb(255 255 255 / 78%);
  }

  .el-button.is-plain {
    color: #fff;
    background: rgb(255 255 255 / 10%);
    border-color: rgb(255 255 255 / 36%);
  }
}

.hero-kicker,
.tab-label {
  display: inline-flex;
  gap: 7px;
  align-items: center;
}

.hero-kicker {
  font-size: 13px;
  color: #bfe8ff;
  letter-spacing: 1px;
}

.hero-kicker :deep(svg),
.tab-label :deep(svg) {
  width: 16px;
  height: 16px;
}

.hero-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 10px;
  margin-left: 24px;
}

.quality-tabs :deep(.el-tabs__header) {
  padding: 0 18px;
  margin: 0;
  background: var(--el-bg-color);
  border-radius: 12px 12px 0 0;
}

.quality-tabs :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
}

.quality-tabs :deep(.el-tabs__item) {
  height: 54px;
  font-weight: 600;
}

.quality-tabs :deep(.el-tabs__content) {
  padding-top: 16px;
  overflow: visible;
}

.context-bar,
.panel,
.workflow-strip {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.context-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  margin-bottom: 14px;
  flex-wrap: wrap;
  gap: 12px;
}

.context-bar > div,
.context-meta,
.task-option {
  display: flex;
  gap: 12px;
  align-items: center;
}

.context-label {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.context-meta {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.task-option {
  justify-content: space-between;
  width: 330px;
}

.data-alert {
  margin-bottom: 14px;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 14px;
}

.stat-card {
  display: flex;
  gap: 14px;
  align-items: center;
  min-height: 92px;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  box-shadow: 0 4px 14px rgb(31 55 88 / 4%);
}

.stat-card .stat-icon {
  display: grid;
  flex: 0 0 42px;
  place-items: center;
  width: 42px;
  height: 42px;
  color: var(--stat-color);
  background: color-mix(in srgb, var(--stat-color) 12%, transparent);
  border-radius: 12px;
}

.stat-card .stat-icon :deep(svg) {
  width: 20px;
  height: 20px;
}

.stat-card span {
  display: block;
  margin-bottom: 5px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.stat-card strong {
  font-size: 24px;
  line-height: 1;
  color: var(--quality-ink);
}

.stat-card small {
  margin-left: 4px;
  color: var(--el-text-color-secondary);
}

.stat-blue {
  --stat-color: #2563eb;
}

.stat-cyan {
  --stat-color: #0891b2;
}

.stat-green {
  --stat-color: #16a34a;
}

.stat-purple {
  --stat-color: #7c3aed;
}

.stat-orange {
  --stat-color: #ea580c;
}

.panel {
  padding: 18px;
}

.panel + .panel {
  margin-top: 16px;
}

.panel-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 16px;
}

.panel-heading h2 {
  margin: 0 0 5px;
  font-size: 17px;
}

.panel-heading p {
  margin: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.panel-heading.compact {
  align-items: center;
}

.filter-form {
  padding: 12px 12px 0;
  margin-bottom: 14px;
  background: var(--el-fill-color-lighter);
  border-radius: 9px;
}

.teacher-cell,
.two-line,
.task-title-cell {
  display: flex;
}

.teacher-cell {
  gap: 9px;
  align-items: center;
}

.teacher-cell .el-avatar {
  color: #1e4f91;
  background: #dcecff;
}

.teacher-cell div,
.two-line,
.task-title-cell {
  flex-direction: column;
}

.teacher-cell small,
.two-line small,
.task-title-cell small {
  margin-top: 3px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.score-value,
.score-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 48px;
  min-height: 26px;
  padding: 0 7px;
  font-weight: 600;
  border-radius: 7px;
}

.score-button {
  cursor: pointer;
  border: 1px dashed currentcolor;
}

.score-excellent {
  color: #15803d;
  background: #effbf3;
}

.score-good {
  color: #1d4ed8;
  background: #eff6ff;
}

.score-pass {
  color: #a16207;
  background: #fffbeb;
}

.score-risk {
  color: #c2410c;
  background: #fff3ed;
}

.score-missing {
  color: #d97706;
  background: #fff7e6;
}

.total-score {
  font-size: 17px;
  color: #1858a8;
}

.performance-score {
  font-size: 17px;
  color: #6d3cc4;
}

.rank-text {
  display: block;
  margin-top: 6px;
  color: var(--el-text-color-secondary);
}

.workflow-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  padding: 18px;
  margin-bottom: 16px;
}

.workflow-step {
  position: relative;
  display: flex;
  gap: 9px;
  align-items: center;
  justify-content: center;
  color: #365375;
}

.workflow-step:not(:last-child)::after {
  position: absolute;
  right: -12%;
  width: 24%;
  height: 1px;
  content: "";
  background: #bdd3ec;
}

.workflow-step span {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  color: #fff;
  background: #2c6fbb;
  border-radius: 50%;
}

.workflow-step b {
  font-size: 14px;
}

.incomplete-text,
.complete-text {
  display: block;
  margin-top: 4px;
}

.incomplete-text {
  color: #d97706;
}

.complete-text {
  color: #16a34a;
}

.config-grid {
  display: grid;
  grid-template-columns: 1.05fr 0.95fr;
  gap: 16px;
  margin: 16px 0;
}

.weight-total {
  font-size: 13px;
  color: #15803d;
}

.weight-total.invalid,
.dialog-weight-title .invalid {
  color: #dc2626;
}

.weight-total strong {
  font-size: 17px;
}

.weight-list {
  display: grid;
  gap: 10px;
}

.weight-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 130px 16px;
  gap: 8px;
  align-items: center;
  padding: 10px 12px;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.weight-row div {
  display: flex;
  flex-direction: column;
}

.weight-row b {
  font-size: 14px;
}

.weight-row small {
  margin-top: 3px;
  color: var(--el-text-color-secondary);
}

.performance-list .weight-row {
  min-height: 72px;
}

.employment-note {
  margin-top: 12px;
}

.config-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.updated-at {
  display: block;
  margin-top: 9px;
  color: var(--el-text-color-secondary);
  text-align: right;
}

.source-panel,
.grade-panel {
  margin-top: 16px;
}

.grade-rules {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
}

.grade-rule {
  position: relative;
  display: grid;
  gap: 4px;
  padding: 14px 14px 14px 20px;
  overflow: hidden;
  background: var(--el-fill-color-lighter);
  border-radius: 9px;
}

.grade-rule::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 5px;
  content: "";
  background: var(--grade-color);
}

.grade-rule strong {
  font-size: 22px;
  color: var(--grade-color);
}

.grade-rule span {
  font-weight: 600;
}

.grade-rule small {
  color: var(--el-text-color-secondary);
}

.detail-header {
  display: grid;
  grid-template-columns: minmax(300px, 1fr) 180px 180px;
  gap: 16px;
  align-items: center;
  padding: 18px;
  margin-bottom: 16px;
  background: linear-gradient(120deg, #f3f8ff, #eef9fb);
  border: 1px solid #dbe9f7;
  border-radius: 12px;
}

.detail-person {
  display: flex;
  gap: 13px;
  align-items: center;
}

.detail-person h2 {
  margin: 0 0 5px;
}

.detail-person p {
  margin: 0;
  color: #64748b;
}

.detail-score-block {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 5px 10px;
  align-items: center;
  padding-left: 18px;
  border-left: 1px solid #c9dced;
}

.detail-score-block span {
  color: #64748b;
}

.detail-score-block strong {
  font-size: 30px;
  color: #1858a8;
}

.detail-score-block .el-tag,
.detail-score-block small {
  grid-column: 1 / 3;
}

.detail-score-block.performance strong {
  color: #6d3cc4;
}

.detail-section-title {
  margin: 22px 0 12px;
  font-size: 16px;
}

.metric-detail-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.metric-card,
.performance-card {
  padding: 15px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.metric-card-top,
.metric-card-top > div,
.performance-card > div {
  display: flex;
}

.metric-card-top {
  align-items: flex-start;
  justify-content: space-between;
}

.metric-card-top > div {
  flex-direction: column;
}

.metric-card-top small {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
}

.metric-card-top > strong {
  font-size: 24px;
}

.contribution {
  display: flex;
  justify-content: space-between;
  padding: 8px 0;
  margin-top: 12px;
  font-size: 12px;
  border-top: 1px dashed var(--el-border-color);
  border-bottom: 1px dashed var(--el-border-color);
}

.metric-card p {
  min-height: 42px;
  margin: 10px 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-regular);
}

.metric-card footer {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.performance-detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.performance-card > div {
  align-items: center;
  justify-content: space-between;
}

.performance-card strong {
  font-size: 25px;
  color: #254f84;
}

.performance-card p {
  line-height: 1.6;
  color: var(--el-text-color-regular);
}

.formula-box,
.suggestion-box {
  padding: 16px 18px;
  margin-top: 16px;
  background: var(--el-fill-color-lighter);
  border-radius: 10px;
}

.formula-box h3,
.suggestion-box h3 {
  margin: 0 0 10px;
  font-size: 15px;
}

.formula-box p {
  margin: 7px 0;
  line-height: 1.7;
  color: var(--el-text-color-regular);
}

.suggestion-box ul {
  padding-left: 20px;
  margin: 0;
}

.suggestion-box li {
  margin: 6px 0;
}

.dialog-descriptions {
  margin: 14px 0;
}

.task-form {
  margin-top: 16px;
}

.unit-text {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
}

.dialog-weight-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
  margin-top: 18px;
}

.dialog-weight-grid section {
  padding: 14px;
  background: var(--el-fill-color-lighter);
  border-radius: 10px;
}

.dialog-weight-title,
.dialog-weight-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.dialog-weight-title {
  padding-bottom: 10px;
  margin-bottom: 6px;
  border-bottom: 1px solid var(--el-border-color);
}

.dialog-weight-row {
  gap: 8px;
  min-height: 44px;
}

.dialog-weight-row > span {
  flex: 1;
}

.dialog-weight-row small {
  width: 12px;
}

@media (width <= 1280px) {
  .stat-grid {
    grid-template-columns: repeat(3, 1fr);
  }

  .metric-detail-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}

@media (width <= 900px) {
  .quality-hero,
  .context-bar {
    flex-direction: column;
    gap: 16px;
    align-items: flex-start;
  }

  .hero-actions {
    margin-left: 0;
  }

  .stat-grid,
  .config-grid,
  .grade-rules {
    grid-template-columns: 1fr 1fr;
  }

  .workflow-strip {
    grid-template-columns: 1fr;
    gap: 10px;
  }

  .workflow-step {
    justify-content: flex-start;
  }

  .workflow-step::after {
    display: none;
  }

  .detail-header {
    grid-template-columns: 1fr;
  }

  .detail-score-block {
    padding: 10px 0 0;
    border-top: 1px solid #c9dced;
    border-left: 0;
  }
}
</style>
