<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onMounted, reactive, ref, watch } from "vue";
import {
  ElMessageBox,
  type TableInstance,
  type UploadFile,
  type UploadUserFile
} from "element-plus";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import CourseChapterDialog from "../list/CourseChapterDialog.vue";
import QuestionDetailDrawer from "@plugins/edu/web/src/views/education/exam-security/components/QuestionDetailDrawer.vue";
import {
  difficultyOptions,
  questionStatusOptions,
  questionTypeOptions
} from "@plugins/edu/web/src/views/education/exam-security/mock";
import {
  createQuestionBankItem,
  deleteQuestionBankItem,
  getCourseChapters,
  getQuestionBankOptions,
  listQuestionBank,
  submitQuestionBankItem,
  toggleQuestionBankItem,
  updateQuestionBankItem,
  type QuestionWritePayload,
  type QuestionBankStats
} from "@plugins/edu/web/src/api/education";
import type {
  ExamQuestion,
  QuestionDifficulty,
  QuestionStatus,
  QuestionType
} from "@plugins/edu/web/src/views/education/exam-security/types";

defineOptions({ name: "EduExamQuestionBank" });

const userStore = useUserStoreHook();
const isHighAccess = computed(() =>
  userStore.permissions.includes("education:update")
);
const canManageChapters = computed(() =>
  userStore.permissions.includes("education:course-chapter:manage") || isHighAccess.value
);
const canWrite = computed(
  () =>
    userStore.permissions.includes("education:question-bank:write") ||
    userStore.permissions.includes("education:create")
);
const canSubmit = computed(
  () =>
    userStore.permissions.includes("education:question-bank:write") ||
    userStore.permissions.includes("education:update")
);
const operatorName = computed(
  () => userStore.nickname || userStore.username || "当前教师"
);
type CourseConfig = {
  value: string;
  name: string;
  chapters: { value: string; name: string }[];
};
const courseConfigs = ref<CourseConfig[]>([]);
const questions = ref<ExamQuestion[]>([]);
const total = ref(0);
const loading = ref(false);
type BankQuestion = ExamQuestion & { editable?: boolean };
const selectedQuestions = ref<BankQuestion[]>([]);
const questionTable = ref<TableInstance>();
const batchSubmitting = ref(false);

const query = reactive({
  keyword: "",
  course: "",
  chapter: "",
  type: "" as QuestionType | "",
  difficulty: "" as QuestionDifficulty | "",
  status: "" as QuestionStatus | ""
});
const page = ref(1);
const pageSize = ref(20);
const detailVisible = ref(false);
const activeQuestion = ref<ExamQuestion | null>(null);
const formVisible = ref(false);
const importVisible = ref(false);
const importFiles = ref<UploadUserFile[]>([]);
const importFile = ref<File | null>(null);
const importCourse = ref("");
const importing = ref(false);
const importResult = ref<{
  total: number;
  created: number;
  duplicated: number;
  failed: number;
} | null>(null);

const emptyForm = () => ({
  id: "",
  course: courseConfigs.value[0]?.value || "",
  type: "single" as QuestionType,
  stem: "",
  optionsText: "",
  answerText: "",
  analysis: "",
  score: 2,
  difficulty: "medium" as QuestionDifficulty,
  chapter: courseConfigs.value[0]?.chapters[0]?.value || "",
  knowledgePoint: "",
  tagsText: "",
  source: operatorName.value
});
const form = reactive(emptyForm());

const stats = ref<QuestionBankStats>({
  total: 0,
  approved: 0,
  pending: 0,
  draft: 0,
  teachers: 0
});
let listSequence = 0;

const pagedQuestions = computed(() => questions.value);

const chapterDialog = ref<InstanceType<typeof CourseChapterDialog>>();
const filterCourse = computed(() => courseConfigs.value.find(item => item.value === query.course));
const filterChaptersLoading = ref(false);
let chapterFilterSequence = 0;
watch(() => query.course, async courseId => {
  const request = ++chapterFilterSequence;
  query.chapter = "";
  filterChaptersLoading.value = Boolean(courseId);
  try {
    await loadChapters(courseId);
  } catch (error) {
    message(getHttpErrorMessage(error, "章节加载失败，请重新选择课程"), { type: "error" });
  } finally {
    if (request === chapterFilterSequence) filterChaptersLoading.value = false;
  }
}, { flush: "sync" });

function openChapterManagement() {
  if (!canManageChapters.value || !filterCourse.value) return;
  void chapterDialog.value?.open({ id: filterCourse.value.value, name: filterCourse.value.name });
}
async function onChaptersChanged(courseId: string) {
  try {
    const chapters = await loadChapters(courseId);
    if (query.course === courseId && !chapters.some(item => item.value === query.chapter)) query.chapter = "";
    if (form.course === courseId && !chapters.some(item => item.value === form.chapter)) form.chapter = "";
    if (query.course === courseId) await loadQuestions();
  } catch (error) {
    message(getHttpErrorMessage(error, "章节更新后加载失败，请重试"), { type: "error" });
  }
}

const currentCourse = computed(() =>
  courseConfigs.value.find(item => item.value === form.course)
);

watch(
  () => [
    query.keyword,
    query.course,
    query.chapter,
    query.type,
    query.difficulty,
    query.status
  ],
  () => {
    page.value = 1;
    void loadQuestions();
  }
);
watch([page, pageSize], () => void loadQuestions());

function labelOf<T extends string>(
  options: { label: string; value: T }[],
  value: T
) {
  return options.find(item => item.value === value)?.label || value;
}

function statusTagType(status: QuestionStatus) {
  return {
    draft: "info",
    pending: "warning",
    approved: "success",
    rejected: "danger",
    disabled: "info"
  }[status] as "info" | "warning" | "success" | "danger";
}

function formatDateTime(value?: string) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false
  })
    .format(date)
    .replaceAll("/", "-");
}

function resetQuery() {
  query.keyword = "";
  query.course = "";
  query.chapter = "";
  query.type = "";
  query.difficulty = "";
  query.status = "";
}

async function loadOptions() {
  const res = await getQuestionBankOptions();
  courseConfigs.value = (res.data?.courses || []).map(item => ({
    value: item.value,
    name: item.label,
    chapters: []
  }));
  if (!form.course && courseConfigs.value.length) {
    form.course = courseConfigs.value[0].value;
  }
  if (!importCourse.value && courseConfigs.value.length) {
    importCourse.value = courseConfigs.value[0].value;
  }
}

async function loadChapters(courseId: string) {
  if (!courseId) return [];
  const course = courseConfigs.value.find(item => item.value === courseId);
  if (!course) return [];
  const res = await getCourseChapters(courseId);
  course.chapters = (res.data || [])
    .filter(item => item.is_active)
    .map(item => ({ value: item.id, name: item.chapter_name }));
  return course.chapters;
}

async function loadQuestions() {
  const request = ++listSequence;
  questionTable.value?.clearSelection();
  selectedQuestions.value = [];
  loading.value = true;
  try {
    const res = await listQuestionBank({
      page: page.value,
      page_size: pageSize.value,
      keyword: query.keyword.trim() || undefined,
      course_id: query.course || undefined,
      chapter_id: query.course && query.chapter ? query.chapter : undefined,
      question_type_code: query.type || undefined,
      difficulty_code: query.difficulty || undefined,
      status_code: query.status || undefined,
      mine: !isHighAccess.value
    });
    if (request !== listSequence) return;
    questions.value = (res.data?.list || []) as unknown as ExamQuestion[];
    total.value = res.data?.total || 0;
    stats.value = res.data.stats;
  } finally {
    if (request === listSequence) loading.value = false;
  }
}

function openDetail(question: any) {
  activeQuestion.value = question as ExamQuestion;
  detailVisible.value = true;
}

function openCreate() {
  Object.assign(form, emptyForm());
  if (form.course) void loadChapters(form.course).then(onCourseChange);
  formVisible.value = true;
}

function openEdit(question: any) {
  Object.assign(form, {
    id: question.id,
    course: question.course_id,
    type: question.type,
    stem: question.stem,
    optionsText: question.options.join("\n"),
    answerText: question.answer.join("\n"),
    analysis: question.analysis,
    score: question.score,
    difficulty: question.difficulty,
    chapter: question.chapter_id || "",
    knowledgePoint: question.knowledgePoint,
    tagsText: question.tags.join("、"),
    source: question.source
  });
  formVisible.value = true;
}

function onCourseChange() {
  form.chapter = currentCourse.value?.chapters[0]?.value || "";
}

async function handleCourseChange() {
  await loadChapters(form.course);
  onCourseChange();
}

function onTypeChange() {
  if (["single", "judge"].includes(form.type) && form.score > 4) form.score = 2;
  if (!["single", "multiple", "judge"].includes(form.type))
    form.optionsText = "";
}

async function submitForm() {
  if (
    !form.stem.trim() ||
    !form.knowledgePoint.trim() ||
    !form.analysis.trim()
  ) {
    message("请完整填写题干、知识点和答案解析", { type: "warning" });
    return;
  }
  const options = form.optionsText
    .split("\n")
    .map(item => item.trim())
    .filter(Boolean);
  const answer = form.answerText
    .split("\n")
    .map(item => item.trim())
    .filter(Boolean);
  if (!answer.length) {
    message("请填写标准答案", { type: "warning" });
    return;
  }
  if (["single", "multiple", "judge"].includes(form.type) && !options.length) {
    message("客观题请按每行一个选项填写选项内容", { type: "warning" });
    return;
  }
  const payload: QuestionWritePayload = {
    course_id: form.course,
    chapter_id: form.chapter || null,
    question_type_code: form.type,
    stem: form.stem.trim(),
    options,
    answer,
    analysis: form.analysis.trim(),
    default_score: form.score,
    difficulty_code: form.difficulty,
    knowledge_point: form.knowledgePoint.trim(),
    tags: form.tagsText
      .split(/[、,，]/)
      .map(item => item.trim())
      .filter(Boolean)
  };
  if (form.id) await updateQuestionBankItem(form.id, payload);
  else await createQuestionBankItem(payload);
  formVisible.value = false;
  await loadQuestions();
  message(form.id ? "试题已更新并保留为草稿" : "试题已保存为草稿", {
    type: "success"
  });
}

async function handleSubmit(question: any) {
  await ElMessageBox.confirm(
    "提交后试题将进入教务审核，审核完成前不可再次编辑。是否继续？",
    "提交审核",
    { type: "warning", confirmButtonText: "提交", cancelButtonText: "取消" }
  );
  await submitQuestionBankItem(question.id);
  await loadQuestions();
  message("已提交审核", { type: "success" });
}

function canSelectQuestion(question: BankQuestion) {
  return (
    canSubmit.value &&
    !batchSubmitting.value &&
    question.editable === true &&
    ["draft", "rejected"].includes(question.status)
  );
}

function onSelectionChange(rows: BankQuestion[]) {
  selectedQuestions.value = rows;
}

async function handleBatchSubmit() {
  if (batchSubmitting.value || loading.value) return;
  const targets = selectedQuestions.value.filter(canSelectQuestion);
  if (!targets.length) return;
  batchSubmitting.value = true;
  try {
    const confirmed = await ElMessageBox.confirm(
      `确认提交选中的 ${targets.length} 道试题？提交后将进入教务审核，审核完成前不可编辑。`,
      "批量提交审核",
      { type: "warning", confirmButtonText: "提交", cancelButtonText: "取消" }
    ).then(() => true, () => false);
    if (!confirmed) return;
    let submitted = 0;
    const failures: string[] = [];
    for (const question of targets) {
      try {
        await submitQuestionBankItem(question.id);
        submitted += 1;
      } catch (error) {
        failures.push(
          `${question.code}：${getHttpErrorMessage(error, "提交失败")}`
        );
      }
    }
    await loadQuestions().catch(() => {
      message("列表刷新失败，请刷新后查看最新提交状态", { type: "warning" });
    });
    message(
      `已提交 ${submitted} 道试题${failures.length ? `，失败 ${failures.length} 道；${failures.slice(0, 3).join("；")}` : "，等待教务审核"}`,
      { type: failures.length ? "warning" : "success", duration: 6000 }
    );
  } finally {
    batchSubmitting.value = false;
  }
}

async function handleDelete(question: any) {
  await ElMessageBox.confirm("删除后无法恢复，确认删除该草稿？", "删除试题", {
    confirmButtonClass: "app-button-danger",
    type: "warning",
    confirmButtonText: "删除",
    cancelButtonText: "取消"
  });
  await deleteQuestionBankItem(question.id);
  await loadQuestions();
  message("草稿已删除", { type: "success" });
}

async function handleToggle(question: any) {
  const action = question.status === "approved" ? "停用" : "恢复入库";
  await ElMessageBox.confirm(
    `确认${action}试题 ${question.code}？`,
    `${action}试题`,
    {
      confirmButtonClass:
        question.status === "approved"
          ? "app-button-warning"
          : "app-button-success",
      type: "warning"
    }
  );
  await toggleQuestionBankItem(question.id);
  await loadQuestions();
  message(`试题已${action}`, { type: "success" });
}

function handleImportChange(uploadFile: UploadFile) {
  importFile.value = uploadFile.raw || null;
  importResult.value = null;
}

function handleImportRemove() {
  importFile.value = null;
  importResult.value = null;
}

async function downloadTemplate() {
  const XLSX = await import("xlsx");
  const rows = [
    {
      课程: "Python 程序设计",
      题型: "单选题",
      题干: "下列关于 Python 变量的说法正确的是（ ）。",
      选项: "变量无需预先声明类型|变量名可数字开头|类型永久固定|以上均错误",
      标准答案: "A",
      答案解析: "Python 使用动态类型机制。",
      建议分值: 2,
      难度: "中等",
      章节: "Python 基础",
      知识点: "变量与数据类型",
      标签: "基础知识|变量",
      来源: "教师原创"
    }
  ];
  const sheet = XLSX.utils.json_to_sheet(rows);
  const book = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(book, sheet, "试题导入模板");
  XLSX.writeFile(book, "题库批量导入模板.xlsx");
  message("导入模板已下载", { type: "success" });
}

async function confirmImport() {
  if (!importFile.value) {
    message("请先选择 Excel 文件", { type: "warning" });
    return;
  }
  importing.value = true;
  try {
    const XLSX = await import("xlsx");
    const book = XLSX.read(await importFile.value.arrayBuffer());
    const rows = XLSX.utils.sheet_to_json<Record<string, any>>(
      book.Sheets[book.SheetNames[0]],
      { defval: "" }
    );
    const chapters = await loadChapters(importCourse.value);
    const typeMap: Record<string, QuestionType> = {
      单选题: "single",
      多选题: "multiple",
      判断题: "judge",
      填空题: "fill",
      简答题: "short",
      综合题: "comprehensive"
    };
    const difficultyMap: Record<string, QuestionDifficulty> = {
      简单: "easy",
      中等: "medium",
      困难: "hard"
    };
    let created = 0;
    let failed = 0;
    const failureReasons: string[] = [];
    for (const [index, row] of rows.entries()) {
      try {
        const chapter = chapters.find(
          item => item.name === String(row.章节).trim()
        );
        await createQuestionBankItem({
          course_id: importCourse.value,
          chapter_id: chapter?.value || null,
          question_type_code: typeMap[row.题型] || "single",
          stem: String(row.题干).trim(),
          options: String(row.选项)
            .split("|")
            .map(v => v.trim())
            .filter(Boolean),
          answer: String(row.标准答案)
            .split(/[|、,，]/)
            .map(v => v.trim())
            .filter(Boolean),
          analysis: String(row.答案解析).trim(),
          default_score: Number(row.建议分值 || 0),
          difficulty_code: difficultyMap[row.难度] || "medium",
          knowledge_point: String(row.知识点).trim(),
          tags: String(row.标签)
            .split(/[|、,，]/)
            .map(v => v.trim())
            .filter(Boolean)
        });
        created += 1;
      } catch (error) {
        failed += 1;
        failureReasons.push(
          `第 ${index + 2} 行：${getHttpErrorMessage(error, "保存试题失败")}`
        );
      }
    }
    importResult.value = { total: rows.length, created, duplicated: 0, failed };
    await loadQuestions();
    message(
      `导入完成，成功 ${created} 条，失败 ${failed} 条${failureReasons.length ? "；" + failureReasons.slice(0, 3).join("；") : ""}`,
      {
        type: failed ? "warning" : "success"
      }
    );
  } finally {
    importing.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  await loadQuestions();
});
function searchList() {
  page.value = 1;
  return loadQuestions();
}

function resetList() {
  resetQuery();
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <CourseChapterDialog ref="chapterDialog" @changed="onChaptersChanged" />
  <div class="exam-page list-page list-presentation-container">
    <ReListHeading data-list-key="question-bank-0">
      <template #title>题库管理</template>
    </ReListHeading>
<section class="stat-grid list-page-summary" title="按当前筛选条件统计全部可见试题，不受分页影响">
      <div class="stat-card blue">
        <span>可见试题</span><strong>{{ stats.total }}</strong
        ><small>道</small>
      </div>
      <div class="stat-card green">
        <span>已审核入库</span><strong>{{ stats.approved }}</strong
        ><small>道</small>
      </div>
      <div class="stat-card amber">
        <span>待审核</span><strong>{{ stats.pending }}</strong
        ><small>道</small>
      </div>
      <div class="stat-card slate">
        <span>{{ isHighAccess ? "参与教师" : "草稿 / 待修改" }}</span>
        <strong>{{ isHighAccess ? stats.teachers : stats.draft }}</strong>
        <small>{{ isHighAccess ? "人" : "道" }}</small>
      </div>
    </section>

    <section class="list-section">

      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <div class="filters">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入编号、题干、知识点或教师"
              class="keyword-input"
            />
            <el-select v-model="query.course" filterable clearable placeholder="请选择课程">
              <el-option
                v-for="item in courseConfigs"
                :key="item.value"
                :label="item.name"
                :value="item.value"
              />
            </el-select>
            <el-select v-model="query.chapter" clearable filterable :disabled="!query.course || filterChaptersLoading" :loading="filterChaptersLoading" :placeholder="query.course ? '全部章节' : '请先选择课程'">
              <el-option v-for="item in filterCourse?.chapters || []" :key="item.value" :label="item.name" :value="item.value" />
            </el-select>
            <el-select v-model="query.type" clearable placeholder="请选择题型">
              <el-option
                v-for="item in questionTypeOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select
              v-model="query.difficulty"
              clearable
              placeholder="请选择难度"
            >
              <el-option
                v-for="item in difficultyOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select v-model="query.status" clearable placeholder="请选择状态">
              <el-option
                v-for="item in questionStatusOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <div class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="searchList"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetList">重置</el-button>
            </div>
          </div>
        </div>

        <ReListTable
          ref="questionTable"
          :list-heading="false"
          list-key="question-bank-0"
          :list-refresh="loadQuestions"
          v-loading="loading || batchSubmitting"
          :data="pagedQuestions"
          stripe
          row-key="id"
          class="question-table"
          @selection-change="onSelectionChange"
        >
          <el-table-column
            v-if="canSubmit"
            type="selection"
            width="48"
            fixed="left"
            :selectable="canSelectQuestion"
          />
          <el-table-column
            prop="code"
            label="试题编号"
            width="145"
            fixed="left"
          />
          <el-table-column
            prop="stem"
            label="题干"
            min-width="310"
            show-overflow-tooltip
          >
            <template #default="{ row }">
              <button class="stem-link" @click="openDetail(row)">
                {{ row.stem }}
              </button>
            </template>
          </el-table-column>
          <el-table-column
            prop="course"
            label="课程"
            width="150"
            show-overflow-tooltip
          />
          <el-table-column prop="type" label="题型" width="90">
            <template #default="{ row }">{{
              labelOf(questionTypeOptions, row.type)
            }}</template>
          </el-table-column>
          <el-table-column prop="difficulty" label="难度" width="80">
            <template #default="{ row }">
              <el-tag
                :type="
                  row.difficulty === 'hard'
                    ? 'danger'
                    : row.difficulty === 'easy'
                      ? 'success'
                      : 'warning'
                "
                effect="plain"
              >
                {{ labelOf(difficultyOptions, row.difficulty) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column
            prop="chapter"
            label="章节"
            width="130"
            show-overflow-tooltip
          />
          <el-table-column
            v-if="isHighAccess"
            prop="authorName"
            label="出题教师"
            width="100"
          />
          <el-table-column prop="status" label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="statusTagType(row.status)" effect="light">
                {{ labelOf(questionStatusOptions, row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="usedCount" label="使用 / 风险" width="110">
            <template #default="{ row }">
              <div>{{ row.usedCount }} 次</div>
              <small class="muted">相似度 {{ row.similarityRisk }}%</small>
            </template>
          </el-table-column>
          <el-table-column prop="updatedAt" label="更新时间" width="175">
            <template #default="{ row }">{{
              formatDateTime(row.updatedAt)
            }}</template>
          </el-table-column>
          <el-table-column label="操作" width="210" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openDetail(row)"
                >查看</el-button
              >
              <el-button
                data-list-action="edit"
                v-if="row.editable && ['draft', 'rejected'].includes(row.status)"
                link
                type="primary"
                @click="openEdit(row)"
                >编辑</el-button
              >
              <el-button
                data-action="primary"
                v-if="canSubmit && row.editable && ['draft', 'rejected'].includes(row.status)"
                link
                type="success"
                @click="handleSubmit(row)"
                >提交</el-button
              >
              <el-button
                :data-action="row.status === 'approved' ? 'warning' : 'success'"
                v-if="
                  isHighAccess && ['approved', 'disabled'].includes(row.status)
                "
                link
                :type="row.status === 'approved' ? 'warning' : 'success'"
                @click="handleToggle(row)"
                >{{ row.status === "approved" ? "停用" : "恢复" }}</el-button
              >
              <el-button
                data-list-action="delete"
                v-if="row.editable && row.status === 'draft'"
                link
                type="danger"
                @click="handleDelete(row)"
                >删除</el-button
              >
            </template>
          </el-table-column>

          <template #list-actions
            ><div class="hero-actions">
              <el-button
                v-if="canSubmit"
                data-action="primary"
                type="success"
                :loading="batchSubmitting"
                :disabled="loading || !selectedQuestions.length"
                @click="handleBatchSubmit"
              >
                批量提交{{ selectedQuestions.length ? `（${selectedQuestions.length}）` : "" }}
              </el-button>
              <el-button data-action="import" @click="importVisible = true">导入试题</el-button>
              <el-button
                data-list-action="create"
                v-if="canWrite"
                type="primary"
                @click="openCreate"
                >新增试题</el-button
              >
              <el-button v-if="query.course && canManageChapters" data-action="neutral" @click="openChapterManagement">章节管理</el-button>
            </div></template
          >

          <template #list-pagination
            ><div class="pagination-wrap">

              <ReListPagination
                v-model:current-page="page"
                v-model:page-size="pageSize"
                :total="total"
              /></div
          ></template>
        </ReListTable>
      </section>
    </section>

    <el-dialog
      v-model="formVisible"
      :title="form.id ? '编辑试题' : '新增试题'"
      width="820px"
      destroy-on-close
    >
      <el-form :model="form" label-width="92px">
        <el-row :gutter="16">
          <el-col :span="10">
            <el-form-item label="课程" required>
              <el-select
                v-model="form.course"
                filterable
                class="w-full"
                @change="handleCourseChange"
              >
                <el-option
                  v-for="item in courseConfigs"
                  :key="item.value"
                  :label="item.name"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="6">
            <el-form-item label="题型" required>
              <el-select
                v-model="form.type"
                class="w-full"
                @change="onTypeChange"
              >
                <el-option
                  v-for="item in questionTypeOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="建议分值" required>
              <el-input-number
                v-model="form.score"
                :min="1"
                :max="50"
                class="w-full"
              />
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="题干" required>
          <el-input
            v-model="form.stem"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
          />
        </el-form-item>
        <el-form-item
          v-if="['single', 'multiple', 'judge'].includes(form.type)"
          label="选项"
          required
        >
          <el-input
            v-model="form.optionsText"
            type="textarea"
            :rows="4"
            placeholder="每行填写一个选项；无需输入 A、B、C 序号"
          />
        </el-form-item>
        <el-form-item label="标准答案" required>
          <el-input
            v-model="form.answerText"
            type="textarea"
            :rows="2"
            placeholder="多个答案请分行填写"
          />
        </el-form-item>
        <el-form-item label="答案解析" required>
          <el-input v-model="form.analysis" type="textarea" :rows="3" />
        </el-form-item>
        <el-row :gutter="16">
          <el-col :span="8">
            <el-form-item label="难度" required>
              <el-select v-model="form.difficulty" class="w-full">
                <el-option
                  v-for="item in difficultyOptions"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="章节" required>
              <el-select v-model="form.chapter" class="w-full">
                <el-option
                  v-for="item in currentCourse?.chapters || []"
                  :key="item.value"
                  :label="item.name"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="8">
            <el-form-item label="知识点" required>
              <el-input v-model="form.knowledgePoint" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="标签">
              <el-input
                v-model="form.tagsText"
                placeholder="使用逗号或顿号分隔"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="来源">
              <el-input v-model="form.source" disabled />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="formVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitForm">保存草稿</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="importVisible"
      title="Excel 批量导入试题"
      width="640px"
      destroy-on-close
    >
      <el-form label-width="92px">
        <el-form-item label="导入课程" required>
          <el-select v-model="importCourse" filterable class="w-full">
            <el-option
              v-for="item in courseConfigs"
              :key="item.value"
              :label="item.name"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="Excel 文件" required>
          <el-upload
            v-model:file-list="importFiles"
            drag
            :auto-upload="false"
            :limit="1"
            accept=".xlsx,.xls"
            class="w-full"
            @change="handleImportChange"
            @remove="handleImportRemove"
          >
            <div class="upload-copy">拖拽文件到此处，或点击选择 Excel 文件</div>
          </el-upload>
        </el-form-item>
        <el-form-item>
          <el-button
            data-list-action="export"
            link
            type="primary"
            @click="downloadTemplate"
            >下载模板</el-button
          >
        </el-form-item>
      </el-form>
      <div v-if="importResult" class="import-result">
        <div>
          <strong>{{ importResult.total }}</strong
          ><span>读取行数</span>
        </div>
        <div class="success">
          <strong>{{ importResult.created }}</strong
          ><span>保存草稿</span>
        </div>
        <div class="warning">
          <strong>{{ importResult.duplicated }}</strong
          ><span>重复跳过</span>
        </div>
        <div class="danger">
          <strong>{{ importResult.failed }}</strong
          ><span>格式失败</span>
        </div>
      </div>
      <template #footer>
        <el-button data-action="neutral" @click="importVisible = false">关闭</el-button>
        <el-button
          data-action="import"
          type="primary"
          :loading="importing"
          :disabled="Boolean(importResult)"
          @click="confirmImport"
        >
          校验并导入
        </el-button>
      </template>
    </el-dialog>

    <QuestionDetailDrawer v-model="detailVisible" :question="activeQuestion" />
  </div>

  </ReListPresentation>
</template>

<style scoped>
.exam-page {
  padding: 20px;
}

.page-hero {
  display: flex;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  padding: 24px 28px;
  margin-bottom: 16px;
  color: #fff;
  background: linear-gradient(118deg, #123c69 0%, #1769aa 58%, #168aad 100%);
  border-radius: 14px;
  box-shadow: 0 14px 34px rgb(15 76 129 / 18%);
}

.page-hero h1 {
  margin: 3px 0 7px;
  font-size: 26px;
}

.page-hero p {
  max-width: 760px;
  margin: 0;
  color: rgb(255 255 255 / 78%);
}

.eyebrow {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 2px;
  opacity: 0.7;
}

.hero-actions {
  display: flex;
  flex-shrink: 0;
  gap: 10px;
}

.hero-actions :deep(.el-button:not(.el-button--primary)) {
  color: #fff;
  background: rgb(255 255 255 / 12%);
  border-color: rgb(255 255 255 / 35%);
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.stat-card {
  position: relative;
  padding: 17px 20px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 11px;
}

.stat-card::before {
  position: absolute;
  inset: 0 auto 0 0;
  width: 4px;
  content: "";
  background: #2563eb;
}

.stat-card.green::before {
  background: #10b981;
}

.stat-card.amber::before {
  background: #f59e0b;
}

.stat-card.slate::before {
  background: #64748b;
}

.stat-card span {
  display: block;
  font-size: 13px;
  color: #64748b;
}

.stat-card strong {
  margin-right: 5px;
  font-size: 29px;
  line-height: 1.45;
  color: #0f172a;
}

.stat-card small {
  color: #94a3b8;
}

.content-card {
  border-radius: 12px;
}

.toolbar {
  display: flex;
  gap: 14px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.filters {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 10px;
}

.filters :deep(.el-select) {
  width: 142px;
}

.keyword-input {
  width: 240px;
}

.stem-link {
  max-width: 100%;
  padding: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: #1e3a5f;
  text-align: left;
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.stem-link:hover {
  color: var(--el-color-primary);
}

.muted {
  color: #94a3b8;
}

.pagination-wrap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 16px;
  font-size: 13px;
  color: #64748b;
}

.upload-copy {
  padding: 34px 10px;
  color: #64748b;
}

.import-result {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  margin-top: 18px;
}

.import-result > div {
  padding: 12px;
  text-align: center;
  background: #f8fafc;
  border-radius: 8px;
}

.import-result strong,
.import-result span {
  display: block;
}

.import-result strong {
  font-size: 24px;
  color: #334155;
}

.import-result span {
  font-size: 12px;
  color: #64748b;
}

.import-result .success strong {
  color: #059669;
}

.import-result .warning strong {
  color: #d97706;
}

.import-result .danger strong {
  color: #dc2626;
}

@media (width <= 1100px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .page-hero {
    align-items: flex-start;
  }
}
</style>
