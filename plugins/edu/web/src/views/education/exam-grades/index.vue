<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox, type UploadFile } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { formatDateTime } from "@/utils/datetime";
import * as api from "@plugins/edu/web/src/api/educationExamRegister";
defineOptions({ name: "EduExamGrades" });
function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value));
}
const route = useRoute();
const view = computed(() =>
  route.meta.menuView === "rules" ? "sheets" : route.meta.menuView || "sheets",
);
const options = ref<api.Options>();
const exams = ref<api.Exam[]>([]);
const detail = ref<api.Detail>();
const busy = ref(false),
  loading = ref(false);
const termId = ref(""),
  examId = ref(""),
  classId = ref(""),
  keyword = ref("");
const gradeLevel = ref<number>();
const visibleClasses = computed(
  () =>
    detail.value?.classes.filter(
      (c) => !gradeLevel.value || c.grade_level === gradeLevel.value,
    ) || [],
);
const page = ref(1),
  pageSize = ref(10);
const examPage = ref(1);
let sequence = 0;
let defaultClassChosen = false;
let deepLinkApplied = false;
const labels: Record<string, string> = {
  draft: "待录入",
  pending_review: "已提交",
  returned: "已退回",
  published: "已发布",
  withdrawn: "已撤回发布",
};
const selectedClass = computed(() =>
  detail.value?.classes.find((c) => c.id === classId.value),
);
const selectedExam = computed(() =>
  exams.value.find((e) => e.id === examId.value),
);
async function run(fn: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e, "操作失败，请核对后重试"));
  } finally {
    busy.value = false;
  }
}
async function loadExams() {
  exams.value = (
    await (view.value === "exams" ? api.exams : api.entryExams)(
      termId.value || undefined,
    )
  ).data;
}
async function loadDetail() {
  const request = ++sequence;
  if (!examId.value) {
    detail.value = undefined;
    return;
  }
  loading.value = true;
  try {
    const data = (
      await api.entryDetail(examId.value, {
        class_id: classId.value || undefined,
        page: page.value,
        page_size: pageSize.value,
        keyword: keyword.value,
        grade_level: gradeLevel.value,
      })
    ).data;
    if (request !== sequence) return;
    if (!classId.value && data.class_id) classId.value = data.class_id;
    if (!defaultClassChosen && !classId.value && data.classes.length) {
      defaultClassChosen = true;
      classId.value = data.classes[0].id;
      return await loadDetail();
    }
    if (
      !deepLinkApplied &&
      !classId.value &&
      typeof route.query.sheet_id === "string"
    ) {
      deepLinkApplied = true;
      const target = data.classes.find(
        (c) => c.sheet_id === route.query.sheet_id,
      );
      if (target) {
        classId.value = target.id;
        return await loadDetail();
      }
    }
    detail.value = data;
  } finally {
    if (request === sequence) loading.value = false;
  }
}
async function queryChanged(reset = true) {
  await run(async () => {
    if (reset) page.value = 1;
    await loadDetail();
  });
}
async function termChanged() {
  await run(async () => {
    defaultClassChosen = false;
    gradeLevel.value = undefined;
    examPage.value = 1;
    await loadExams();
    if (view.value === "exams") {
      detail.value = undefined;
      return;
    }
    examId.value =
      exams.value.find((e) => e.is_confirmed)?.id || exams.value[0]?.id || "";
    classId.value = "";
    page.value = 1;
    await loadDetail();
  });
}
async function init() {
  loading.value = true;
  try {
    options.value = (await api.examOptions()).data;
    termId.value =
      options.value.terms.find((t) => t.is_current)?.id ||
      options.value.terms[0]?.id ||
      "";
    await loadExams();
    if (view.value === "exams") {
      detail.value = undefined;
      return;
    }
    examId.value =
      typeof route.query.exam_id === "string"
        ? route.query.exam_id
        : exams.value.find((e) => e.is_confirmed)?.id ||
          exams.value[0]?.id ||
          "";
    classId.value =
      typeof route.query.class_id === "string" ? route.query.class_id : "";
    await loadDetail();
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取考试失败"));
  } finally {
    loading.value = false;
  }
}
onMounted(init);
function calculated(mark: api.Mark): number | null {
  if (mark.is_absent || mark.items.some((i) => i.score_value == null))
    return null;
  const result =
    (mark.items.reduce(
      (sum, item) =>
        sum + (Number(item.score_value) / item.full_score) * item.weight_ratio,
      0,
    ) *
      mark.full_score) /
    100;
  return Math.round((result + Number.EPSILON) * 10) / 10;
}
function gradeLabel(mark: api.Mark, subjectId: string) {
  const score = calculated(mark);
  if (score == null) return "";
  const rules = detail.value?.configs.find(
    (c) => c.subject_id === subjectId,
  )?.level_rules;
  return (
    rules?.find((r) => r.min_score <= score && score <= r.max_score)
      ?.level_label ||
    mark.level_label ||
    ""
  );
}
function total(input: unknown) {
  const row = input as api.Row;
  const values = Object.values(row.scores).map(calculated);
  return values.some((v) => v == null)
    ? null
    : Math.round(values.reduce<number>((sum, v) => sum + (v ?? 0), 0) * 10) /
        10;
}
async function submitClass() {
  await run(async () => {
    await ElMessageBox.confirm(
      "提交本班全部科目成绩，提交后由教务统一发布。",
      "提交本班成绩",
    );
    await api.classAction(examId.value, classId.value, "submit", {
      version_no: detail.value?.version_no,
      reason: "班主任提交成绩",
    });
    await loadExams();
    await loadDetail();
    ElMessage.success("本班成绩已提交");
  });
}
async function exportAll() {
  await run(async () =>
    download(
      await api.exportResults(
        examId.value,
        classId.value || undefined,
        gradeLevel.value,
      ),
      `${detail.value?.exam.exam_name}-成绩.xlsx`,
    ),
  );
}
function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function getTemplate() {
  await run(async () => {
    if (!classId.value) return;
    download(
      await api.template(examId.value, classId.value),
      `${selectedExam.value?.exam_name || "考试"}-${selectedClass.value?.name || "本班"}-全科成绩模板.xlsx`,
    );
  });
}
const importErrors = ref<{ row: number; message: string }[]>([]),
  errorsVisible = ref(false);
async function importFile(file: UploadFile) {
  if (!file.raw) return;
  await run(async () => {
    await ElMessageBox.confirm(
      "将按文件覆盖其中学生的可录科目成绩，空白项会清空原分数；未出现在文件中的学生保留原成绩。",
      "导入成绩",
    );
    const result = (
      await api.importMarks(examId.value, classId.value, file.raw!)
    ).data;
    if (!result.valid) {
      importErrors.value = result.errors;
      errorsVisible.value = true;
      return;
    }
    await loadDetail();
    ElMessage.success(`已导入${result.student_count}名学生成绩`);
  });
}
const subjectVisible = ref(false);
const subjectRows = ref<
  (Partial<api.Subject> & {
    name: string;
    sort_no: number;
    is_active: boolean;
  })[]
>([]);
async function openSubjects() {
  subjectRows.value = clone(options.value?.subjects || []);
  subjectPage.value = 1;
  subjectFilters.keyword = "";
  subjectFilters.status = "";
  searchSubjects();
  subjectVisible.value = true;
}
const subjectFilters = reactive({ keyword: "", status: "" });
const subjectQuery = ref({ keyword: "", status: "" });
const subjectPage = ref(1),
  subjectPageSize = ref(20),
  subjectEditVisible = ref(false);
const subjectForm = reactive({ id: "", name: "", sort_no: 1, is_active: true });
const filteredSubjects = computed(() =>
  subjectRows.value.filter(
    (s) =>
      s.name.includes(subjectQuery.value.keyword) &&
      (!subjectQuery.value.status ||
        String(s.is_active) === subjectQuery.value.status),
  ),
);
function searchSubjects() {
  subjectQuery.value = { ...subjectFilters };
  subjectPage.value = 1;
}
function resetSubjects() {
  subjectFilters.keyword = "";
  subjectFilters.status = "";
  searchSubjects();
}
function editSubject(input?: unknown) {
  const row = input as api.Subject | undefined;
  Object.assign(
    subjectForm,
    row || {
      id: "",
      name: "",
      sort_no: subjectRows.value.length + 1,
      is_active: true,
    },
  );
  subjectEditVisible.value = true;
}
async function saveSubject() {
  const row = subjectForm;
  if (!row.name.trim()) {
    ElMessage.warning("请填写科目名称");
    return;
  }
  await run(async () => {
    await api.saveSubject(
      {
        subject_name: row.name,
        sort_no: row.sort_no,
        is_active: row.is_active,
      },
      row.id || undefined,
    );
    options.value = (await api.examOptions()).data;
    subjectRows.value = clone(options.value.subjects);
    subjectEditVisible.value = false;
    ElMessage.success("科目已保存");
  });
}
const examVisible = ref(false),
  editingId = ref("");
const subjectOnly = ref(false),
  examReadonly = ref(false),
  gradesLoading = ref(false);
const gradeRows = ref<(api.GradeSummary & { subject_ids: string[] })[]>([]);
const copySources = ref<api.Exam[]>([]);
let gradeRequest = 0;
const examForm = reactive({
  exam_name: "",
  term_id: "",
  exam_type_code: "",
  dates: [] as string[],
  version_no: 0,
});
function defaultGradeSubjects(grade: number) {
  return (
    options.value?.subjects
      .filter(
        (s) =>
          s.is_active &&
          [
            "语文",
            "数学",
            "英语",
            ...(grade === 3 ? ["职能测试"] : []),
          ].includes(s.name),
      )
      .map((s) => s.id) || []
  );
}
async function refreshGrades() {
  const request = ++gradeRequest;
  if (!examForm.term_id || !examForm.dates[0]) {
    gradeRows.value = [];
    gradesLoading.value = false;
    return;
  }
  gradesLoading.value = true;
  try {
    const rows = (
      await api.examGradeOptions(examForm.term_id, examForm.dates[0])
    ).data;
    if (request === gradeRequest)
      gradeRows.value = rows.map((r) => ({
        ...r,
        subject_ids:
          gradeRows.value.find((g) => g.grade_level === r.grade_level)
            ?.subject_ids || defaultGradeSubjects(r.grade_level),
      }));
  } catch (e) {
    if (request === gradeRequest) {
      gradeRows.value = [];
      ElMessage.error(getHttpErrorMessage(e, "读取参考年级失败"));
    }
  } finally {
    if (request === gradeRequest) gradesLoading.value = false;
  }
}
const previousExam = computed(() =>
  copySources.value.find(
    (e) =>
      e.id !== editingId.value &&
      (!examForm.dates[0] || e.start_date <= examForm.dates[0]),
  ),
);
async function copyPrevious() {
  if (!previousExam.value) return;
  await run(async () => {
    const data = (await api.examSubjects(previousExam.value!.id)).data;
    const active = new Set(
      options.value?.subjects.filter((s) => s.is_active).map((s) => s.id),
    );
    gradeRows.value.forEach((r) => {
      const source = data.grade_subjects.find(
        (g) => g.grade_level === r.grade_level,
      );
      if (source)
        r.subject_ids = source.subject_ids.filter((id) => active.has(id));
    });
    ElMessage.success("已带入上次考试科目，保存后生效");
  });
}
async function editExam(input?: unknown) {
  const row = input as api.Exam | undefined;
  await run(async () => {
    editingId.value = row?.id || "";
    gradeRequest++;
    gradesLoading.value = false;
    copySources.value = (await api.exams()).data;
    subjectOnly.value =
      !!row &&
      (row.is_confirmed || !!row.cancellation_reason || row.class_count > 0);
    examReadonly.value = row?.status_code === "published";
    gradeRows.value = [];
    Object.assign(examForm, {
      exam_name: row?.exam_name || "",
      term_id: row?.term_id || termId.value,
      exam_type_code:
        row?.exam_type_code || options.value?.exam_types[0]?.value || "",
      dates: row ? [row.start_date, row.end_date] : [],
      version_no: row?.version_no || 0,
    });
    if (row) {
      const data = (await api.examSubjects(row.id)).data;
      examReadonly.value = data.is_readonly;
      examForm.version_no = data.version_no;
      gradeRows.value = data.grades.map((g) => ({
        ...g,
        subject_ids:
          data.grade_subjects.find((r) => r.grade_level === g.grade_level)
            ?.subject_ids || [],
      }));
    }
    examVisible.value = true;
  });
}
async function saveExam() {
  await run(async () => {
    if (
      !examForm.exam_name.trim() ||
      !examForm.term_id ||
      !examForm.exam_type_code ||
      examForm.dates.length !== 2 ||
      !gradeRows.value.length ||
      gradeRows.value.some((g) => !g.subject_ids.length) ||
      gradesLoading.value
    ) {
      ElMessage.warning("请填写考试信息，并为每个参考年级选择科目");
      return;
    }
    const grade_subjects = gradeRows.value.map((g) => ({
      grade_level: g.grade_level,
      subject_ids: g.subject_ids,
    }));
    if (subjectOnly.value) {
      const body = { version_no: examForm.version_no, grade_subjects };
      const result = (await api.saveExamSubjects(editingId.value, body)).data;
      if (result.requires_confirmation) {
        await ElMessageBox.confirm(
          result.message || "确认移除已有录分的科目？",
          "调整考试科目",
          { type: "warning", confirmButtonText: "确认移除并清空" },
        );
        await api.saveExamSubjects(editingId.value, {
          ...body,
          confirm_removal: true,
        });
      }
    } else
      await api.saveExam(
        {
          ...examForm,
          start_date: examForm.dates[0],
          end_date: examForm.dates[1],
          grade_subjects,
        },
        editingId.value || undefined,
      );
    examVisible.value = false;
    await loadExams();
    if (editingId.value === examId.value) await loadDetail();
    ElMessage.success("考试已保存");
  });
}
async function confirmExam(input: unknown) {
  const row = input as api.Exam;
  await run(async () => {
    await ElMessageBox.confirm(
      "将按各年级科目生成在读学生成绩单，并将考试日期标记为停课。确认后日期与名单固定，科目仍可按年级调整。",
      "确认考试安排",
    );
    await api.confirmExam(row.id);
    await loadExams();
    if (row.id === examId.value) await loadDetail();
    ElMessage.success("考试安排已确认");
  });
}
async function removeExam(input: unknown) {
  const row = input as api.Exam;
  await run(async () => {
    await ElMessageBox.confirm(
      `删除未确认考试“${row.exam_name}”？`,
      "删除考试",
    );
    await api.deleteExam(row.id);
    await loadExams();
  });
}
async function cancelArrangement(input: unknown) {
  const row = input as api.Exam;
  await run(async () => {
    const { value } = await ElMessageBox.prompt(
      "取消后移除考试停课标记，普通课程按当前有效安排恢复；已录成绩和名单保留。请填写原因。",
      "取消考试安排",
      { inputValidator: (v) => !!v?.trim() || "请填写原因" },
    );
    await api.cancelArrangement(row.id, {
      version_no: row.version_no,
      reason: value,
    });
    await loadExams();
    if (row.id === examId.value) await loadDetail();
  });
}
const configVisible = ref(false),
  configForm = ref<api.Config>();
const configSubjectId = ref("");
function chooseConfig() {
  configForm.value = clone(
    detail.value?.configs.find((c) => c.id === configSubjectId.value),
  );
  configForm.value?.level_rules.sort((a, b) => b.min_score - a.min_score);
}
function openConfig() {
  configSubjectId.value = detail.value?.configs[0]?.id || "";
  chooseConfig();
  configVisible.value = true;
}
function addScoreItem() {
  configForm.value?.items.push({
    item_name: "",
    full_score: 100,
    weight_ratio: 0,
  });
}
function changeSubjectFullScore(
  value: number | undefined,
  old: number | undefined,
) {
  if (!configForm.value || !value || !old) return;
  const rules = [...configForm.value.level_rules].sort(
    (a, b) => a.min_score - b.min_score,
  );
  const lower = rules.map(
    (r) => Math.round((r.min_score / old) * value * 10) / 10,
  );
  rules.forEach((r, i) => {
    r.min_score = lower[i];
    r.max_score =
      i + 1 < rules.length ? Math.round((lower[i + 1] - 0.1) * 10) / 10 : value;
  });
}
async function saveConfig() {
  await run(async () => {
    const form = configForm.value;
    if (!form) return;
    const sum = form.items.reduce((n, i) => n + Number(i.weight_ratio), 0);
    if (
      form.items.some((i) => !i.item_name.trim() || !(i.weight_ratio > 0)) ||
      Math.abs(sum - 100) > 0.00001
    ) {
      ElMessage.warning("请填写评分项名称，各项占比须大于0且合计为100%");
      return;
    }
    const rules = [...form.level_rules].sort(
      (a, b) => a.min_score - b.min_score,
    );
    if (
      !rules.length ||
      rules[0].min_score !== 0 ||
      rules.at(-1)!.max_score !== form.full_score ||
      rules.some(
        (r, i) =>
          r.min_score > r.max_score ||
          (i > 0 &&
            Math.round(r.min_score * 10) !==
              Math.round(rules[i - 1].max_score * 10) + 1),
      )
    ) {
      ElMessage.warning(
        "等级范围须从0分连续覆盖至科目满分，不能重叠或遗漏（精确到0.1分）",
      );
      return;
    }
    const original = detail.value?.configs.find((c) => c.id === form.id);
    const scoringChanged =
      original?.full_score !== form.full_score ||
      JSON.stringify(
        original?.items.map((i) => [i.item_name, i.full_score, i.weight_ratio]),
      ) !==
        JSON.stringify(
          form.items.map((i) => [i.item_name, i.full_score, i.weight_ratio]),
        );
    const hasScores = original?.has_scores;
    if (scoringChanged && hasScores)
      await ElMessageBox.confirm(
        "修改评分项或科目满分将清空本班该科已录入的成绩；其他科目和班级保留。",
        "调整评分设置",
      );
    await api.configSave(examId.value, classId.value, form.id, {
      version_no: detail.value?.version_no,
      full_score: form.full_score,
      items: form.items,
      level_rules: form.level_rules,
      reset_scores: scoringChanged && !!hasScores,
    });
    configVisible.value = false;
    await loadDetail();
    ElMessage.success("本班该科评分设置已保存");
  });
}
const rowVisible = ref(false),
  selectedRow = ref<api.Row>();
function openRow(row: unknown) {
  selectedRow.value = JSON.parse(JSON.stringify(row)) as api.Row;
  rowVisible.value = true;
}
const followVisible = ref(false),
  followMark = ref<api.Mark>(),
  followClass = ref("");
const followForm = reactive({
  request_key: "",
  kind_key: "makeup",
  attempt_date: "",
  score_value: 0,
  explanation: "",
});
function openFollowup(row: api.Row, mark: api.Mark) {
  followMark.value = mark;
  followClass.value = row.class_id;
  Object.assign(followForm, {
    request_key: crypto.randomUUID(),
    kind_key: "makeup",
    attempt_date: new Date().toLocaleDateString("sv-SE"),
    score_value: 0,
    explanation: "",
  });
  followVisible.value = true;
}
async function saveFollowup() {
  await run(async () => {
    if (!followMark.value) return;
    await api.followupSave(
      examId.value,
      followClass.value,
      followMark.value.mark_id,
      followForm,
    );
    followVisible.value = false;
    rowVisible.value = false;
    await loadDetail();
    ElMessage.success("记录已保存，原考成绩保持原样");
  });
}
const historyVisible = ref(false),
  historyPage = ref(1),
  historyTotal = ref(0);
const historyRows = ref<api.MarkHistory[]>([]);
const historyMark = ref("");
async function loadHistory() {
  if (!selectedRow.value) return;
  const result = (
    await api.markHistory(
      examId.value,
      selectedRow.value.class_id,
      historyMark.value,
      historyPage.value,
    )
  ).data;
  historyRows.value = result.items;
  historyTotal.value = result.total;
}
async function showHistory(mark: api.Mark) {
  await run(async () => {
    historyMark.value = mark.mark_id;
    historyPage.value = 1;
    await loadHistory();
    historyVisible.value = true;
  });
}
async function changePortraitScope(mark: api.Mark) {
  if (detail.value?.can_edit) return;
  await run(async () => {
    try {
      const result = (
        await api.setPortraitScope(examId.value, classId.value, mark.mark_id, {
          version_no: detail.value!.version_no!,
          can_use_in_portrait: mark.can_use_in_portrait ?? true,
        })
      ).data;
      detail.value!.version_no = result.version_no;
      ElMessage.success("画像使用范围已更新");
    } catch (e) {
      mark.can_use_in_portrait = !mark.can_use_in_portrait;
      throw e;
    }
  });
}
async function saveRow() {
  await run(async () => {
    if (!detail.value?.can_edit || !selectedRow.value) return;
    await api.marksSave(examId.value, classId.value, {
      version_no: detail.value.version_no,
      marks: Object.values(selectedRow.value.scores).map((mark) => ({
        mark_id: mark.mark_id,
        can_use_in_portrait: mark.can_use_in_portrait,
        is_absent: mark.is_absent,
        values: Object.fromEntries(
          mark.items.map((item) => [item.id, item.score_value ?? null]),
        ),
      })),
    });
    rowVisible.value = false;
    await loadDetail();
    ElMessage.success("成绩已保存");
  });
}
</script>

<template>
  <ReListPresentation
    ><div class="exam-page" v-loading="loading">
      <ReListHeading :title="view === 'exams' ? '考试管理' : '考试成绩录入'"
        ><template #actions
          ><template v-if="view === 'exams' && options?.can_config"
            ><el-button @click="openSubjects">科目管理</el-button
            ><ActionButton intent="create" @click="editExam()"
              >新增考试</ActionButton
            ></template
          ></template
        ></ReListHeading
      >
      <section class="exam-body">
        <el-form
          inline
          class="erp-query-form"
          :disabled="busy"
          @submit.prevent="queryChanged()"
        >
          <el-form-item label="学期"
            ><el-select
              v-model="termId"
              style="width: 230px"
              @change="termChanged"
              ><el-option
                v-for="t in options?.terms"
                :key="t.id"
                :value="t.id"
                :label="t.name" /></el-select
          ></el-form-item>
          <template v-if="view !== 'exams'"
            ><el-form-item label="考试"
              ><el-select
                v-model="examId"
                placeholder="请选择考试"
                style="width: 240px"
                @change="
                  classId = '';
                  gradeLevel = undefined;
                  queryChanged();
                "
                ><el-option
                  v-for="e in exams"
                  :key="e.id"
                  :value="e.id"
                  :label="e.exam_name" /></el-select
            ></el-form-item>
            <el-form-item label="年级"
              ><el-select
                v-model="gradeLevel"
                clearable
                placeholder="全部年级"
                style="width: 140px"
                @change="
                  classId = '';
                  queryChanged();
                "
                ><el-option
                  v-for="g in [
                    ...new Set(
                      detail?.classes.map((c) => c.grade_level).filter(Boolean),
                    ),
                  ].sort()"
                  :key="g"
                  :value="g!"
                  :label="`${g}年级`" /></el-select
            ></el-form-item>
            <el-form-item label="班级"
              ><el-select
                v-model="classId"
                placeholder="请选择本班"
                style="width: 220px"
                @change="queryChanged()"
                ><el-option
                  v-for="c in visibleClasses"
                  :key="c.id"
                  :value="c.id"
                  :label="c.name" /></el-select
            ></el-form-item>
            <el-form-item label="学生"
              ><el-input
                v-model="keyword"
                placeholder="姓名或学号"
                clearable
                style="width: 170px" /></el-form-item
            ><el-form-item
              ><el-button type="primary" native-type="submit"
                >查询</el-button
              ></el-form-item
            ></template
          >
        </el-form>
        <template v-if="view === 'exams'"
          ><div class="erp-list-panel">
            <el-table
              :data="exams.slice((examPage - 1) * 20, examPage * 20)"
              empty-text="暂无考试安排"
              ><el-table-column
                prop="exam_name"
                label="考试名称"
                min-width="180"
              /><el-table-column label="考试日期" min-width="210"
                ><template #default="{ row }"
                  >{{ row.start_date }} 至 {{ row.end_date }}</template
                ></el-table-column
              ><el-table-column label="安排"
                ><template #default="{ row }"
                  ><el-tag :type="row.is_confirmed ? 'success' : 'info'">{{
                    row.is_confirmed
                      ? "已确认"
                      : row.cancellation_reason
                        ? "已取消安排"
                        : "待确认"
                  }}</el-tag></template
                ></el-table-column
              ><el-table-column label="成绩提交进度" width="150"
                ><template #default="{ row }">{{
                  row.class_count
                    ? `${row.submitted_count} / ${row.class_count}班已提交`
                    : "待确认安排"
                }}</template></el-table-column
              ><el-table-column label="成绩状态" width="130"
                ><template #default="{ row }">{{
                  row.status_code === "published" ? "已发布" : "未发布"
                }}</template></el-table-column
              ><el-table-column label="操作" width="300"
                ><template #default="{ row }"
                  ><template
                    v-if="
                      !row.is_confirmed &&
                      !row.cancellation_reason &&
                      options?.can_config
                    "
                    ><el-button link type="primary" @click="editExam(row)"
                      >修改</el-button
                    ><el-button link type="primary" @click="confirmExam(row)"
                      >确认安排</el-button
                    ><el-button link type="danger" @click="removeExam(row)"
                      >删除</el-button
                    ></template
                  ><el-button
                    v-else-if="row.cancellation_reason && options?.can_config"
                    link
                    type="primary"
                    @click="confirmExam(row)"
                    >恢复安排</el-button
                  ><el-button
                    v-else-if="
                      row.is_confirmed &&
                      row.status_code !== 'published' &&
                      options?.can_config
                    "
                    link
                    type="danger"
                    @click="cancelArrangement(row)"
                    >取消安排</el-button
                  ><span v-else-if="!options?.can_config" class="secondary"
                    >在考试成绩发布中查看</span
                  ><el-button
                    v-if="
                      options?.can_config &&
                      (row.is_confirmed || row.cancellation_reason)
                    "
                    link
                    type="primary"
                    @click="editExam(row)"
                    >{{
                      row.status_code === "published" ? "查看科目" : "考试科目"
                    }}</el-button
                  ></template
                ></el-table-column
              ></el-table
            ><ListPagination
              v-model:current-page="examPage"
              :page-size="20"
              :total="exams.length"
              layout="total,prev,pager,next"
            /></div
        ></template>
        <template v-else-if="detail">
          <section class="exam-summary">
            <div>
              <strong>{{ detail.exam.exam_name }}</strong
              ><el-tag
                :type="
                  detail.exam.status_code === 'published' ? 'success' : 'info'
                "
                >{{
                  detail.exam.status_code === "published" ? "已发布" : "未发布"
                }}</el-tag
              ><span v-if="selectedClass"
                >{{ selectedClass.name }} ·
                {{ labels[selectedClass.status_code] }}</span
              >
            </div>
            <div class="class-metrics">
              <div>
                <span>本班参考学生</span
                ><strong>{{ detail.student_count }}<small>人</small></strong>
              </div>
              <div>
                <span>应录科次</span
                ><strong>{{ detail.expected_count }}</strong>
              </div>
              <div>
                <span>已完成科次</span
                ><strong>{{ detail.completed_count }}</strong>
              </div>
              <div>
                <span>缺考科次</span><strong>{{ detail.absent_count }}</strong>
              </div>
            </div>
          </section>
          <el-alert
            v-if="selectedClass?.return_reason"
            class="grade-return-notice"
            title="退回原因"
            :description="selectedClass.return_reason"
            type="warning"
            show-icon
            :closable="false"
          />
          <div class="grade-tools">
            <div class="grade-tool-actions">
              <template v-if="detail.can_edit"
                ><el-button v-if="detail.can_configure !== false" :disabled="busy" @click="openConfig"
                  >评分设置</el-button
                ><ActionButton
                  intent="download"
                  :disabled="busy"
                  @click="getTemplate"
                  >下载模板</ActionButton
                ><el-upload
                  :auto-upload="false"
                  :show-file-list="false"
                  accept=".xlsx"
                  :disabled="busy"
                  :on-change="importFile"
                  ><ActionButton intent="import" :disabled="busy"
                    >导入成绩</ActionButton
                  ></el-upload
                ></template
              ><ActionButton
                v-if="hasPerms('education:grade:export')"
                intent="download"
                :disabled="busy"
                @click="exportAll"
                >导出成绩</ActionButton
              >
            </div>
            <el-button
              v-if="detail.can_edit && detail.can_submit !== false"
              type="primary"
              :loading="busy"
              @click="submitClass"
              >提交本班全部成绩</el-button
            >
          </div>
          <div class="erp-list-panel">
            <el-table :data="detail.rows" row-key="id"
              ><el-table-column
                prop="class_name"
                label="班级"
                min-width="160"
              /><el-table-column
                prop="student_no"
                label="学号"
                width="150"
              /><el-table-column
                prop="student_name"
                label="姓名"
                width="100"
                fixed="left"
              />
              <el-table-column
                v-for="s in detail.subjects"
                :key="s.id"
                :label="s.name"
                min-width="185"
                ><template #default="{ row }"
                  ><template v-if="row.scores[s.id]"
                    ><span>{{
                      row.scores[s.id].is_absent
                        ? "缺考"
                        : (row.scores[s.id].score_value ?? "未录入")
                    }}</span></template
                  ><span v-else class="secondary">—</span></template
                ></el-table-column
              >
              <el-table-column label="总分" width="90"
                ><template #default="{ row }"
                  ><strong>{{ total(row) ?? "—" }}</strong></template
                ></el-table-column
              ><el-table-column label="操作" width="100" fixed="right"
                ><template #default="{ row }"
                  ><el-button link type="primary" @click="openRow(row)">{{
                    detail.can_edit ? "录入分数" : "详情"
                  }}</el-button></template
                ></el-table-column
              ></el-table
            >
            <ListPagination
              v-model:current-page="page"
              v-model:page-size="pageSize"
              :total="detail.total"
              @current-change="queryChanged(false)"
              @size-change="queryChanged()"
            />
          </div>
        </template>
        <div v-else class="erp-list-panel empty-grades">
          <el-table :data="[]" empty-text="暂无本班考试成绩"
            ><el-table-column label="学生" min-width="160" /><el-table-column
              label="班级"
              min-width="180" /><el-table-column
              label="各科成绩"
              min-width="240" /><el-table-column
              label="总分"
              width="120" /></el-table
          ><ListPagination :total="0" :current-page="1" :page-size="10" />
        </div>
      </section>
    </div>
    <el-dialog
      v-model="subjectVisible"
      title="考试科目管理"
      width="min(900px,94vw)"
      ><el-form inline class="erp-query-form" @submit.prevent="searchSubjects"
        ><el-form-item label="科目名称"
          ><el-input
            v-model="subjectFilters.keyword"
            clearable
            placeholder="请输入科目名称"
            style="width: 220px" /></el-form-item
        ><el-form-item label="状态"
          ><el-select
            v-model="subjectFilters.status"
            clearable
            placeholder="全部状态"
            style="width: 140px"
            ><el-option label="启用" value="true" /><el-option
              label="停用"
              value="false" /></el-select></el-form-item
        ><el-form-item
          ><el-button type="primary" native-type="submit">查询</el-button
          ><el-button @click="resetSubjects">重置</el-button></el-form-item
        ></el-form
      >
      <div class="catalog-toolbar">
        <ActionButton intent="create" @click="editSubject()"
          >新增科目</ActionButton
        ><span class="secondary">共 {{ filteredSubjects.length }} 门科目</span>
      </div>
      <div class="erp-list-panel">
        <el-table
          :data="
            filteredSubjects.slice(
              (subjectPage - 1) * subjectPageSize,
              subjectPage * subjectPageSize,
            )
          "
          empty-text="暂无符合条件的科目"
          ><el-table-column
            prop="name"
            label="科目名称"
            min-width="200"
          /><el-table-column
            prop="sort_no"
            label="排序"
            width="100"
          /><el-table-column label="状态" width="120"
            ><template #default="{ row }"
              ><el-tag :type="row.is_active ? 'success' : 'info'">{{
                row.is_active ? "启用" : "停用"
              }}</el-tag></template
            ></el-table-column
          ><el-table-column label="操作" width="100"
            ><template #default="{ row }"
              ><el-button link type="primary" @click="editSubject(row)"
                >编辑</el-button
              ></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="subjectPage"
          v-model:page-size="subjectPageSize"
          :total="filteredSubjects.length"
          @size-change="subjectPage = 1"
        />
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="subjectVisible = false">关闭</el-button>
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="subjectEditVisible"
      :title="subjectForm.id ? '编辑科目' : '新增科目'"
      width="min(480px,94vw)"
      append-to-body
      ><el-form label-position="top" :disabled="busy"
        ><el-form-item label="科目名称" required
          ><el-input
            v-model="subjectForm.name"
            maxlength="128"
            placeholder="请输入科目名称" /></el-form-item
        ><el-form-item label="显示顺序"
          ><el-input-number
            v-model="subjectForm.sort_no"
            :min="0"
            :max="9999"
            controls-position="right"
            style="width: 100%" /></el-form-item
        ><el-form-item label="状态"
          ><el-switch
            v-model="subjectForm.is_active"
            active-text="启用"
            inactive-text="停用" /></el-form-item></el-form
      ><template #footer
        ><div class="erp-form-actions">
          <el-button @click="subjectEditVisible = false">取消</el-button
          ><el-button type="primary" :loading="busy" @click="saveSubject"
            >保存</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="examVisible"
      :title="
        subjectOnly
          ? examReadonly
            ? '查看年级考试科目'
            : '设置年级考试科目'
          : editingId
            ? '修改考试'
            : '新增全校统考'
      "
      width="min(860px,94vw)"
      ><div class="exam-settings-scroll">
        <div v-if="subjectOnly" class="arrangement-heading">
          <strong>{{ examForm.exam_name }}</strong
          ><span>{{ examForm.dates.join(" 至 ") }}</span
          ><el-tag v-if="examReadonly" type="info">已发布 · 只读</el-tag>
        </div>
        <el-form label-position="top" :disabled="busy || examReadonly"
          ><template v-if="!subjectOnly"
            ><el-form-item label="考试名称" required
              ><el-input
                v-model="examForm.exam_name"
                placeholder="例如：2026年11月月考"
                maxlength="128" /></el-form-item
            ><el-form-item label="学期" required
              ><el-select
                v-model="examForm.term_id"
                style="width: 100%"
                @change="
                  examForm.dates = [];
                  refreshGrades();
                "
                ><el-option
                  v-for="t in options?.terms"
                  :key="t.id"
                  :label="t.name"
                  :value="t.id" /></el-select></el-form-item
            ><el-form-item label="考试类型" required
              ><el-select v-model="examForm.exam_type_code" style="width: 100%"
                ><el-option
                  v-for="t in options?.exam_types"
                  :key="t.value"
                  :label="t.label"
                  :value="t.value" /></el-select></el-form-item
            ><el-form-item label="考试日期" required
              ><el-date-picker
                v-model="examForm.dates"
                type="daterange"
                value-format="YYYY-MM-DD"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
                @change="refreshGrades"
                style="width: 100%" /></el-form-item
          ></template>
          <div class="catalog-toolbar">
            <strong>各年级考试科目</strong
            ><el-button
              v-if="!examReadonly"
              :disabled="!previousExam || !gradeRows.length || gradesLoading"
              @click="copyPrevious"
              >沿用上次考试</el-button
            >
          </div>
          <div class="erp-list-panel" v-loading="gradesLoading">
            <el-table
              :data="gradeRows"
              :empty-text="
                examForm.dates.length
                  ? '暂无在读参考班级，请核对班级成员'
                  : '选择考试日期后显示参考年级'
              "
              ><el-table-column label="年级" width="100"
                ><template #default="{ row }">{{
                  ["", "一年级", "二年级", "三年级"][row.grade_level]
                }}</template></el-table-column
              ><el-table-column label="参考对象" width="140"
                ><template #default="{ row }"
                  >{{ row.class_count }}个班 ·
                  {{ row.student_count }}人</template
                ></el-table-column
              ><el-table-column label="考试科目" min-width="300"
                ><template #default="{ row }"
                  ><el-select
                    v-model="row.subject_ids"
                    multiple
                    filterable
                    collapse-tags
                    collapse-tags-tooltip
                    :max-collapse-tags="4"
                    placeholder="请选择该年级科目"
                    :disabled="busy || examReadonly || gradesLoading"
                    style="width: 100%"
                    ><el-option
                      v-for="s in options?.subjects"
                      :key="s.id"
                      :label="s.name"
                      :value="s.id"
                      :disabled="
                        !s.is_active && !row.subject_ids.includes(s.id)
                      " /></el-select></template></el-table-column
            ></el-table>
          </div>
        </el-form>
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="examVisible = false">取消</el-button
          ><el-button
            v-if="!examReadonly"
            type="primary"
            :loading="busy"
            :disabled="gradesLoading"
            @click="saveExam"
            >{{ subjectOnly ? "保存科目设置" : "保存考试" }}</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="configVisible"
      title="本班评分设置"
      width="min(860px,94vw)"
      top="5vh"
      :close-on-click-modal="false"
    >
      <div class="settings-body">
        <div class="settings-context">
          <strong>{{ selectedExam?.exam_name }}</strong
          ><span>{{ selectedClass?.name }}</span>
        </div>
        <section class="settings-card">
          <div class="settings-heading">
            <strong><span class="settings-step">1</span>科目与满分</strong>
          </div>
          <el-form inline class="erp-query-form" :disabled="busy">
            <el-form-item label="设置科目"
              ><el-select
                v-model="configSubjectId"
                style="width: 220px"
                @change="chooseConfig"
                ><el-option
                  v-for="c in detail?.configs"
                  :key="c.id"
                  :value="c.id"
                  :label="c.subject_name" /></el-select
            ></el-form-item>
            <el-form-item v-if="configForm" label="科目满分"
              ><div class="full-score-field">
                <el-input-number
                  v-model="configForm.full_score"
                  :precision="1"
                  :min="1"
                  :max="10000"
                  :controls="false"
                  @change="changeSubjectFullScore"
                /><span class="field-unit">分</span>
              </div></el-form-item
            >
          </el-form>
        </section>
        <section v-if="configForm" class="settings-card">
          <div class="settings-heading">
            <strong><span class="settings-step">2</span>评分项与占比</strong
            ><ActionButton
              intent="create"
              :disabled="busy"
              @click="addScoreItem"
              >新增评分项</ActionButton
            >
          </div>
          <el-table :data="configForm.items" class="score-items">
            <el-table-column label="评分项名称" min-width="170"
              ><template #default="{ row }"
                ><el-input
                  v-model="row.item_name"
                  maxlength="128"
                  placeholder="如：卷面成绩"
                  :disabled="busy" /></template
            ></el-table-column>
            <el-table-column label="分项满分" width="175"
              ><template #default="{ row }"
                ><el-input-number
                  v-model="row.full_score"
                  :min="0.01"
                  :max="10000"
                  :precision="2"
                  :controls="false"
                  :disabled="busy" /></template
            ></el-table-column>
            <el-table-column label="占总成绩（%）" width="175"
              ><template #default="{ row }"
                ><el-input-number
                  v-model="row.weight_ratio"
                  :min="0"
                  :max="100"
                  :precision="2"
                  :controls="false"
                  :disabled="busy" /></template
            ></el-table-column>
            <el-table-column label="操作" width="70"
              ><template #default="{ $index }"
                ><el-button
                  link
                  type="danger"
                  :disabled="busy || configForm.items.length === 1"
                  @click="configForm.items.splice($index, 1)"
                  >移除</el-button
                ></template
              ></el-table-column
            >
          </el-table>
          <div class="weight-total">
            <span>占比合计</span
            ><el-tag
              :type="
                Math.abs(
                  configForm.items.reduce(
                    (s, i) => s + Number(i.weight_ratio),
                    0,
                  ) - 100,
                ) < 0.00001
                  ? 'success'
                  : 'warning'
              "
              >{{
                Number(
                  configForm.items
                    .reduce((s, i) => s + Number(i.weight_ratio), 0)
                    .toFixed(2),
                )
              }}% / 100%</el-tag
            >
          </div>
        </section>
        <section v-if="configForm" class="settings-card level-settings">
          <div class="settings-heading">
            <strong><span class="settings-step">3</span>成绩等级</strong
            ><span class="secondary"
              >科目满分 {{ configForm.full_score }} 分 · 精确到0.1分</span
            >
          </div>
          <el-table
            :data="configForm.level_rules"
            row-key="level_code"
            class="level-ranges"
          >
            <el-table-column prop="level_label" label="等级" min-width="120" />
            <el-table-column label="最低分（含）" min-width="190"
              ><template #default="{ row }"
                ><el-input-number
                  v-model="row.min_score"
                  :min="0"
                  :max="configForm.full_score"
                  :precision="1"
                  :step="0.1"
                  :controls="false"
                  :disabled="busy" /></template
            ></el-table-column>
            <el-table-column label="最高分（含）" min-width="190"
              ><template #default="{ row }"
                ><el-input-number
                  v-model="row.max_score"
                  :min="0"
                  :max="configForm.full_score"
                  :precision="1"
                  :step="0.1"
                  :controls="false"
                  :disabled="busy" /></template
            ></el-table-column>
          </el-table>
        </section>
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button :disabled="busy" @click="configVisible = false"
            >取消</el-button
          ><el-button type="primary" :loading="busy" @click="saveConfig"
            >保存该科设置</el-button
          >
        </div></template
      >
    </el-dialog>
    <el-dialog
      v-model="rowVisible"
      :title="`${selectedRow?.student_name || ''} · ${detail?.can_edit ? '录入分数' : '成绩详情'}`"
      width="min(760px,94vw)"
      ><div v-if="selectedRow" class="student-detail">
        <section
          v-for="s in detail?.subjects.filter((s) => selectedRow!.scores[s.id])"
          :key="s.id"
          class="subject-card"
        >
          <template v-if="selectedRow.scores[s.id]"
            ><div class="subject-heading">
              <div class="subject-identity">
                <strong>{{ s.name }}</strong
                ><el-tag
                  :type="
                    selectedRow.scores[s.id].is_absent ? 'warning' : 'info'
                  "
                  size="small"
                  >{{
                    selectedRow.scores[s.id].is_absent
                      ? "原考缺考"
                      : calculated(selectedRow.scores[s.id]) == null
                        ? "未录入"
                        : gradeLabel(selectedRow.scores[s.id], s.id) || "已录入"
                  }}</el-tag
                >
              </div>
              <el-button
                size="small"
                plain
                :disabled="busy"
                @click="showHistory(selectedRow.scores[s.id])"
                >修改历史</el-button
              >
            </div>
            <div class="subject-result">
              <div class="score-summary">
                <span>原考成绩</span>
                <div class="score-value">
                  <strong
                    :class="{
                      'score-empty':
                        selectedRow.scores[s.id].is_absent ||
                        calculated(selectedRow.scores[s.id]) == null,
                    }"
                    >{{
                      selectedRow.scores[s.id].is_absent
                        ? "—"
                        : (calculated(selectedRow.scores[s.id]) ?? "—")
                    }}</strong
                  ><span>/ {{ selectedRow.scores[s.id].full_score }} 分</span>
                </div>
              </div>
              <el-checkbox
                v-if="detail?.can_edit"
                v-model="selectedRow.scores[s.id].is_absent"
                :disabled="busy"
                >缺考</el-checkbox
              >
            </div>
            <div
              v-if="detail?.can_set_portrait"
              class="portrait-scope-control"
            >
              <el-checkbox
                v-model="selectedRow.scores[s.id].can_use_in_portrait"
                :disabled="busy"
                @change="changePortraitScope(selectedRow.scores[s.id])"
                >纳入学生画像</el-checkbox
              >
            </div>
            <div class="item-section-title">成绩分项</div>
            <div
              v-for="item in selectedRow.scores[s.id].items"
              :key="item.id"
              class="item-line"
            >
              <span
                >{{ item.item_name
                }}<small
                  >满分{{ item.full_score }} · 占{{ item.weight_ratio }}%</small
                ></span
              ><el-input-number
                v-if="detail?.can_edit"
                :key="`${item.id}-${busy}-${selectedRow.scores[s.id].is_absent}`"
                v-model="item.score_value"
                :min="0"
                :max="item.full_score"
                :disabled="selectedRow.scores[s.id].is_absent || busy"
                :precision="2"
              /><strong v-else>{{
                selectedRow.scores[s.id].is_absent
                  ? "—"
                  : (item.score_value ?? "未录入")
              }}</strong>
            </div>
            <div
              v-if="selectedRow.scores[s.id].followups.length"
              class="follow-list"
            >
              <div v-for="f in selectedRow.scores[s.id].followups" :key="f.id">
                <el-tag size="small">{{
                  f.kind_key === "makeup" ? "补考" : "重修"
                }}</el-tag
                ><span
                  >{{ f.attempt_date }} · {{ f.score_value }} /
                  {{ f.full_score }}分</span
                >
                <p>{{ f.explanation }}</p>
              </div>
            </div>
            <el-button
              v-if="
                detail?.exam.status_code === 'published' &&
                options?.can_entry &&
                (selectedRow.scores[s.id].is_absent ||
                  selectedRow.scores[s.id].level === 'fail' ||
                  (!selectedRow.scores[s.id].level &&
                    (selectedRow.scores[s.id].score_value ?? 10000) <
                      selectedRow.scores[s.id].full_score * 0.6))
              "
              link
              type="primary"
              @click="openFollowup(selectedRow, selectedRow.scores[s.id])"
              >登记补考 / 重修</el-button
            ></template
          >
        </section>
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="rowVisible = false">关闭</el-button
          ><el-button
            v-if="detail?.can_edit"
            type="primary"
            :loading="busy"
            @click="saveRow"
            >保存成绩</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="followVisible"
      title="登记补考 / 重修"
      width="min(520px,94vw)"
      ><el-form label-position="top" :disabled="busy"
        ><el-form-item label="记录类型"
          ><el-radio-group v-model="followForm.kind_key"
            ><el-radio-button value="makeup">补考</el-radio-button
            ><el-radio-button value="retake"
              >重修</el-radio-button
            ></el-radio-group
          ></el-form-item
        ><el-form-item label="日期" required
          ><el-date-picker
            v-model="followForm.attempt_date"
            value-format="YYYY-MM-DD" /></el-form-item
        ><el-form-item label="本次分数" required
          ><el-input-number
            v-model="followForm.score_value"
            :min="0"
            :max="followMark?.full_score || 100"
            :precision="2" /></el-form-item
        ><el-form-item label="说明" required
          ><el-input
            v-model="followForm.explanation"
            type="textarea"
            :rows="3"
            maxlength="1000" /></el-form-item></el-form
      ><template #footer
        ><div class="erp-form-actions">
          <el-button @click="followVisible = false">取消</el-button
          ><el-button type="primary" :loading="busy" @click="saveFollowup"
            >保存记录</el-button
          >
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="historyVisible"
      title="成绩修改历史"
      width="min(820px,94vw)"
      ><div class="erp-list-panel">
        <el-table :data="historyRows"
          ><el-table-column label="时间" width="180"
            ><template #default="{ row }">{{
              formatDateTime(row.created_at, "—")
            }}</template></el-table-column
          ><el-table-column
            prop="reason"
            label="原因"
            min-width="140"
          /><el-table-column label="修改前"
            ><template #default="{ row }"
              >{{
                row.before.is_absent
                  ? "缺考"
                  : (row.before.score_value ?? "未录入")
              }}
              <div v-if="row.before.level_label" class="secondary">
                等级：{{ row.before.level_label }}
              </div>
              <div
                v-for="i in row.before.items"
                :key="i.name"
                class="secondary"
              >
                {{ i.name }}：{{ i.value ?? "未录入" }}
              </div></template
            ></el-table-column
          ><el-table-column label="修改后"
            ><template #default="{ row }"
              >{{
                row.after.is_absent
                  ? "缺考"
                  : (row.after.score_value ?? "未录入")
              }}
              <div v-if="row.after.level_label" class="secondary">
                等级：{{ row.after.level_label }}
              </div>
              <div v-for="i in row.after.items" :key="i.name" class="secondary">
                {{ i.name }}：{{ i.value ?? "未录入" }}
              </div></template
            ></el-table-column
          ></el-table
        ><ListPagination
          v-model:current-page="historyPage"
          :page-size="20"
          :total="historyTotal"
          layout="total,prev,pager,next"
          @current-change="loadHistory"
        />
      </div>
      <template #footer
        ><div class="erp-form-actions">
          <el-button @click="historyVisible = false">关闭</el-button>
        </div></template
      ></el-dialog
    >
    <el-dialog
      v-model="errorsVisible"
      title="导入未完成，请修改后重新导入"
      width="min(680px,94vw)"
      ><el-table :data="importErrors" max-height="50vh"
        ><el-table-column
          prop="row"
          label="Excel行号"
          width="110" /><el-table-column
          prop="message"
          label="问题" /></el-table
      ><template #footer
        ><div class="erp-form-actions">
          <el-button @click="errorsVisible = false">关闭</el-button>
        </div></template
      ></el-dialog
    >
  </ReListPresentation>
</template>
<style scoped>
.exam-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.exam-summary > .class-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}
.class-metrics span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.class-metrics strong {
  display: block;
  margin-top: 8px;
  font-size: 24px;
}
.class-metrics small {
  display: inline;
  font-size: 13px;
  margin-left: 6px;
  font-weight: 400;
}
.exam-settings-scroll {
  max-height: 68vh;
  overflow: auto;
  padding-right: 4px;
}
.arrangement-heading {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  padding: 16px;
  background: var(--el-fill-color-light);
  border-radius: 10px;
  margin-bottom: 20px;
}
.arrangement-heading span {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.exam-body {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  padding: 24px;
  box-shadow: var(--el-box-shadow-lighter);
}
.exam-body > .exam-summary {
  margin-bottom: 20px;
}
.catalog-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  gap: 16px;
}
.grade-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 20px;
}
.grade-tool-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}
.grade-tool-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.grade-return-notice {
  margin-bottom: 20px;
}
.grade-return-notice :deep(.el-alert__description) {
  line-height: 1.6;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.full-score-field {
  display: inline-flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 8px;
  white-space: nowrap;
}
.settings-card .full-score-field :deep(.el-input-number) {
  width: 140px;
  flex: 0 0 140px;
}
.full-score-field .field-unit {
  margin-left: 0;
  flex: none;
}
.exam-summary {
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  padding: 20px;
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.exam-summary > div,
.summary-actions,
.grade-tools {
  display: flex;
  gap: 14px;
  align-items: center;
  flex-wrap: wrap;
}
.exam-summary strong {
  font-size: 18px;
}
.summary-actions {
  justify-content: space-between;
}
.secondary {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.settings-body {
  max-height: calc(90vh - 150px);
  overflow-y: auto;
  padding-right: 4px;
}
.settings-context {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 16px;
  margin-bottom: 20px;
  color: var(--el-text-color-secondary);
}
.settings-context strong {
  color: var(--el-text-color-primary);
}
.settings-card {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  padding: 18px;
  margin-top: 16px;
}
.settings-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 16px;
}
.settings-heading strong {
  display: flex;
  align-items: center;
  gap: 10px;
}
.settings-step {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-size: 13px;
}
.settings-card .erp-query-form {
  margin-bottom: 0;
}
.settings-card :deep(.el-input-number) {
  max-width: 145px;
  width: 100%;
}
.field-unit {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
}
.student-detail {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 65vh;
  overflow: auto;
}
.subject-card {
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  padding: 18px;
}
.subject-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}
.subject-identity {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex-wrap: wrap;
}
.subject-identity > strong {
  font-size: 16px;
}
.subject-heading > .el-button {
  flex-shrink: 0;
}
.subject-result {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 20px;
  background: var(--el-fill-color-extra-light);
  border-radius: 8px;
  margin-bottom: 18px;
}
.score-summary > span {
  display: block;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 6px;
}
.score-value {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.score-value > strong {
  font-size: 32px;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
  color: var(--el-color-primary);
}
.score-value > strong.score-empty {
  color: var(--el-text-color-placeholder);
}
.score-value > span {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.portrait-scope-control {
  margin-bottom: 12px;
}
.item-section-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary);
  padding-bottom: 8px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.item-line {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  padding: 12px 0;
}
.item-line > strong {
  font-size: 18px;
  font-variant-numeric: tabular-nums;
}
.item-line small {
  display: block;
  color: var(--el-text-color-secondary);
  margin-top: 5px;
  font-size: 12px;
}
.follow-list {
  background: var(--el-fill-color-light);
  padding: 12px;
  border-radius: 8px;
  margin: 12px 0;
}
.follow-list span {
  margin-left: 10px;
}
.follow-list p {
  margin: 8px 0;
  white-space: pre-wrap;
}
.weight-total {
  text-align: right;
  padding: 16px;
  color: var(--el-text-color-secondary);
}
</style>
