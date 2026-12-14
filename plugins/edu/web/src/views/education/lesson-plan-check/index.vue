<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox, ElTree, type UploadUserFile } from "element-plus";
import { MagicStick } from "@element-plus/icons-vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  createLessonPlanTask,
  deleteLessonPlanTask,
  downloadLessonPlanAttachment,
  getLessonPlanOptions,
  getLessonPlanTask,
  listLessonPlanRequirements,
  listLessonPlanTasks,
  publishLessonPlanTask,
  rejectLessonPlan,
  submitLessonPlan,
  updateLessonPlanTask,
  type LessonPlanOptions,
  type LessonPlanRequirement,
  type LessonPlanTask,
  type TeacherNode,
  type TeacherSummary,
} from "@plugins/edu/web/src/api/eduLessonPlanCheck";
import RichTextEditor from "./components/RichTextEditor.vue";
import LessonPlanSheet from "./components/LessonPlanSheet.vue";
import type { LessonPlan } from "./mock";

defineOptions({ name: "EduLessonPlanCheck" });

const loading = ref(false);
let taskSequence = 0;
const detailLoading = ref(false);
const detailError = ref("");
let detailSequence = 0;
let detailFlight:
  { key: string; sequence: number; promise: Promise<void> } | undefined;
const tasks = ref<LessonPlanTask[]>([]);
const taskTotal = ref(0);
const taskPage = ref(1);
const taskPageSize = ref(20);
const taskQuery = reactive({ month: "", status: "" });
const viewingTask = ref(false);

async function openTask(row: LessonPlanTask) {
  viewingTask.value = true;
  selectedTaskId.value = row.id;
  await loadDetail();
}

async function backToTasks() {
  viewingTask.value = false;
  teacherDetailVisible.value = false;
  await loadTasks();
}

async function editTask(row: LessonPlanTask) {
  try {
    const result = await getLessonPlanTask(row.id);
    openEdit(result.data);
  } catch (error) {
    message(getHttpErrorMessage(error, "读取任务失败，请稍后重试"), { type: "error" });
  }
}

function searchTasks() {
  taskPage.value = 1;
  return refreshTasks();
}

function resetTasks() {
  taskQuery.month = "";
  taskQuery.status = "";
  return searchTasks();
}
const selectedTaskId = ref("");
const selectedTask = ref<LessonPlanTask & { teachers: TeacherSummary[] }>();
const requirements = ref<LessonPlanRequirement[]>([]);
const requirementTotal = ref(0);
const requirementPage = ref(1);
const requirementPageSize = ref(20);
const teacherFilter = ref("");
const statusFilter = ref("");
const teacherDetailVisible = ref(false);
const teacherDetailLoading = ref(false);
const activeTeacher = ref<TeacherSummary>();
const teacherRequirements = ref<LessonPlanRequirement[]>([]);
const teacherRequirementTotal = ref(0);
const teacherRequirementPage = ref(1);
const teacherRequirementPageSize = ref(10);
const teacherRequirementStatus = ref("");
const teacherSummaryKeyword = ref("");
const teacherSummaryPage = ref(1);
const teacherSummaryPageSize = ref(20);
const options = ref<LessonPlanOptions>({
  teacherTree: [],
  teacherIds: [],
  canManage: false,
  canSubmit: false,
  canReview: false,
});
const taskVisible = ref(false);
const savingTask = ref(false);
const editingTaskId = ref("");
const teacherTreeRef = ref<InstanceType<typeof ElTree>>();
const teacherKeyword = ref("");
const teacherOrgId = ref("");
const availableTeacherTree = computed(() => options.value.teacherTree.filter(
  (org) => !teacherOrgId.value || org.id === teacherOrgId.value,
));
const taskForm = reactive({
  month: new Date().toISOString().slice(0, 7),
  deadlineAt: "",
  teacherIds: [] as string[],
});
const uploadVisible = ref(false);
const uploading = ref(false);
const activeRequirement = ref<LessonPlanRequirement>();
const uploadFiles = ref<UploadUserFile[]>([]);
const uploadNote = ref("");
const rejectVisible = ref(false);
const rejecting = ref(false);
const rejectReason = ref("");
const generatorVisible = ref(false);
const generating = ref(false);
const generatorRequirement = ref<LessonPlanRequirement>();
const generatorPreviewVisible = ref(false);
const generatorPreviewPlan = ref<LessonPlan>();

function blankGeneratorPlan(row?: LessonPlanRequirement): LessonPlan {
  const month =
    selectedTask.value?.month || new Date().toISOString().slice(0, 7);
  const [year, monthNumber] = month.split("-").map(Number);
  const schoolYearStart = monthNumber >= 9 ? year : year - 1;
  const weekdays = [
    "",
    "星期一",
    "星期二",
    "星期三",
    "星期四",
    "星期五",
    "星期六",
    "星期日",
  ];
  return {
    id: row?.id || "",
    taskId: selectedTaskId.value,
    month,
    schoolYear: `${schoolYearStart}—${schoolYearStart + 1}学年`,
    term: monthNumber >= 9 || monthNumber === 1 ? "第一学期" : "第二学期",
    teacherId: row?.teacherId || "",
    teacherName: row?.teacherName || "",
    department: row?.departmentName || "",
    courseName: row?.courseName || "",
    classNames: row?.className ? [row.className] : [],
    lessonDate: row?.lessonDate || "",
    weekNo: 1,
    weekday: row ? weekdays[row.weekday] || "" : "",
    sectionText: row?.slotName || "",
    hourText: row ? `${row.consecutivePeriods}课时` : "",
    topic: "",
    lessonType: "理论课",
    textbook: "",
    studentAnalysis: "",
    objectives: "",
    keyPoints: "",
    difficulties: "",
    methods: "讲授法、案例分析法、讨论法",
    processHtml: "",
    reflection: "",
    homework: "",
    status: "草稿",
    source: "电子教案",
    submittedAt: "",
    attachments: [],
    updatedAt: "",
    inspection: {
      result: "",
      inspector: "",
      inspectedAt: "",
      feedback: "",
      dueDate: "",
      checks: [],
      rectification: "",
      rectifiedAt: "",
      recheckResult: "",
      recheckedAt: "",
    },
  };
}

const generatorForm = reactive<LessonPlan>(blankGeneratorPlan());

const progress = computed(() =>
  selectedTask.value?.expectedCount
    ? Math.round(
        (selectedTask.value.submittedCount / selectedTask.value.expectedCount) *
          100,
      )
    : 0,
);
const managementView = computed(
  () => options.value.canManage || options.value.canReview,
);
const filteredTeacherSummaries = computed(() => {
  const keyword = teacherSummaryKeyword.value.trim().toLowerCase();
  const rows = selectedTask.value?.teachers || [];
  if (!keyword) return rows;
  return rows.filter((item) =>
    item.teacherName.toLowerCase().includes(keyword),
  );
});
const pagedTeacherSummaries = computed(() => {
  const start = (teacherSummaryPage.value - 1) * teacherSummaryPageSize.value;
  return filteredTeacherSummaries.value.slice(
    start,
    start + teacherSummaryPageSize.value,
  );
});
const selectedTeachers = computed(() => {
  const selected = new Set(taskForm.teacherIds);
  return options.value.teacherTree.flatMap((org) =>
    (org.children || [])
      .filter((teacher) => selected.has(teacher.id))
      .map((teacher) => ({
        ...teacher,
        orgName: org.label,
      })),
  );
});
function formatDateTime(value?: string | null) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}
function pickerDateTime(value: string) {
  const date = new Date(value);
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}
function formatSize(bytes: number) {
  return bytes < 1024 * 1024
    ? `${(bytes / 1024).toFixed(1)} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
function taskTag(status: string) {
  return status === "published"
    ? "primary"
    : status === "closed"
      ? "success"
      : "info";
}
function requirementTag(status: string) {
  return status === "submitted"
    ? "success"
    : status === "rejected"
      ? "danger"
      : "warning";
}

async function refreshTasks() {
  try {
    await loadTasks();
    if (viewingTask.value) await loadDetail();
  } catch (error) {
    message(getHttpErrorMessage(error, "刷新教案检查任务失败，请稍后重试"), { type: "error" });
  }
}

async function loadTasks() {
  const sequence = ++taskSequence;
  loading.value = true;
  try {
    const result = await listLessonPlanTasks({
      page: taskPage.value,
      page_size: taskPageSize.value,
      month: taskQuery.month || undefined,
      status_code: taskQuery.status || undefined,
    });
    if (sequence !== taskSequence) return;
    if (taskPage.value > 1 && !result.data.list.length) {
      taskPage.value = Math.max(1, Math.ceil(result.data.total / taskPageSize.value));
      return await loadTasks();
    }
    tasks.value = result.data.list;
    taskTotal.value = result.data.total;
  } finally {
    if (sequence === taskSequence) loading.value = false;
  }
}
async function loadDetail() {
  const id = selectedTaskId.value;
  if (!id) {
    ++detailSequence;
    detailFlight = undefined;
    detailLoading.value = false;
    selectedTask.value = undefined;
    requirements.value = [];
    return;
  }
  const key = JSON.stringify([
    id,
    managementView.value,
    requirementPage.value,
    requirementPageSize.value,
    teacherFilter.value,
    statusFilter.value,
  ]);
  if (detailFlight?.key === key) return detailFlight.promise;
  const sequence = ++detailSequence;
  detailLoading.value = true;
  detailError.value = "";
  selectedTask.value = undefined;
  const promise = Promise.resolve().then(async () => {
    try {
      const result = await getLessonPlanTask(id);
      if (sequence !== detailSequence) return;
      selectedTask.value = result.data;
      if (managementView.value) {
        if (activeTeacher.value) {
          activeTeacher.value = result.data.teachers.find(
            (item) => item.teacherId === activeTeacher.value?.teacherId,
          );
        }
        requirements.value = [];
        requirementTotal.value = 0;
        return;
      }
      const response = await listLessonPlanRequirements(id, {
        page: requirementPage.value,
        page_size: requirementPageSize.value,
        teacher_id: teacherFilter.value || undefined,
        status_code: statusFilter.value || undefined,
      });
      if (sequence !== detailSequence) return;
      requirements.value = response.data.list;
      requirementTotal.value = response.data.total;
    } catch (error) {
      if (sequence !== detailSequence) return;
      selectedTask.value = undefined;
      const text = getHttpErrorMessage(error, "读取任务详情失败");
      detailError.value = /timeout|超时/i.test(text)
        ? "课次数量计算等待超时，任务已保留，请点击重试，勿重复新建。"
        : text;
      message(detailError.value, { type: "error" });
    } finally {
      if (sequence === detailSequence) detailLoading.value = false;
      if (detailFlight?.sequence === sequence) detailFlight = undefined;
    }
  });
  detailFlight = { key, sequence, promise };
  return promise;
}
async function loadTeacherRequirements() {
  if (!selectedTaskId.value || !activeTeacher.value) return;
  teacherDetailLoading.value = true;
  try {
    const result = await listLessonPlanRequirements(selectedTaskId.value, {
      page: teacherRequirementPage.value,
      page_size: teacherRequirementPageSize.value,
      teacher_id: activeTeacher.value.teacherId,
      status_code: teacherRequirementStatus.value || undefined,
    });
    teacherRequirements.value = result.data.list;
    teacherRequirementTotal.value = result.data.total;
  } finally {
    teacherDetailLoading.value = false;
  }
}
async function openTeacherDetail(source: unknown) {
  const row = source as TeacherSummary;
  activeTeacher.value = row;
  teacherRequirementPage.value = 1;
  teacherRequirementStatus.value = "";
  teacherDetailVisible.value = true;
  await loadTeacherRequirements();
}
function openCreate() {
  const month = new Date().toISOString().slice(0, 7);
  Object.assign(taskForm, {
    month,
    deadlineAt: `${month}-20 23:59:00`,
    teacherIds: [...options.value.teacherIds],
  });
  editingTaskId.value = "";
  teacherOrgId.value = options.value.teacherTree[0]?.id || "";
  taskForm.teacherIds = availableTeacherTree.value.flatMap(org => (org.children || []).map(teacher => teacher.id));
  teacherKeyword.value = "";
  taskVisible.value = true;
}
function openEdit(row: LessonPlanTask) {
  if (row.statusCode !== "draft") return;
  Object.assign(taskForm, {
    month: row.month,
    deadlineAt: pickerDateTime(row.deadlineAt),
    teacherIds: [...(row.teacherIds || [])],
  });
  editingTaskId.value = row.id;
  teacherOrgId.value = options.value.teacherTree.find(org =>
    org.children?.some(teacher => taskForm.teacherIds.includes(teacher.id)),
  )?.id || "";
  teacherKeyword.value = "";
  taskVisible.value = true;
}
function syncTeacherTree() {
  nextTick(() => teacherTreeRef.value?.setCheckedKeys(taskForm.teacherIds));
}
function handleTeacherCheck() {
  const validIds = new Set(options.value.teacherIds);
  taskForm.teacherIds = (
    (teacherTreeRef.value?.getCheckedKeys(true) || []) as string[]
  ).filter((id) => validIds.has(id));
}
function selectAllTeachers() {
  taskForm.teacherIds = availableTeacherTree.value.flatMap(org => (org.children || []).map(teacher => teacher.id));
  teacherTreeRef.value?.setCheckedKeys(taskForm.teacherIds);
}
function changeTeacherOrganization() {
  const validIds = new Set(availableTeacherTree.value.flatMap(org => (org.children || []).map(teacher => teacher.id)));
  taskForm.teacherIds = taskForm.teacherIds.filter(id => validIds.has(id));
  syncTeacherTree();
}
function clearTeachers() {
  taskForm.teacherIds = [];
  teacherTreeRef.value?.setCheckedKeys([]);
}
function removeTeacher(teacher: TeacherNode) {
  taskForm.teacherIds = taskForm.teacherIds.filter((id) => id !== teacher.id);
  teacherTreeRef.value?.setCheckedKeys(taskForm.teacherIds);
}
function filterTeacherNode(keyword: string, node: TeacherNode) {
  return !keyword || node.label.toLowerCase().includes(keyword.toLowerCase());
}
async function saveTask() {
  if (savingTask.value) return;
  if (!taskForm.month || !taskForm.deadlineAt || !taskForm.teacherIds.length) {
    message("请选择月份、截止时间和教师", { type: "warning" });
    return;
  }
  savingTask.value = true;
  let saved = false;
  try {
    const payload = {
      month: taskForm.month,
      deadline_at: new Date(taskForm.deadlineAt).toISOString(),
      teacher_ids: taskForm.teacherIds,
    };
    const result = editingTaskId.value
      ? await updateLessonPlanTask(editingTaskId.value, payload)
      : await createLessonPlanTask(payload);
    saved = true;
    taskVisible.value = false;
    selectedTaskId.value = result.data.id;
    await loadTasks();
    await loadDetail();
    message(
      editingTaskId.value ? "草稿任务已更新" : "任务草稿已创建，请确认后发布",
      {
        type: "success",
      },
    );
  } catch (error) {
    const text = getHttpErrorMessage(error, "保存月度教案任务失败");
    message(
      saved
        ? "任务已保存，刷新预览失败，请刷新任务列表，不要重复新建。"
        : /timeout|超时/i.test(text)
          ? "等待结果超时，任务可能已保存。请先刷新任务列表确认，不要重复提交。"
          : text,
      { type: "error" },
    );
  } finally {
    savingTask.value = false;
  }
}
async function deleteTask(row: LessonPlanTask) {
  await ElMessageBox.confirm(
    `确认删除“${row.title}”吗？删除后无法在列表中恢复。`,
    "删除草稿任务",
    {
      type: "warning",
      confirmButtonText: "删除",
      confirmButtonClass: "app-button-danger"
    },
  );
  await deleteLessonPlanTask(row.id);
  viewingTask.value = false;
  selectedTaskId.value = "";
  selectedTask.value = undefined;
  requirements.value = [];
  await loadTasks();
  await loadDetail();
  message("草稿任务已删除", { type: "success" });
}
async function publishTask(row: LessonPlanTask) {
  await ElMessageBox.confirm(
    "发布时将按当月已发布课表生成应交教案快照，发布后教师即可提交。确认继续？",
    "发布月度任务",
    {
      confirmButtonClass: "app-button-success",
      type: "warning"
    },
  );
  await publishLessonPlanTask(row.id);
  await loadTasks();
  await loadDetail();
  message("任务已发布，应交教案已按课表生成", { type: "success" });
}
function generatorDraftKey(requirementId: string) {
  return `education:lesson-plan-generator:${requirementId}`;
}
function openGenerator(source: unknown) {
  const row = source as LessonPlanRequirement;
  generatorRequirement.value = row;
  const initial = blankGeneratorPlan(row);
  try {
    const saved = window.localStorage.getItem(generatorDraftKey(row.id));
    Object.assign(generatorForm, initial, saved ? JSON.parse(saved) : {});
  } catch {
    Object.assign(generatorForm, initial);
  }
  generatorVisible.value = true;
}
function resetGenerator() {
  Object.assign(generatorForm, blankGeneratorPlan(generatorRequirement.value));
}
async function generateLessonPlan() {
  if (
    !generatorForm.courseName ||
    !generatorForm.topic ||
    !generatorForm.classNames.length
  ) {
    message("请先填写课程、课题和授课班级", { type: "warning" });
    return;
  }
  generating.value = true;
  await new Promise((resolve) => window.setTimeout(resolve, 700));
  generatorForm.studentAnalysis ||=
    "学生已具备相关基础知识，但知识迁移和实际应用能力仍需通过任务练习强化。";
  generatorForm.objectives ||= `1. 掌握“${generatorForm.topic}”的核心概念与基本方法。\n2. 能够结合典型任务分析并解决实际问题。\n3. 形成规范操作、合作探究和主动反思的学习习惯。`;
  generatorForm.keyPoints ||= `准确理解“${generatorForm.topic}”的核心知识，并能在典型情境中正确应用。`;
  generatorForm.difficulties ||=
    "将理论知识迁移到实际任务，能够说明判断依据并规范完成操作。";
  generatorForm.homework ||= `完成“${generatorForm.topic}”配套练习，并整理课堂笔记。`;
  generatorForm.processHtml = `<h3>一、导入</h3><p>通过真实工作情境和问题任务导入“${generatorForm.topic}”，明确本节课学习任务。</p><h3>二、新课讲授</h3><p>结合教材内容讲解核心知识，使用案例帮助学生建立知识联系。</p><p><span style="color: #d93025;"><strong>教学重点：</strong>${generatorForm.keyPoints}</span></p><p><span style="background-color: #fff2a8;"><strong>突破难点：</strong>${generatorForm.difficulties}</span></p><h3>三、课堂练习</h3><p>学生分组完成任务单，教师巡视并针对共性问题进行点拨。</p><h3>四、课堂小结</h3><p>师生共同梳理本节课知识结构、操作要点和易错点。</p><h3>五、作业布置</h3><p>${generatorForm.homework}</p>`;
  generating.value = false;
  message("演示教案已生成，可继续修改教学内容", { type: "success" });
}
function saveGeneratorDraft() {
  if (!generatorRequirement.value) return;
  generatorForm.updatedAt = new Date().toISOString();
  window.localStorage.setItem(
    generatorDraftKey(generatorRequirement.value.id),
    JSON.stringify(generatorForm),
  );
  message("演示草稿已保存到当前浏览器", { type: "success" });
}
function openGeneratorPreview() {
  if (!generatorForm.topic || !generatorForm.processHtml) {
    message("请先填写课题并生成教学流程", { type: "warning" });
    return;
  }
  generatorPreviewPlan.value = JSON.parse(JSON.stringify(generatorForm));
  generatorPreviewVisible.value = true;
}
function printGeneratorPlan() {
  const printClass = "lesson-plan-printing";
  const cleanup = () => document.body.classList.remove(printClass);
  document.body.classList.add(printClass);
  window.addEventListener("afterprint", cleanup, { once: true });
  window.requestAnimationFrame(() => window.print());
}
function openUpload(row: any) {
  activeRequirement.value = row;
  uploadFiles.value = [];
  uploadNote.value = "";
  uploadVisible.value = true;
}
async function submitUpload() {
  const files = uploadFiles.value
    .map((item) => item.raw)
    .filter(Boolean) as File[];
  if (!activeRequirement.value || !files.length) {
    message("请至少选择一个教案文件", { type: "warning" });
    return;
  }
  uploading.value = true;
  try {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    form.append("note", uploadNote.value.trim());
    await submitLessonPlan(activeRequirement.value.id, form);
    uploadVisible.value = false;
    await loadTasks();
    await loadDetail();
    message("教案提交成功", { type: "success" });
  } finally {
    uploading.value = false;
  }
}
async function openAttachment(item: {
  id: string;
  name: string;
  contentType: string;
}) {
  const blob = await downloadLessonPlanAttachment(item.id);
  const objectUrl = URL.createObjectURL(blob);
  if (
    item.contentType.startsWith("image/") ||
    item.contentType === "application/pdf"
  ) {
    window.open(objectUrl, "_blank");
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  } else {
    const anchor = document.createElement("a");
    anchor.href = objectUrl;
    anchor.download = item.name;
    anchor.click();
    URL.revokeObjectURL(objectUrl);
  }
}
function openReject(row: any) {
  activeRequirement.value = row;
  rejectReason.value = "";
  rejectVisible.value = true;
}
async function confirmReject() {
  const submission = activeRequirement.value?.submission;
  if (!submission || !rejectReason.value.trim()) {
    message("请填写不通过原因", { type: "warning" });
    return;
  }
  rejecting.value = true;
  try {
    await rejectLessonPlan(submission.id, rejectReason.value.trim());
    rejectVisible.value = false;
    await loadTasks();
    await loadDetail();
    if (teacherDetailVisible.value) await loadTeacherRequirements();
    message("已退回该教案，教师可重新提交", { type: "success" });
  } finally {
    rejecting.value = false;
  }
}

watch(selectedTaskId, () => {
  teacherDetailVisible.value = false;
  activeTeacher.value = undefined;
  teacherSummaryKeyword.value = "";
  teacherSummaryPage.value = 1;
  requirementPage.value = 1;
  teacherFilter.value = "";
  statusFilter.value = "";
  loadDetail();
});
watch(
  [requirementPage, requirementPageSize, teacherFilter, statusFilter],
  loadDetail,
);
watch(
  [
    teacherRequirementPage,
    teacherRequirementPageSize,
    teacherRequirementStatus,
  ],
  () => {
    if (teacherDetailVisible.value) loadTeacherRequirements();
  },
);
watch([teacherSummaryKeyword, teacherSummaryPageSize], () => {
  teacherSummaryPage.value = 1;
});
watch(teacherKeyword, (keyword) => teacherTreeRef.value?.filter(keyword));
const todoRoute = useRoute();
watch(() => todoRoute.path === "/education/lesson-plan-check" ? todoRoute.query.record_id : undefined, id => {
  if (typeof id === "string" && id) {
    viewingTask.value = true;
    selectedTaskId.value = id;
  }
}, { immediate: true });
onMounted(async () => {
  options.value = (await getLessonPlanOptions()).data;
  await loadTasks();
  await loadDetail();
});
function searchList() {
  teacherSummaryPage.value = 1;
  return loadDetail();
}

function resetList() {
  teacherSummaryKeyword.value = "";
  return searchList();
}

function searchList1() {
  requirementPage.value = 1;
  return loadDetail();
}

function resetList1() {
  teacherFilter.value = "";
  statusFilter.value = "";
  return searchList1();
}
</script>

<template>
  <ReListPresentation>
  <div class="lesson-page list-page list-presentation-container">
    <section v-if="!viewingTask" class="list-section">
      <ReListHeading />
      <section class="list-query-panel">
        <el-form :inline="true" class="list-filters" @submit.prevent="searchTasks">
          <el-form-item label="检查月份">
            <el-date-picker v-model="taskQuery.month" type="month" value-format="YYYY-MM" placeholder="请选择月份" style="width: 180px" />
          </el-form-item>
          <el-form-item label="任务状态">
            <el-select v-model="taskQuery.status" clearable placeholder="请选择状态" style="width: 160px">
              <el-option label="草稿" value="draft" />
              <el-option label="已发布" value="published" />
              <el-option label="已关闭" value="closed" />
            </el-select>
          </el-form-item>
          <el-form-item><div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchTasks">查询</el-button>
            <el-button data-list-query="reset" @click="resetTasks">重置</el-button>
          </div></el-form-item>
        </el-form>
        <ReListTable :list-heading="false" list-key="lesson-tasks" :data="tasks" v-loading="loading" :list-refresh="refreshTasks" empty-text="暂无教案检查任务">
          <el-table-column prop="title" label="任务名称" min-width="240" show-overflow-tooltip>
            <template #default="{ row }"><el-button link type="primary" @click="openTask(row as LessonPlanTask)">{{ row.title }}</el-button></template>
          </el-table-column>
          <el-table-column prop="month" label="检查月份" width="110" />
          <el-table-column prop="statusLabel" label="状态" width="100">
            <template #default="{ row }"><el-tag :type="taskTag(row.statusCode)">{{ row.statusLabel }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="teacherCount" label="教师人数" width="100" align="center" />
          <el-table-column prop="expectedCount" label="应交" min-width="120" align="center">
            <template #default="{ row }"><span :class="{ subtext: row.isPreviewPending }">{{ row.isPreviewPending ? '发布时计算' : row.expectedCount }}</span></template>
          </el-table-column>
          <el-table-column prop="submittedCount" label="已提交" width="90" align="center" />
          <el-table-column prop="pendingCount" label="待提交" width="90" align="center">
            <template #default="{ row }">{{ row.isPreviewPending ? '—' : row.pendingCount }}</template>
          </el-table-column>
          <el-table-column prop="rejectedCount" label="未通过" width="90" align="center" />
          <el-table-column prop="deadlineAt" label="提交截止时间" width="180">
            <template #default="{ row }">{{ formatDateTime(row.deadlineAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" :width="options.canManage ? 250 : 110" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openTask(row as LessonPlanTask)">查看</el-button>
              <template v-if="options.canManage && row.statusCode === 'draft'">
                <el-button data-list-action="edit" link type="primary" @click="editTask(row as LessonPlanTask)">编辑</el-button>
                <el-button data-action="success" link type="success" @click="publishTask(row as LessonPlanTask)">发布</el-button>
                <el-button data-list-action="delete" link type="danger" @click="deleteTask(row as LessonPlanTask)">删除</el-button>
              </template>
            </template>
          </el-table-column>
          <template #list-actions>
            <el-button v-if="options.canManage" data-list-action="create" type="primary" @click="openCreate">新建月度任务</el-button>
          </template>
          <template #list-pagination><div class="pagination">
            <ReListPagination v-model:current-page="taskPage" v-model:page-size="taskPageSize" :total="taskTotal"   @current-change="loadTasks" @size-change="searchTasks" />
          </div></template>
        </ReListTable>
      </section>
    </section>
    <div v-else class="task-detail-view">
      <div class="detail-navigation">
        <el-button @click="backToTasks">返回任务列表</el-button>
        <el-button :loading="detailLoading" @click="refreshTasks">刷新提交情况</el-button>
      </div>
      <main v-if="selectedTask" class="detail-panel">
        <el-card shadow="never">
          <div class="detail-head">
            <div>
              <h2>{{ selectedTask.title }}</h2>
              <p>
                <template v-if="selectedTask.statusCode === 'draft'">
                  动态预估：按当前已发布课表实时计算 ·
                </template>
                <template v-else>
                  课表快照：{{ formatDateTime(selectedTask.snapshotAt) }} ·
                </template>
                截止：{{ formatDateTime(selectedTask.deadlineAt) }}
              </p>
            </div>
            <div
              v-if="options.canManage && selectedTask.statusCode === 'draft'"
              class="task-actions"
            >
              <el-button data-list-action="edit" @click="openEdit(selectedTask)"
                >修改</el-button
              >
              <el-button
                data-list-action="delete"
                type="danger"
                plain
                @click="deleteTask(selectedTask)"
                >删除</el-button
              >
              <el-button data-action="success" type="primary" @click="publishTask(selectedTask)"
                >立即发布</el-button
              >
            </div>
          </div>
          <div class="stats">
            <div>
              <strong>{{ selectedTask.expectedCount }}</strong
              ><span>{{
                selectedTask.statusCode === "draft" ? "预计应交" : "应交教案"
              }}</span>
            </div>
            <div>
              <strong>{{ selectedTask.submittedCount }}</strong
              ><span>已提交</span>
            </div>
            <div>
              <strong>{{ selectedTask.pendingCount }}</strong
              ><span>待提交</span>
            </div>
            <div class="danger">
              <strong>{{ selectedTask.rejectedCount }}</strong
              ><span>未通过</span>
            </div>
            <div>
              <strong>{{ progress }}%</strong><span>完成率</span>
            </div>
          </div>
        </el-card>

        <section class="list-section" v-if="managementView">
          <ReListHeading data-list-key="index-0">
            <template #title>
              {{
                selectedTask.statusCode === "draft"
                  ? "教师预计应交情况"
                  : "教师提交情况"
              }}
            </template>
          </ReListHeading>
          <section class="list-query-panel">
            <el-form :inline="true" class="list-filters" @submit.prevent>
              <el-form-item label="教师">
                <el-input
                  v-model="teacherSummaryKeyword"
                  clearable
                  placeholder="请输入教师姓名"
                />
              </el-form-item>
            <el-form-item><div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList">重置</el-button>
            </div></el-form-item>
</el-form>
            <ReListTable
              :list-heading="false"
              list-key="index-0"
              :list-local-data="filteredTeacherSummaries"
              :list-page="teacherSummaryPage"
              :list-page-size="teacherSummaryPageSize"
              @sort-change="teacherSummaryPage = 1"
              :list-refresh="loadDetail"
              :data="pagedTeacherSummaries"
              stripe
              empty-text="未查询到符合条件的教师"
              ><el-table-column
                prop="teacherName"
                label="教师"
                width="120"
              /><el-table-column
                prop="expectedCount"
                label="应交"
                width="80"
              /><el-table-column
                prop="submittedCount"
                label="已交"
                width="80"
              /><el-table-column
                prop="pendingCount"
                label="待交"
                width="80"
              /><el-table-column
                prop="rejectedCount"
                label="未通过"
                width="90"
              /><el-table-column label="操作" width="90"
                ><template #default="{ row }"
                  ><el-button data-action="view" link type="primary" @click="openTeacherDetail(row)"
                    >查看</el-button
                  ></template
                ></el-table-column
              >


              <template #list-pagination
                ><div class="pagination">
                  <ReListPagination
                    v-model:current-page="teacherSummaryPage"
                    v-model:page-size="teacherSummaryPageSize"
                    :total="filteredTeacherSummaries.length"
                  /></div
              ></template>
            </ReListTable>
          </section>
        </section>

        <section class="list-section" v-if="!managementView">
          <ReListHeading data-list-key="index-1">
            <template #title>应交教案明细</template>
          </ReListHeading>
          <section class="list-query-panel">
            <el-form :inline="true" class="list-filters" @submit.prevent>
              <el-form-item v-if="managementView" label="教师">
                <el-select
                  v-model="teacherFilter"
                  clearable
                  placeholder="请选择教师"
                >
                  <el-option
                    v-for="item in selectedTask.teachers"
                    :key="item.teacherId"
                    :label="item.teacherName"
                    :value="item.teacherId"
                  />
                </el-select>
              </el-form-item>
              <el-form-item label="状态">
                <el-select
                  v-model="statusFilter"
                  clearable
                  placeholder="请选择状态"
                >
                  <el-option label="待提交" value="pending" />
                  <el-option label="已提交" value="submitted" />
                  <el-option label="未通过" value="rejected" />
                </el-select>
              </el-form-item>
            <el-form-item><div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList1"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList1">重置</el-button>
            </div></el-form-item>
</el-form>
            <ReListTable
              :list-heading="false"
              list-key="index-1"
              list-local
              :list-refresh="loadDetail"
              :data="requirements"
              stripe
              :empty-text="
                selectedTask.statusCode === 'draft'
                  ? '发布任务后生成逐堂应交明细'
                  : '当前任务尚未生成应交教案'
              "
            >
              <el-table-column prop="lessonDate" label="授课日期" width="115" />
              <el-table-column
                prop="teacherName"
                v-if="managementView"
                label="教师"
                width="150"
              >
                <template #default="{ row }">
                  <strong>{{ row.teacherName }}</strong>
                </template>
              </el-table-column>
              <el-table-column
                prop="courseName"
                label="课程 / 班级"
                min-width="220"
                ><template #default="{ row }"
                  ><strong>{{ row.courseName }}</strong
                  ><small class="subtext">{{ row.className }}</small></template
                ></el-table-column
              ><el-table-column prop="slotName" label="节次" min-width="130"
                ><template #default="{ row }"
                  >{{ row.slotName }}（{{ row.consecutivePeriods }}节）</template
                ></el-table-column
              ><el-table-column prop="statusLabel" label="状态" width="100"
                ><template #default="{ row }"
                  ><el-tag :type="requirementTag(row.statusCode)">{{
                    row.statusLabel
                  }}</el-tag></template
                ></el-table-column
              >
              <el-table-column prop="submission" label="提交材料" min-width="230"
                ><template #default="{ row }"
                  ><div v-if="row.submission" class="files"><el-tag v-if="row.submission.isLate" type="warning" size="small">超时提交</el-tag>
                    <el-button
                      data-action="view"
                      v-for="file in row.submission.attachments"
                      :key="file.id"
                      link
                      type="primary"
                      @click="openAttachment(file)"
                      >{{ file.name }}（{{
                        formatSize(file.fileSize)
                      }}）</el-button
                    ><small v-if="row.submission.rejectReason" class="reject-text"
                      >不通过：{{ row.submission.rejectReason }}</small
                    >
                  </div>
                  <span v-else>—</span></template
                ></el-table-column
              >
              <el-table-column label="操作" width="210" fixed="right"
                ><template #default="{ row }"
                  ><el-button
                    data-action="primary"
                    v-if="
                      options.canSubmit &&
                      row.statusCode !== 'submitted' &&
                      selectedTask.statusCode === 'published'
                    "
                    link
                    type="primary"
                    @click="openUpload(row)"
                    >{{
                      row.statusCode === "rejected" ? "重新提交" : "上传教案"
                    }}</el-button
                  ><el-button
                    data-action="warning"
                    v-if="options.canReview && row.statusCode === 'submitted'"
                    link
                    type="danger"
                    @click="openReject(row)"
                    >不通过</el-button
                  ></template
                ></el-table-column
              >


              <template #list-pagination
                ><div class="pagination">
                  <ReListPagination
                    v-model:current-page="requirementPage"
                    v-model:page-size="requirementPageSize"
                    :total="requirementTotal"
                  /></div
              ></template>
            </ReListTable>
          </section>
        </section>
      </main>
      <el-empty
        v-else
        v-loading="detailLoading"
        class="detail-panel"
        :description="
          detailLoading
            ? '正在按整月实际课表计算，请稍候…'
            : detailError || '请选择检查任务'
        "
      >
        <el-button data-action="primary" v-if="detailError" type="primary" @click="loadDetail"
          >重试读取</el-button
        >
      </el-empty>
    </div>

    <el-dialog
      v-model="teacherDetailVisible"
      :title="`${activeTeacher?.teacherName || ''} · 应交教案明细`"
      width="1080px"
      destroy-on-close
    >
      <div v-if="activeTeacher" class="teacher-detail-summary">
        <div>
          <span>应交</span><strong>{{ activeTeacher.expectedCount }}</strong>
        </div>
        <div>
          <span>已交</span><strong>{{ activeTeacher.submittedCount }}</strong>
        </div>
        <div>
          <span>待交</span><strong>{{ activeTeacher.pendingCount }}</strong>
        </div>
        <div>
          <span>未通过</span><strong>{{ activeTeacher.rejectedCount }}</strong>
        </div>
      </div>
      <div class="teacher-detail-toolbar">
        <el-select
          v-model="teacherRequirementStatus"
          clearable
          placeholder="全部状态"
          style="width: 140px"
        >
          <el-option label="待提交" value="pending" />
          <el-option label="已提交" value="submitted" />
          <el-option label="未通过" value="rejected" />
        </el-select>
      </div>
      <ReListTable
        list-key="index-2"
        :list-controls="false"
        :list-refresh="loadTeacherRequirements"
        v-loading="teacherDetailLoading"
        :data="teacherRequirements"
        stripe
        max-height="520"
        :empty-text="
          selectedTask?.statusCode === 'draft'
            ? '发布任务后生成逐堂应交明细'
            : '该教师暂无应交教案明细'
        "
      >
        <el-table-column prop="lessonDate" label="授课日期" width="115" />
        <el-table-column prop="courseName" label="课程 / 班级" min-width="220">
          <template #default="{ row }">
            <strong>{{ row.courseName }}</strong>
            <small class="subtext">{{ row.className }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="slotName" label="节次" min-width="130">
          <template #default="{ row }">
            {{ row.slotName }}（{{ row.consecutivePeriods }}节）
          </template>
        </el-table-column>
        <el-table-column prop="statusLabel" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="requirementTag(row.statusCode)">{{
              row.statusLabel
            }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="submission" label="提交材料" min-width="230">
          <template #default="{ row }">
            <div v-if="row.submission" class="files"><el-tag v-if="row.submission.isLate" type="warning" size="small">超时提交</el-tag>
              <el-button
                data-action="view"
                v-for="file in row.submission.attachments"
                :key="file.id"
                link
                type="primary"
                @click="openAttachment(file)"
              >
                {{ file.name }}（{{ formatSize(file.fileSize) }}）
              </el-button>
              <small v-if="row.submission.rejectReason" class="reject-text">
                不通过：{{ row.submission.rejectReason }}
              </small>
            </div>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button
              data-action="warning"
              v-if="options.canReview && row.statusCode === 'submitted'"
              link
              type="danger"
              @click="openReject(row)"
            >
              不通过
            </el-button>
          </template>
        </el-table-column>
      </ReListTable>
      <div class="pagination">
        <ReListPagination
          v-model:current-page="teacherRequirementPage"
          v-model:page-size="teacherRequirementPageSize"
          :total="teacherRequirementTotal"
        />
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="teacherDetailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="taskVisible"
      :close-on-click-modal="!savingTask"
      :close-on-press-escape="!savingTask"
      :show-close="!savingTask"
      :title="editingTaskId ? '修改月度教案检查' : '新建月度教案检查'"
      width="860px"
      @opened="syncTeacherTree"
      ><el-form label-position="top"
        ><div class="form-grid">
          <el-form-item label="检查月份" required
            ><el-date-picker
              v-model="taskForm.month"
              type="month"
              value-format="YYYY-MM" /></el-form-item
          ><el-form-item label="提交截止时间" required
            ><el-date-picker
              v-model="taskForm.deadlineAt"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
          /></el-form-item>
        </div>
        <el-form-item label="检查教师" required>
          <div class="teacher-transfer">
            <section class="transfer-panel">
              <header>
                <strong>机构教师</strong>
                <el-button data-action="neutral" link type="primary" @click="selectAllTeachers"
                  >全部选择</el-button
                >
              </header>
              <el-select v-model="teacherOrgId" placeholder="选择归属机构（学校 / 校区）" @change="changeTeacherOrganization">
                <el-option v-for="org in options.teacherTree" :key="org.id" :label="org.label" :value="org.id" />
              </el-select>
              <el-input
                v-model="teacherKeyword"
                clearable
                placeholder="搜索机构或教师"
              />
              <el-scrollbar height="260px" class="teacher-tree-scroll">
                <el-tree
                  ref="teacherTreeRef"
                  :data="availableTeacherTree"
                  :filter-node-method="filterTeacherNode"
                  node-key="id"
                  show-checkbox
                  default-expand-all
                  :expand-on-click-node="false"
                  @check="handleTeacherCheck"
                />
                <el-empty
                  v-if="!options.teacherIds.length"
                  description="暂无可选的在岗教师"
                  :image-size="52"
                />
              </el-scrollbar>
            </section>
            <div class="transfer-arrow">→</div>
            <section class="transfer-panel">
              <header>
                <strong>已选教师（{{ selectedTeachers.length }}）</strong>
                <el-button data-action="warning" link type="primary" @click="clearTeachers"
                  >清空</el-button
                >
              </header>
              <el-scrollbar height="310px">
                <div
                  v-for="teacher in selectedTeachers"
                  :key="teacher.id"
                  class="selected-teacher"
                >
                  <div>
                    <strong>{{ teacher.label }}</strong>
                    <small>{{ teacher.orgName }}</small>
                  </div>
                  <el-button
                    data-list-action="delete"
                    link
                    type="danger"
                    @click="removeTeacher(teacher)"
                    >移除</el-button
                  >
                </div>
                <el-empty
                  v-if="!selectedTeachers.length"
                  description="请从左侧选择教师"
                  :image-size="58"
                />
              </el-scrollbar>
            </section>
          </div>
        </el-form-item>
        <el-alert
          title="任务保存为草稿，需手动发布。发布时根据该月份已发布课表展开实际授课次数；连排课按一堂课计算一份教案。"
          type="info"
          :closable="false" /></el-form
      ><template #footer
        ><el-button data-action="neutral" @click="taskVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="savingTask" @click="saveTask">{{
          editingTaskId ? "保存修改" : "保存任务"
        }}</el-button></template
      ></el-dialog
    >
    <el-dialog
      v-model="generatorVisible"
      title="教案生成（演示）"
      width="1080px"
      top="4vh"
      destroy-on-close
      class="generator-dialog"
    >
      <el-alert
        title="当前为纯前端演示能力：草稿仅保存在本机浏览器，不会自动提交到教案检查任务。后续可在此入口接入正式生成与文件上传。"
        type="info"
        :closable="false"
        show-icon
        class="generator-alert"
      />
      <el-form label-position="top">
        <div class="generator-meta-grid">
          <el-form-item label="任课教师">
            <el-input v-model="generatorForm.teacherName" disabled />
          </el-form-item>
          <el-form-item label="课程" required>
            <el-input v-model="generatorForm.courseName" />
          </el-form-item>
          <el-form-item label="课程类型">
            <el-radio-group v-model="generatorForm.lessonType">
              <el-radio-button value="理论课">理论课</el-radio-button>
              <el-radio-button value="实训课">实训课</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="授课班级" required>
            <el-select
              v-model="generatorForm.classNames"
              multiple
              filterable
              allow-create
              default-first-option
            />
          </el-form-item>
          <el-form-item label="授课日期" required>
            <el-date-picker
              v-model="generatorForm.lessonDate"
              type="date"
              value-format="YYYY-MM-DD"
            />
          </el-form-item>
          <el-form-item label="节次 / 课时">
            <div class="inline-fields">
              <el-input v-model="generatorForm.sectionText" />
              <el-input v-model="generatorForm.hourText" />
            </div>
          </el-form-item>
        </div>
        <el-form-item label="课题" required>
          <el-input
            v-model="generatorForm.topic"
            placeholder="例如：营销观念及其演变（1）"
          />
        </el-form-item>
        <el-form-item label="教材章节">
          <el-input
            v-model="generatorForm.textbook"
            placeholder="教材名称及章节"
          />
        </el-form-item>
        <el-form-item label="学情分析">
          <el-input
            v-model="generatorForm.studentAnalysis"
            type="textarea"
            :rows="2"
          />
        </el-form-item>
        <el-form-item label="教学目标">
          <el-input
            v-model="generatorForm.objectives"
            type="textarea"
            :rows="3"
          />
        </el-form-item>
        <div class="form-grid">
          <el-form-item label="教学重点">
            <el-input
              v-model="generatorForm.keyPoints"
              type="textarea"
              :rows="3"
            />
          </el-form-item>
          <el-form-item label="教学难点">
            <el-input
              v-model="generatorForm.difficulties"
              type="textarea"
              :rows="3"
            />
          </el-form-item>
        </div>
        <el-form-item label="教学方法">
          <el-input v-model="generatorForm.methods" />
        </el-form-item>
        <el-form-item label="作业布置">
          <el-input
            v-model="generatorForm.homework"
            type="textarea"
            :rows="2"
          />
        </el-form-item>
        <div class="generate-action-row">
          <el-button
            data-action="primary"
            type="primary"
            size="large"
            :icon="MagicStick"
            :loading="generating"
            @click="generateLessonPlan"
          >
            模拟 AI 生成完整教案
          </el-button>
          <span>生成后仍可逐项修改，重点内容默认使用红字或黄色高亮。</span>
        </div>
        <el-form-item label="教学流程设计" class="editor-form-item">
          <RichTextEditor v-model="generatorForm.processHtml" />
        </el-form-item>
        <el-form-item label="教学后记">
          <el-input
            v-model="generatorForm.reflection"
            type="textarea"
            :rows="3"
            placeholder="已授课程填写；未来课程可在授课后补充"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="warning" @click="resetGenerator">恢复课表信息</el-button>
        <el-button data-action="primary" @click="saveGeneratorDraft">保存演示草稿</el-button>
        <el-button data-action="export" type="primary" @click="openGeneratorPreview">
          打印预览
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="generatorPreviewVisible"
      title="教案打印预览"
      width="900px"
      class="print-dialog"
      modal-class="lesson-print-overlay"
      append-to-body
      destroy-on-close
    >
      <div class="lesson-print-area">
        <LessonPlanSheet
          v-if="generatorPreviewPlan"
          :plan="generatorPreviewPlan"
        />
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="generatorPreviewVisible = false">关闭</el-button>
        <el-button data-action="export" type="primary" @click="printGeneratorPlan">
          浏览器打印
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="uploadVisible" title="上传教案" width="600px"
      ><p v-if="activeRequirement" class="dialog-summary">
        {{ activeRequirement.lessonDate }} ·
        {{ activeRequirement.courseName }} · {{ activeRequirement.className }}
      </p>
      <el-upload
        v-model:file-list="uploadFiles"
        drag
        multiple
        :auto-upload="false"
        :limit="10"
        accept=".doc,.docx,.pdf,.ppt,.pptx,.png,.jpg,.jpeg,.webp"
        ><div class="el-upload__text">拖入文件或 <em>点击选择</em></div>
        <template #tip
          ><div class="el-upload__tip">
            支持 Word、PDF、PPT 和图片，单个文件不超过 50MB
          </div></template
        ></el-upload
      ><el-input
        v-model="uploadNote"
        type="textarea"
        :rows="3"
        maxlength="500"
        show-word-limit
        placeholder="提交说明（选填）"
      /><template #footer
        ><el-button data-action="neutral" @click="uploadVisible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="uploading" @click="submitUpload"
          >确认提交</el-button
        ></template
      ></el-dialog
    >
    <el-dialog v-model="rejectVisible" title="教案不通过" width="520px"
      ><el-alert
        title="退回后教师可根据意见重新上传，新提交会保留版本记录。"
        type="warning"
        :closable="false"
      /><el-input
        v-model="rejectReason"
        class="reject-input"
        type="textarea"
        :rows="4"
        maxlength="1000"
        show-word-limit
        placeholder="请填写明确的不通过原因"
      /><template #footer
        ><el-button data-action="neutral" @click="rejectVisible = false">取消</el-button
        ><el-button data-action="warning" type="danger" :loading="rejecting" @click="confirmReject"
          >确认退回</el-button
        ></template
      ></el-dialog
    >
  </div>

  </ReListPresentation>
</template>

<style scoped lang="scss">
.lesson-page {
  min-height: 100%;
  padding-bottom: 24px;
  color: #172033;
}

.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 28px 36px;
  color: #fff;
  background: linear-gradient(120deg, #173d7a, #1769d5 58%, #4b9cf0);
  border-radius: 18px;
  box-shadow: 0 16px 40px rgb(21 93 181 / 18%);
}

.hero span {
  font-size: 11px;
  letter-spacing: 2px;
  opacity: 0.72;
}

.hero h1 {
  margin: 8px 0;
  font-size: 30px;
}

.hero p {
  margin: 0;
  opacity: 0.78;
}

.task-detail-view {
  display: grid;
  gap: 16px;
}

.detail-navigation {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px;
}

.detail-panel {
  display: grid;
  gap: 16px;
  min-width: 0;
}

.detail-head,
.table-title {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.task-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.detail-head h2 {
  margin: 0 0 8px;
  font-size: 21px;
}

.detail-head p {
  margin: 0;
  color: #7b8799;
}

.stats {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
  margin-top: 22px;
}

.stats > div {
  display: flex;
  flex-direction: column;
  padding: 15px;
  background: #f6f9fd;
  border-radius: 12px;
}

.stats strong {
  font-size: 25px;
  color: #1769d5;
}

.stats span {
  margin-top: 5px;
  font-size: 12px;
  color: #768399;
}

.stats .danger strong {
  color: #d84b4b;
}

.table-title > div {
  display: flex;
  gap: 9px;
}

.subtext {
  display: block;
  margin-top: 5px;
  color: #8792a4;
}

.files {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.reject-text {
  color: #d84b4b;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.teacher-detail-summary {
  display: grid;
  grid-template-columns: 1.5fr repeat(4, 1fr);
  gap: 10px;
  margin-bottom: 14px;
}

.teacher-detail-summary > div {
  display: flex;
  flex-direction: column;
  padding: 12px 14px;
  background: #f5f8fc;
  border-radius: 9px;
}

.teacher-detail-summary span {
  margin-bottom: 4px;
  font-size: 12px;
  color: #7c899b;
}

.teacher-detail-summary strong {
  color: #26364d;
}

.teacher-detail-toolbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px;
}

.teacher-transfer {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 34px minmax(0, 1fr);
  align-items: center;
  width: 100%;
}

.transfer-panel {
  min-width: 0;
  padding: 12px;
  border: 1px solid #dfe6ef;
  border-radius: 10px;
}

.transfer-panel header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 32px;
  margin-bottom: 9px;
}

.transfer-panel > .el-select {
  width: 100%;
  margin-bottom: 8px;
}

.teacher-tree-scroll {
  margin-top: 8px;
}

.transfer-arrow {
  font-size: 22px;
  color: #8a98aa;
  text-align: center;
}

.selected-teacher {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 4px;
  border-bottom: 1px solid #edf0f5;
}

.selected-teacher small {
  display: block;
  margin-top: 3px;
  color: #8a95a5;
}

.dialog-summary {
  padding: 10px 13px;
  color: #53647a;
  background: #f3f7fc;
  border-radius: 9px;
}

.reject-input {
  margin-top: 16px;
}

.generator-alert {
  margin-bottom: 18px;
}

:global(.generator-dialog .el-dialog__body) {
  max-height: 72vh;
  overflow-y: auto;
}

.generator-meta-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 16px;
}

.generator-meta-grid :deep(.el-select),
.generator-meta-grid :deep(.el-date-editor) {
  width: 100%;
}

.inline-fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  width: 100%;
}

.generate-action-row {
  display: flex;
  gap: 16px;
  align-items: center;
  padding: 14px 16px;
  margin-bottom: 18px;
  color: var(--el-text-color-secondary);
  background: linear-gradient(90deg, #edf5ff, #f8fbff);
  border: 1px solid #d9e9fb;
  border-radius: 8px;
}

.editor-form-item :deep(.el-form-item__content) {
  display: block;
}

@media (width <= 1000px) {
  .stats {
    grid-template-columns: repeat(2, 1fr);
  }

  .generator-meta-grid {
    grid-template-columns: 1fr;
  }
}

@media print {
  :global(body.lesson-plan-printing) {
    margin: 0 !important;
    overflow: visible !important;
    background: #fff !important;
  }

  :global(body.lesson-plan-printing > *) {
    display: none !important;
  }

  :global(body.lesson-plan-printing > .lesson-print-overlay) {
    position: static !important;
    display: block !important;
    width: auto !important;
    height: auto !important;
    overflow: visible !important;
    background: #fff !important;
  }

  :global(body.lesson-plan-printing .el-overlay-dialog) {
    position: static !important;
    overflow: visible !important;
  }

  :global(body.lesson-plan-printing .print-dialog) {
    position: static !important;
    width: auto !important;
    max-width: none !important;
    padding: 0 !important;
    margin: 0 !important;
    overflow: visible !important;
    border: 0 !important;
    box-shadow: none !important;
  }

  :global(body.lesson-plan-printing .print-dialog .el-dialog__header),
  :global(body.lesson-plan-printing .print-dialog .el-dialog__footer) {
    display: none !important;
  }

  :global(body.lesson-plan-printing .print-dialog .el-dialog__body),
  :global(body.lesson-plan-printing .lesson-print-area) {
    width: auto !important;
    max-height: none !important;
    padding: 0 !important;
    margin: 0 !important;
    overflow: visible !important;
  }
}
</style>
