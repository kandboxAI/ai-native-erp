<script setup lang="ts">
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage, ElMessageBox, type FormInstance } from "element-plus";
import { hasPerms } from "@/utils/auth";
import EvaluationTemplates from "./templates.vue";
import {
  createLessonEvaluationTask,
  deleteLessonEvaluationTask,
  getLessonEvaluationOptions,
  getLessonEvaluationTask,
  getLessonEvaluationTasks,
  publishLessonEvaluationTask,
  reviewLessonEvaluationScore,
  saveLessonEvaluationScore,
  updateLessonEvaluationTask,
  voidLessonEvaluationTask,
  type LessonEvaluationAssignment,
  type LessonEvaluationEntry,
  type LessonEvaluationOptions,
  type LessonEvaluationStatus,
  type LessonEvaluationTask,
} from "@plugins/edu/web/src/api/educationEvaluation";

/** el-table 插槽中的行（Record<PropertyKey, any>） */
type TableRow = Record<PropertyKey, any>;

defineOptions({ name: "EduLessonEvaluations" });

const weekdayNames = [
  "",
  "周一",
  "周二",
  "周三",
  "周四",
  "周五",
  "周六",
  "周日",
];
const statuses = [
  ["draft", "草稿"],
  ["pending_evaluation", "待评课"],
  ["evaluating", "评课中"],
  ["pending_review", "待审核"],
  ["approved", "已通过"],
  ["returned", "已退回"],
  ["voided", "已作废"],
] as [LessonEvaluationStatus, string][];
const auditActions: Record<string, string> = {
  create: "创建",
  update: "修改",
  publish: "下达",
  void: "作废",
  save: "保存评分",
  submit: "提交评课",
  approve: "审核通过",
  return: "退回",
};
const canManage = computed(() =>
  hasPerms("education:lesson-evaluation:manage"),
);
const templatesVisible = ref(false);
async function refreshTemplates() {
  if (canManage.value) await loadOptions();
}
const canApprove = computed(() =>
  hasPerms("education:lesson-evaluation:approve"),
);
const loading = ref(false);
const saving = ref(false);
const rows = ref<LessonEvaluationTask[]>([]);
const total = ref(0);
const options = ref<LessonEvaluationOptions>();
const detail = ref<LessonEvaluationTask>();
const detailVisible = ref(false);
const formVisible = ref(false);
const scoreVisible = ref(false);
const editingId = ref("");
const activeAssignment = ref<LessonEvaluationAssignment>();
const formRef = ref<FormInstance>();
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  evaluation_type_code: "",
  status_code: "",
  mine: "all",
});
const form = reactive({
  evaluation_type_code: "",
  schedule_entry_id: "",
  scheduled_date: "",
  teacher_id: "",
  template_id: "",
  evaluator_user_ids: [] as string[],
  deadline_at: "",
  remark: "",
  save_as_draft: false,
});
const scoreForm = reactive({
  scores: {} as Record<string, number>,
  highlights: "",
  issues: "",
  suggestions: "",
});
const evaluationTypes = computed(() => options.value?.evaluation_types || []);
const selectedEntry = computed(() =>
  options.value?.entries.find((row) => row.id === form.schedule_entry_id),
);
const availableEvaluators = computed(() =>
  (options.value?.evaluators || []).filter(
    (row) =>
      form.evaluation_type_code !== "peer" ||
      (row.is_teacher && row.teacher_id !== form.teacher_id),
  ),
);
const scoreTotal = computed(() =>
  Object.values(scoreForm.scores).reduce(
    (sum, value) => sum + Number(value || 0),
    0,
  ),
);
const scoreLevel = computed(() => {
  const value = scoreTotal.value;
  if (value >= 90) return "优秀";
  if (value >= 80) return "良好";
  if (value >= 60) return "及格";
  return "不及格";
});

function statusTag(status: LessonEvaluationStatus) {
  if (status === "approved") return "success";
  if (status === "voided") return "info";
  if (status === "returned") return "danger";
  return "warning";
}
function teacherRole(code: string) {
  return code === "lead" ? "主讲" : code === "assistant" ? "助教" : code;
}
function formatEntry(entry: LessonEvaluationEntry) {
  const lead =
    entry.teachers.find((t) => t.teacher_role_code === "lead") ||
    entry.teachers[0];
  return `${entry.class_name} · ${entry.course_name} · ${weekdayNames[entry.weekday]}${entry.slot_name}${lead?.teacher_name ? ` · ${lead.teacher_name}` : ""}`;
}
function resetQuery() {
  Object.assign(query, {
    page: 1,
    page_size: 20,
    keyword: "",
    evaluation_type_code: "",
    status_code: "",
    mine: "all",
  });
  load();
}
async function load() {
  loading.value = true;
  try {
    const { data } = await getLessonEvaluationTasks({
      ...query,
      keyword: query.keyword || undefined,
      evaluation_type_code: query.evaluation_type_code || undefined,
      status_code: query.status_code || undefined,
    });
    rows.value = data.list;
    total.value = data.total;
  } finally {
    loading.value = false;
  }
}
async function loadOptions(day?: string) {
  const { data } = await getLessonEvaluationOptions(
    day ||
      form.scheduled_date ||
      new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Shanghai" }),
  );
  options.value = data;
}
async function ensureOptions(open: boolean) {
  if (!open || options.value) return;
  try {
    await loadOptions();
  } catch (error) {
    message(getHttpErrorMessage(error, "读取课堂评价选项失败"), {
      type: "error",
    });
  }
}
function resetForm() {
  Object.assign(form, {
    evaluation_type_code: evaluationTypes.value[0]?.value || "",
    schedule_entry_id: "",
    scheduled_date: new Date().toLocaleDateString("sv-SE", {
      timeZone: "Asia/Shanghai",
    }),
    teacher_id: "",
    template_id: options.value?.templates[0]?.id || "",
    evaluator_user_ids: [],
    deadline_at: "",
    remark: "",
    save_as_draft: false,
  });
}
async function openCreate() {
  editingId.value = "";
  resetForm();
  await loadOptions(form.scheduled_date);
  formVisible.value = true;
}
async function openEdit(row: TableRow) {
  if (!options.value) await loadOptions();
  const { data } = await getLessonEvaluationTask(row.id);
  await loadOptions(data.scheduled_date);
  editingId.value = row.id;
  Object.assign(form, {
    evaluation_type_code: data.evaluation_type_code,
    schedule_entry_id: data.schedule_entry_id,
    scheduled_date: data.scheduled_date,
    teacher_id: data.teacher_id,
    template_id: data.template_id,
    evaluator_user_ids: [...(data.evaluator_user_ids || [])],
    deadline_at: data.deadline_at_value || "",
    remark: data.remark || "",
    save_as_draft: true,
  });
  formVisible.value = true;
}
function entryChanged() {
  const teachers = selectedEntry.value?.teachers || [];
  form.teacher_id =
    (teachers.find((t) => t.teacher_role_code === "lead") || teachers[0])
      ?.teacher_id || "";
  filterEvaluators();
}
function filterEvaluators() {
  form.evaluator_user_ids = form.evaluator_user_ids.filter((id) =>
    availableEvaluators.value.some((e) => e.user_id === id),
  );
}
function dateDisabled(value: Date) {
  if (!options.value) return false;
  const pad = (n: number) => String(n).padStart(2, "0");
  const day = `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return (
    value < today ||
    day < options.value.term.start_date ||
    day > options.value.term.end_date
  );
}
let dateSequence = 0;
async function scheduledDateChanged() {
  const request = ++dateSequence;
  form.schedule_entry_id = "";
  form.teacher_id = "";
  if (options.value) options.value = { ...options.value, entries: [] };
  if (!form.scheduled_date) return;
  try {
    const { data } = await getLessonEvaluationOptions(form.scheduled_date);
    if (request === dateSequence) options.value = data;
  } catch (error) {
    if (request === dateSequence)
      message(getHttpErrorMessage(error, "读取所选日期课次失败"), {
        type: "error",
      });
  }
}
async function saveTask(draft: boolean) {
  await formRef.value?.validate();
  const payload = {
    ...form,
    remark: form.remark || undefined,
    save_as_draft: draft,
  };
  saving.value = true;
  try {
    if (editingId.value)
      await updateLessonEvaluationTask(editingId.value, payload);
    else await createLessonEvaluationTask(payload);
    ElMessage.success(draft ? "草稿已保存" : "任务已下达");
    formVisible.value = false;
    await load();
  } finally {
    saving.value = false;
  }
}
async function showDetail(row: TableRow) {
  const { data } = await getLessonEvaluationTask(row.id);
  detail.value = data;
  detailVisible.value = true;
}
async function quickAction(
  row: TableRow,
  action: "publish" | "void" | "delete",
) {
  if (action === "publish") {
    await ElMessageBox.confirm(
      "下达后评分模板及评课人不可修改，确定继续吗？",
      "下达任务",
      {
        confirmButtonClass: "app-button-success",
        type: "warning"
      },
    );
    await publishLessonEvaluationTask(row.id);
  } else if (action === "void") {
    const { value } = await ElMessageBox.prompt("请输入作废原因", "作废任务", {
      confirmButtonClass: "app-button-danger",
      inputPattern: /\S{2,}/,
      inputErrorMessage: "至少输入2个字符",
      type: "warning"
    });
    await voidLessonEvaluationTask(row.id, value);
  } else {
    await ElMessageBox.confirm("确定删除该草稿吗？", "删除草稿", {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    });
    await deleteLessonEvaluationTask(row.id);
  }
  ElMessage.success("操作成功");
  await load();
}
function openScore(row: TableRow) {
  const assignment = detail.value?.assignments.find((a) => a.id === row.id);
  if (!assignment) return;
  activeAssignment.value = assignment;
  Object.assign(scoreForm, {
    scores: { ...(assignment.scores || {}) },
    highlights: assignment.highlights || "",
    issues: assignment.issues || "",
    suggestions: assignment.suggestions || "",
  });
  scoreVisible.value = true;
}
async function writeScore(submit: boolean) {
  if (!activeAssignment.value) return;
  saving.value = true;
  try {
    const { data } = await saveLessonEvaluationScore(
      activeAssignment.value.id,
      {
        scores: { ...scoreForm.scores },
        highlights: scoreForm.highlights,
        issues: scoreForm.issues,
        suggestions: scoreForm.suggestions,
      },
      submit,
    );
    ElMessage.success(submit ? "评课已提交审核" : "评分草稿已保存");
    scoreVisible.value = false;
    detail.value = data;
    await load();
  } finally {
    saving.value = false;
  }
}
async function review(assignment: TableRow, approved: boolean) {
  let note = "";
  if (!approved) {
    const result = await ElMessageBox.prompt("请输入退回原因", "退回评课", {
      confirmButtonClass: "app-button-warning",
      inputPattern: /\S+/,
      inputErrorMessage: "退回原因必填",
      type: "warning"
    });
    note = result.value;
  } else
    await ElMessageBox.confirm(
      "审核通过后授课教师将收到通知并可查看完整结果，确定通过吗？",
      "审核通过",
      {
        confirmButtonClass: "app-button-success",
        type: "warning"
      },
    );
  const { data } = await reviewLessonEvaluationScore(
    assignment.id,
    approved,
    note || undefined,
  );
  detail.value = data;
  ElMessage.success(approved ? "审核已通过" : "已退回修改");
  await load();
}

const todoRoute = useRoute();
const todoAssignmentId = computed(() => typeof todoRoute.query.assignment_id === "string" ? todoRoute.query.assignment_id : "");
watch([() => todoRoute.path === "/education/lesson-evaluations" ? todoRoute.query.record_id : undefined, todoAssignmentId], async ([id, assignmentId]) => {
  if (typeof id !== "string" || !id) return;
  try {
    await showDetail({ id });
    const assignment = detail.value?.assignments.find(row => row.id === assignmentId);
    if (assignment?.can_score) openScore(assignment);
  } catch {
    ElMessage.error("无法打开该听评课记录");
  }
}, { immediate: true });

onMounted(async () => {
  await Promise.all([
    load(),
    canManage.value ? loadOptions() : Promise.resolve(),
  ]);
});
</script>

<template>
  <ReListPresentation>
  <div class="main list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>听评课管理</template>
      </ReListHeading>
      <section class="list-query-panel">
        <el-form class="list-filters" inline @submit.prevent>
          <el-form-item label="任务"
            ><el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入任务编号/备注"
              @keyup.enter="load"
          /></el-form-item>
          <el-form-item label="类型"
            ><el-select
              v-model="query.evaluation_type_code"
              clearable
              style="width: 170px"
              @visible-change="ensureOptions"
              ><el-option
                v-for="item in evaluationTypes"
                :key="item.value"
                :label="item.label"
                :value="item.value" /></el-select
          ></el-form-item>
          <el-form-item label="状态"
            ><el-select v-model="query.status_code" clearable style="width: 130px"
              ><el-option
                v-for="item in statuses"
                :key="item[0]"
                :label="item[1]"
                :value="item[0]" /></el-select
          ></el-form-item>
          <el-form-item label="范围"
            ><el-select v-model="query.mine" style="width: 130px"
              ><el-option label="全部" value="all" /><el-option
                label="我评的课"
                value="assigned" /><el-option
                label="我的课程"
                value="taught" /></el-select
          ></el-form-item>
          <el-form-item
            ><el-button
              data-list-query="search"
              type="primary"
              @click="
                query.page = 1;
                load();
              "
              >查询</el-button
            ><el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            ></el-form-item
          >
        </el-form>
        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          border
        >
          <el-table-column prop="task_no" label="任务编号" min-width="175" />
          <el-table-column
            prop="evaluation_type_label"
            label="类型"
            width="145"
          />
          <el-table-column prop="course_name" label="课程" min-width="220"
            ><template #default="{ row }"
              ><div>{{ row.course_name }}</div>
              <div class="muted">
                {{ row.class_name }} · {{ row.teacher_name }}
              </div></template
            ></el-table-column
          >
          <el-table-column prop="scheduled_date" label="听课安排" min-width="175"
            ><template #default="{ row }"
              ><div>{{ row.scheduled_date }} {{ row.slot_name }}</div>
              <div class="muted">{{ row.room_name }}</div></template
            ></el-table-column
          >
          <el-table-column prop="approved_count" label="评课进度" width="110"
            ><template #default="{ row }"
              >{{ row.approved_count }}/{{ row.assignment_count }}</template
            ></el-table-column
          >
          <el-table-column prop="status_label" label="状态" width="115"
            ><template #default="{ row }"
              ><el-tag :type="statusTag(row.status_code)">{{
                row.status_label
              }}</el-tag
              ><el-tag v-if="row.is_overdue" type="danger" class="overdue"
                >逾期</el-tag
              ></template
            ></el-table-column
          >
          <el-table-column prop="deadline_at" label="截止时间" min-width="150" />
          <el-table-column label="操作" width="230" fixed="right"
            ><template #default="{ row }"
              ><el-button data-action="view" link type="primary" @click="showDetail(row)"
                >详情</el-button
              ><el-button
                data-list-action="edit"
                v-if="canManage && row.status_code === 'draft'"
                link
                type="primary"
                @click="openEdit(row)"
                >编辑</el-button
              ><el-button
                data-action="success"
                v-if="canManage && row.status_code === 'draft'"
                link
                type="success"
                @click="quickAction(row, 'publish')"
                >下达</el-button
              ><el-dropdown v-if="canManage"
                ><el-button data-action="neutral" link type="primary">更多</el-button
                ><template #dropdown
                  ><el-dropdown-menu
                    ><el-dropdown-item
                      data-action="danger"
                      v-if="row.status_code === 'draft'"
                      @click="quickAction(row, 'delete')"
                      >删除草稿</el-dropdown-item
                    ><el-dropdown-item
                      data-action="danger"
                      v-if="
                        !['draft', 'approved', 'voided'].includes(row.status_code)
                      "
                      @click="quickAction(row, 'void')"
                      >作废任务</el-dropdown-item
                    ></el-dropdown-menu
                  ></template
                ></el-dropdown
              ></template
            ></el-table-column
          >

        <template #list-actions
          ><el-button v-if="hasPerms('education:lesson-evaluation:template')" @click="templatesVisible = true"
            >模板管理</el-button
          ><el-button data-action="primary" v-if="canManage" type="primary" @click="openCreate"
            >安排听评课</el-button
          ></template
        >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              class="pager"
              :total="total"
              @change="load"
          /></template>
        </ReListTable>
      </section>
    </section>

    <el-dialog v-model="templatesVisible" title="听评课模板管理" width="92%" top="5vh"
      append-to-body destroy-on-close @closed="refreshTemplates">
      <EvaluationTemplates v-if="templatesVisible" />
    </el-dialog>

    <el-dialog
      v-model="formVisible"
      :title="editingId ? '编辑听评课草稿' : '安排听评课'"
      width="760px"
      destroy-on-close
      @closed="dateSequence++"
    >
      <el-form ref="formRef" :model="form" label-width="105px">
        <el-form-item
          label="听课类型"
          prop="evaluation_type_code"
          :rules="[{ required: true, message: '请选择类型' }]"
          ><el-radio-group
            v-model="form.evaluation_type_code"
            @change="filterEvaluators"
            ><el-radio-button
              v-for="item in evaluationTypes"
              :key="item.value"
              :value="item.value"
              >{{ item.label }}</el-radio-button
            ></el-radio-group
          ></el-form-item
        >
        <el-form-item
          label="听课日期"
          prop="scheduled_date"
          :rules="[{ required: true, message: '请选择听课日期' }]"
        >
          <el-date-picker
            v-model="form.scheduled_date"
            type="date"
            value-format="YYYY-MM-DD"
            :disabled-date="dateDisabled"
            @change="scheduledDateChanged"
            placeholder="先选日期，再选当天实际课次"
          />
        </el-form-item>
        <el-alert
          v-if="options?.calendar_note"
          :title="options.calendar_note"
          type="info"
          :closable="false"
        />
        <el-form-item
          label="课表课程"
          prop="schedule_entry_id"
          :rules="[{ required: true, message: '请选择当前已发布课表课程' }]"
          ><el-select
            v-model="form.schedule_entry_id"
            :disabled="!form.scheduled_date"
            filterable
            style="width: 100%"
            @change="entryChanged"
            ><el-option
              v-for="entry in options?.entries || []"
              :key="entry.id"
              :label="formatEntry(entry)"
              :value="entry.id" /></el-select
        ></el-form-item>
        <el-row :gutter="16"
          ><el-col :span="24"
            ><el-form-item
              label="授课教师"
              prop="teacher_id"
              :rules="[{ required: true, message: '请选择授课教师' }]"
              ><el-select
                v-model="form.teacher_id"
                style="width: 100%"
                @change="filterEvaluators"
                ><el-option
                  v-for="t in selectedEntry?.teachers || []"
                  :key="t.teacher_id"
                  :label="`${t.teacher_name || t.teacher_id}（${teacherRole(t.teacher_role_code)}）`"
                  :value="t.teacher_id" /></el-select></el-form-item></el-col
        ></el-row>
        <el-form-item
          label="评分模板"
          prop="template_id"
          :rules="[{ required: true, message: '请选择评分模板' }]"
          ><el-select v-model="form.template_id" style="width: 100%"
            ><el-option
              v-for="item in options?.templates || []"
              :key="item.id"
              :label="item.template_name"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item
          label="评课人"
          prop="evaluator_user_ids"
          :rules="[
            {
              required: true,
              type: 'array',
              min: 1,
              message: '至少选择一位评课人',
            },
          ]"
          ><el-select
            v-model="form.evaluator_user_ids"
            multiple
            filterable
            style="width: 100%"
            ><el-option
              v-for="item in availableEvaluators"
              :key="item.user_id"
              :label="
                item.name + (item.teacher_no ? `（${item.teacher_no}）` : '')
              "
              :value="item.user_id" /></el-select
        ></el-form-item>
        <el-form-item
          label="提交截止"
          prop="deadline_at"
          :rules="[{ required: true, message: '请选择提交截止时间' }]"
          ><el-date-picker
            v-model="form.deadline_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            style="width: 100%"
        /></el-form-item>
        <el-form-item label="安排说明"
          ><el-input
            v-model="form.remark"
            type="textarea"
            maxlength="500"
            show-word-limit
        /></el-form-item>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="formVisible = false">取消</el-button
        ><el-button data-action="primary" :loading="saving" @click="saveTask(true)"
          >保存草稿</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="saveTask(false)"
          >保存并下达</el-button
        ></template
      >
    </el-dialog>

    <el-drawer v-model="detailVisible" title="听评课任务详情" size="72%">
      <template v-if="detail">
        <el-descriptions :column="3" border
          ><el-descriptions-item label="任务编号">{{
            detail.task_no
          }}</el-descriptions-item
          ><el-descriptions-item label="类型">{{
            detail.evaluation_type_label
          }}</el-descriptions-item
          ><el-descriptions-item label="状态"
            ><el-tag :type="statusTag(detail.status_code)">{{
              detail.status_label
            }}</el-tag
            ><el-tag v-if="detail.is_overdue" type="danger" class="overdue"
              >逾期</el-tag
            ></el-descriptions-item
          ><el-descriptions-item label="课程"
            >{{ detail.class_name }} ·
            {{ detail.course_name }}</el-descriptions-item
          ><el-descriptions-item label="授课教师">{{
            detail.teacher_name
          }}</el-descriptions-item
          ><el-descriptions-item label="时间地点"
            >{{ detail.scheduled_date }} {{ detail.slot_name }} ·
            {{ detail.room_name }}</el-descriptions-item
          ><el-descriptions-item label="模板">{{
            detail.template_name
          }}</el-descriptions-item
          ><el-descriptions-item label="截止时间">{{
            detail.deadline_at
          }}</el-descriptions-item
          ><el-descriptions-item label="附件"
            ><span class="muted"
              >本期暂不支持上传（预留）</span
            ></el-descriptions-item
          ></el-descriptions
        >
        <h3>评课记录</h3>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :data="detail.assignments"
          row-key="id"
          highlight-current-row
          :current-row-key="todoAssignmentId"
          border
          ><el-table-column
            prop="evaluator_name"
            label="评课人"
            min-width="120"
          /><el-table-column prop="status_label" label="状态" width="120"
            ><template #default="{ row }"
              ><el-tag :type="statusTag(row.status_code)">{{
                row.status_label
              }}</el-tag
              ><el-tag v-if="row.is_overdue" type="danger" class="overdue"
                >逾期</el-tag
              ></template
            ></el-table-column
          ><el-table-column
            prop="total_score"
            label="总分"
            width="80"
          /><el-table-column
            prop="score_level_label"
            label="结论"
            width="90"
          /><el-table-column
            prop="submitted_at"
            label="提交时间"
            min-width="145"
          /><el-table-column label="操作" width="210"
            ><template #default="{ row }"
              ><el-button
                data-action="edit"
                v-if="row.can_score"
                link
                type="primary"
                @click="openScore(row)"
                >填写评课</el-button
              ><template
                v-if="canApprove && row.status_code === 'pending_review'"
                ><el-button data-action="success" link type="success" @click="review(row, true)"
                  >通过</el-button
                ><el-button data-action="warning" link type="danger" @click="review(row, false)"
                  >退回</el-button
                ></template
              ><el-popover
                v-if="row.total_score != null"
                width="380"
                trigger="click"
                ><template #reference
                  ><el-button data-action="view" link>查看结果</el-button></template
                >
                <div v-for="item in row.dimension_scores" :key="item.key">
                  {{ item.label }}：{{ item.score }} / {{ item.max_score }}
                </div>
                <el-divider />
                <p><b>课堂亮点：</b>{{ row.highlights }}</p>
                <p><b>存在问题：</b>{{ row.issues }}</p>
                <p><b>改进建议：</b>{{ row.suggestions }}</p>
                <p v-if="row.review_note">
                  <b
                    >审核意见{{
                      row.reviewer_name ? `（${row.reviewer_name}）` : ""
                    }}：</b
                  >{{ row.review_note }}
                </p></el-popover
              ></template
            ></el-table-column
          ></ReListTable
        >
        <template v-if="detail.void_reason">
          <h3>作废原因</h3>
          <p class="muted">{{ detail.void_reason }}</p>
        </template>
        <template v-if="detail.audits?.length">
          <h3>操作记录</h3>
          <el-timeline
            ><el-timeline-item
              v-for="log in detail.audits"
              :key="log.id"
              :timestamp="log.created_at || ''"
              >{{ log.actor_name || "系统" }} ·
              {{ auditActions[log.action_code] || log.action_code }}：{{
                log.content
              }}</el-timeline-item
            ></el-timeline
          >
        </template>
      </template>
    </el-drawer>

    <el-dialog
      v-model="scoreVisible"
      title="填写听评课"
      width="780px"
      destroy-on-close
    >
      <template v-if="detail?.template_snapshot"
        ><div
          v-for="dimension in detail.template_snapshot"
          :key="dimension.key"
          class="score-section"
        >
          <div class="score-title">
            {{ dimension.label }}（{{ dimension.weight }}分）
          </div>
          <el-form label-width="210px"
            ><el-form-item
              v-for="item in dimension.items"
              :key="item.key"
              :label="item.label"
              ><el-input-number
                v-model="scoreForm.scores[item.key]"
                :min="0"
                :max="item.max_score"
                :precision="1"
              /><span class="muted score-max"
                >/ {{ item.max_score }}分 {{ item.description }}</span
              ></el-form-item
            ></el-form
          >
        </div>
        <el-alert
          :title="`当前总分：${scoreTotal.toFixed(1)}，${scoreLevel}`"
          :type="scoreTotal >= 60 ? 'success' : 'warning'"
          :closable="false" /><el-form label-width="90px" class="comments"
          ><el-form-item label="课堂亮点" required
            ><el-input
              v-model="scoreForm.highlights"
              type="textarea"
              maxlength="3000" /></el-form-item
          ><el-form-item label="存在问题" required
            ><el-input
              v-model="scoreForm.issues"
              type="textarea"
              maxlength="3000" /></el-form-item
          ><el-form-item label="改进建议" required
            ><el-input
              v-model="scoreForm.suggestions"
              type="textarea"
              maxlength="3000" /></el-form-item></el-form
      ></template>
      <template #footer
        ><el-button data-action="neutral" @click="scoreVisible = false">取消</el-button
        ><el-button data-action="primary" :loading="saving" @click="writeScore(false)">保存</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="writeScore(true)"
          >提交审核</el-button
        ></template
      >
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.title {
  font-size: 18px;
  font-weight: 600;
}

.hint,
.muted {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.pager {
  justify-content: flex-end;
  margin-top: 16px;
}

.overdue {
  margin-left: 5px;
}

.score-section {
  margin-bottom: 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.score-title {
  margin-bottom: 10px;
  font-weight: 600;
}

.score-max {
  margin-left: 10px;
}

.comments {
  margin-top: 18px;
}

h3 {
  margin: 20px 0 12px;
}
</style>
