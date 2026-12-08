<script setup lang="ts">
import { getHttpErrorMessage } from "@/utils/http/index";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import {
  ElMessage,
  ElMessageBox,
  type FormInstance,
  type FormRules,
} from "element-plus";
import { hasPerms } from "@/utils/auth";
import {
  confirmScheduleChange,
  createScheduleChange,
  getScheduleChangeDetail,
  getScheduleChangeList,
  getScheduleChangeOptions,
  reviewScheduleChange,
  getScheduleSubstitutes,
  type ScheduleChangeEntry,
  type ScheduleChangeItem,
  type ScheduleChangeOptions,
  type ScheduleChangeStatus,
  type ScheduleChangeType,
} from "@plugins/edu/web/src/api/education";

import type { SubstituteCandidate } from "@plugins/edu/web/src/api/educationTeacherLeave";

defineOptions({ name: "EduScheduleChanges" });

const typeOptions: { value: ScheduleChangeType; label: string }[] = [
  { value: "swap", label: "调课" },
  { value: "substitute", label: "代课" },
  { value: "self_study", label: "改自习" },
];
const statusOptions: { value: ScheduleChangeStatus; label: string }[] = [
  { value: "pending_counterpart", label: "待相关教师确认" },
  { value: "pending_approval", label: "待审批" },
  { value: "approved", label: "已通过" },
  { value: "rejected", label: "教务科已驳回" },
  { value: "withdrawn", label: "已撤回" },
];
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

const loading = ref(false);
const saving = ref(false);
const rows = ref<ScheduleChangeItem[]>([]);
const total = ref(0);
const options = ref<ScheduleChangeOptions>();
const targetOptions = ref<ScheduleChangeOptions>();
const createVisible = ref(false);
const detailVisible = ref(false);
const detail = ref<ScheduleChangeItem>();
const formRef = ref<FormInstance>();
const canApply = computed(() => hasPerms("education:schedule-change:apply"));
const canApprove = computed(() =>
  hasPerms("education:schedule-change:approve"),
);

const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  change_type_code: "" as "" | ScheduleChangeType,
  status_code: "" as "" | ScheduleChangeStatus,
});
const form = reactive({
  change_type_code: "substitute" as ScheduleChangeType,
  applicant_teacher_id: "",
  original_entry_id: "",
  original_date: "",
  target_entry_id: "",
  target_date: "",
  counterpart_teacher_id: "",
  reason: "",
});
const rules: FormRules = {
  change_type_code: [
    { required: true, message: "请选择申请类型", trigger: "change" },
  ],
  applicant_teacher_id: [
    { required: true, message: "请选择申请教师", trigger: "change" },
  ],
  original_entry_id: [
    { required: true, message: "请选择调课课程", trigger: "change" },
  ],
  original_date: [
    { required: true, message: "请选择调课日期", trigger: "change" },
  ],
  reason: [
    { required: true, message: "请填写申请原因", trigger: "blur" },
    { min: 2, max: 500, message: "原因长度为2至500字", trigger: "blur" },
  ],
};

const applicantEntries = computed(() =>
  (options.value?.entries || []).filter((entry) =>
    [entry.lead_teacher_id, entry.assistant_teacher_id].includes(
      form.applicant_teacher_id,
    ),
  ),
);
const originalEntry = computed(() =>
  options.value?.entries.find((entry) => entry.id === form.original_entry_id),
);
const targetEntry = computed(() =>
  targetOptions.value?.entries.find(
    (entry) => entry.id === form.target_entry_id,
  ),
);
const targetEntries = computed(() => {
  const original = originalEntry.value;
  if (!original) return [];
  return (targetOptions.value?.entries || []).filter(
    (entry) =>
      entry.id !== original.id &&
      entry.class_id === original.class_id &&
      !entry.joint_group_no &&
      entry.consecutive_periods === original.consecutive_periods &&
      entry.lead_teacher_id !== form.applicant_teacher_id,
  );
});
const substituteTeachers = ref<SubstituteCandidate[]>([]);
const substitutesLoading = ref(false);
const substitutesError = ref("");
let substituteVersion = 0;
watch(
  () => [form.original_entry_id, form.original_date, form.applicant_teacher_id],
  async () => {
    const version = ++substituteVersion;
    substituteTeachers.value = [];
    substitutesError.value = "";
    form.counterpart_teacher_id = "";
    if (!form.original_entry_id || !form.original_date) {
      substitutesLoading.value = false;
      return;
    }
    substitutesLoading.value = true;
    try {
      const { data } = await getScheduleSubstitutes({
        entry_id: form.original_entry_id,
        on_date: form.original_date,
      });
      if (version === substituteVersion)
        substituteTeachers.value = data.candidates.filter(
          (t) => t.teacher_id !== form.applicant_teacher_id,
        );
    } catch (error) {
      if (version === substituteVersion)
        substitutesError.value = getHttpErrorMessage(error, "读取空闲教师失败");
    } finally {
      if (version === substituteVersion) substitutesLoading.value = false;
    }
  },
);
const pageStats = computed(() => ({
  pendingCounterpart: rows.value.filter(
    (row) => row.status_code === "pending_counterpart",
  ).length,
  pendingEducation: rows.value.filter(
    (row) => row.status_code === "pending_approval",
  ).length,
  approved: rows.value.filter((row) => row.status_code === "approved").length,
}));

function statusTag(status: ScheduleChangeStatus) {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  if (status === "withdrawn") return "info";
  return "warning";
}

function formatEntry(entry?: ScheduleChangeEntry) {
  if (!entry) return "—";
  return `${entry.class_name} · ${entry.course_name} · ${weekdayNames[entry.weekday]}${entry.slot_name}`;
}

function formatDateTime(value?: string) {
  if (!value) return "—";
  return value.replace("T", " ").slice(0, 16);
}

function localDateText(value: Date) {
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

function disabledDate(value: Date, entry?: ScheduleChangeEntry) {
  if (!options.value) return value.getTime() < Date.now() - 86400000;
  const day = localDateText(value);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return (
    value < today ||
    day < options.value.term.start_date ||
    day > options.value.term.end_date
  );
}

function originalDateDisabled(value: Date) {
  return disabledDate(value);
}

function targetDateDisabled(value: Date) {
  return disabledDate(value);
}

async function loadData() {
  loading.value = true;
  try {
    const { data } = await getScheduleChangeList({
      ...query,
      keyword: query.keyword || undefined,
      change_type_code: query.change_type_code || undefined,
      status_code: query.status_code || undefined,
    });
    rows.value = data.list;
    total.value = data.total;
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "读取调代课申请失败"));
  } finally {
    loading.value = false;
  }
}

async function loadOptions(onDate?: string) {
  const { data } = await getScheduleChangeOptions(onDate);
  options.value = data;
}

function resetQuery() {
  Object.assign(query, {
    page: 1,
    keyword: "",
    change_type_code: "",
    status_code: "",
  });
  loadData();
}

async function openCreate() {
  ++dateSequence;
  ++targetSequence;
  targetOptions.value = undefined;
  try {
    const day = new Date().toLocaleDateString("sv-SE", {
      timeZone: "Asia/Shanghai",
    });
    await loadOptions(day);
    Object.assign(form, {
      change_type_code: "substitute",
      applicant_teacher_id: options.value?.current_teacher_id || "",
      original_entry_id: "",
      original_date: day,
      target_entry_id: "",
      target_date: "",
      counterpart_teacher_id: "",
      reason: "",
    });
    createVisible.value = true;
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "读取申请选项失败"));
  }
}

function applicantChanged() {
  ++targetSequence;
  targetOptions.value = undefined;
  form.original_entry_id = "";
  form.target_entry_id = "";
  form.target_date = "";
  form.counterpart_teacher_id = "";
}

function originalEntryChanged() {
  form.counterpart_teacher_id = "";
  ++targetSequence;
  form.target_entry_id = "";
  form.target_date = "";
  targetOptions.value = undefined;
}

let dateSequence = 0;
async function originalDateChanged() {
  form.counterpart_teacher_id = "";
  form.original_entry_id = "";
  form.target_entry_id = "";
  form.target_date = "";
  targetOptions.value = undefined;
  ++targetSequence;
  const request = ++dateSequence;
  options.value = undefined;
  if (!form.original_date) return;
  try {
    const { data } = await getScheduleChangeOptions(form.original_date);
    if (request === dateSequence) options.value = data;
  } catch (error) {
    if (request === dateSequence) {
      options.value = undefined;
      ElMessage.error(
        getHttpErrorMessage(error, "所选日期没有可用课表，请先检查课表查询"),
      );
    }
  }
}

function targetEntryChanged() {
  // 日期先选；课程只来自这一天的正式安排。
}

let targetSequence = 0;
async function targetDateChanged() {
  const request = ++targetSequence;
  form.target_entry_id = "";
  targetOptions.value = undefined;
  if (!form.target_date) return;
  try {
    const { data } = await getScheduleChangeOptions(form.target_date);
    if (request !== targetSequence) return;
    if (data.plan.id !== options.value?.plan.id)
      throw Error("两个日期使用不同课表版本，不能直接互换，请分别申请调整");
    targetOptions.value = data;
  } catch (error) {
    if (request === targetSequence)
      ElMessage.error(getHttpErrorMessage(error, "读取目标日期课次失败"));
  }
}

function typeChanged() {
  ++targetSequence;
  targetOptions.value = undefined;
  form.target_entry_id = "";
  form.target_date = "";
  form.counterpart_teacher_id = "";
}

async function submit() {
  if (!(await formRef.value?.validate())) return;
  if (
    form.change_type_code === "swap" &&
    (!form.target_entry_id || !form.target_date)
  ) {
    ElMessage.warning("调课必须选择被调课程和日期");
    return;
  }
  saving.value = true;
  try {
    await createScheduleChange({
      ...form,
      target_entry_id:
        form.change_type_code === "swap" ? form.target_entry_id : undefined,
      target_date:
        form.change_type_code === "swap" ? form.target_date : undefined,
      counterpart_teacher_id:
        form.change_type_code === "substitute"
          ? form.counterpart_teacher_id || undefined
          : undefined,
    });
    ElMessage.success("申请已提交");
    createVisible.value = false;
    query.page = 1;
    await loadData();
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "提交失败"));
  } finally {
    saving.value = false;
  }
}

const detailOrg = ref<string>();
async function openDetail(row: any, orgId?: string) {
  try {
    const response = await getScheduleChangeDetail(row.id, orgId);
    detail.value = response.data;
    detailOrg.value = orgId;
    detailVisible.value = true;
  } catch (error: any) {
    ElMessage.error(getHttpErrorMessage(error, "读取申请详情失败"));
  }
}

const confirming = ref(false);
async function confirmCounterpart(source: unknown, approved: boolean) {
  const row = source as ScheduleChangeItem;
  if (!row.can_confirm || confirming.value) return;
  confirming.value = true;
  try {
    const { value } = await ElMessageBox.prompt(
      approved ? "确认后将提交教务审批，可填写确认意见。" : "请填写拒绝原因。",
      approved ? "确认调代课安排" : "拒绝调代课安排",
      {
        confirmButtonText: approved ? "同意安排" : "拒绝安排",
        cancelButtonText: "取消",
        inputValidator: value => !approved && !value?.trim()
          ? "请填写拒绝原因" : (value?.trim().length ?? 0) > 500 ? "意见不能超过500字" : true,
      }
    );
    const orgId = detail.value?.id === row.id ? detailOrg.value : undefined;
    await confirmScheduleChange(row.id, approved, value?.trim(), orgId);
    ElMessage.success(approved ? "已确认，等待教务审批" : "已拒绝安排");
    await loadData();
    if (detailVisible.value && detail.value?.id === row.id) await openDetail(row, orgId);
  } catch (error) {
    if (error !== "cancel" && error !== "close") {
      ElMessage.error(getHttpErrorMessage(error, "处理调代课申请失败"));
    }
  } finally {
    confirming.value = false;
  }
}

async function review(row: any, approved: boolean) {
  if (
    approved &&
    row.change_type_code === "substitute" &&
    !row.counterpart_teacher_id
  ) {
    await openAssignment(row);
    return;
  }
  try {
    const result = await ElMessageBox.prompt(
      approved ? "请填写审批意见（可选）" : "请填写驳回原因",
      approved ? "审批通过" : "驳回申请",
      {
        confirmButtonClass: approved
          ? "app-button-success"
          : "app-button-warning",
        confirmButtonText: approved ? "确认通过" : "确认驳回",
        cancelButtonText: "取消",
        inputPlaceholder: approved ? "同意" : "请输入明确原因",
        inputValidator: (value) =>
          approved || Boolean(value?.trim()) || "驳回原因不能为空",
        type: approved ? "success" : "warning",
      },
    );
    const orgId = detail.value?.id === row.id ? detailOrg.value : undefined;
    await reviewScheduleChange(row.id, approved, result.value?.trim(), orgId);
    ElMessage.success(approved ? "审批已通过" : "申请已驳回");
    await loadData();
    if (detailVisible.value && detail.value?.id === row.id)
      await openDetail(row, orgId);
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(getHttpErrorMessage(error, "审批操作失败"));
  }
}

const todoRoute = useRoute();
const assignmentVisible = ref(false),
  assignmentLoading = ref(false),
  assignmentSaving = ref(false);
const assignmentRow = ref<ScheduleChangeItem>();
const assignmentCandidates = ref<SubstituteCandidate[]>([]);
const assignmentTeacher = ref(""),
  assignmentNote = ref("");
async function openAssignment(row: ScheduleChangeItem) {
  assignmentRow.value = row;
  assignmentTeacher.value = "";
  assignmentNote.value = "";
  assignmentCandidates.value = [];
  assignmentVisible.value = true;
  assignmentLoading.value = true;
  try {
    const { data } = await getScheduleSubstitutes({
      entry_id: row.original_entry.id,
      on_date: row.original_date,
      change_id: row.id,
      org_id: detail.value?.id === row.id ? detailOrg.value : undefined,
    });
    assignmentCandidates.value = data.candidates;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "读取空闲教师失败"));
  } finally {
    assignmentLoading.value = false;
  }
}
async function approveAssignment() {
  if (!assignmentRow.value || assignmentSaving.value) return;
  if (!assignmentTeacher.value) {
    ElMessage.warning("请选择代课教师");
    return;
  }
  assignmentSaving.value = true;
  const row = assignmentRow.value;
  try {
    await reviewScheduleChange(
      row.id,
      true,
      assignmentNote.value.trim(),
      detail.value?.id === row.id ? detailOrg.value : undefined,
      assignmentTeacher.value,
    );
    assignmentVisible.value = false;
    ElMessage.success("已安排代课并审核通过");
    await loadData();
    if (detailVisible.value && detail.value?.id === row.id)
      await openDetail(row, detailOrg.value);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "安排代课失败"));
  } finally {
    assignmentSaving.value = false;
  }
}
watch(
  () =>
    todoRoute.path === "/education/schedule-changes"
      ? todoRoute.query.record_id
      : undefined,
  (id) => {
    const orgId = todoRoute.query.org_id;
    if (typeof id === "string" && id)
      void openDetail({ id }, typeof orgId === "string" ? orgId : undefined);
  },
  { immediate: true },
);

onMounted(loadData);
</script>

<template>
  <ReListPresentation>
  <div class="change-page list-page list-presentation-container">
    <ReListHeading data-list-key="index-0">
      <template #title>调代课管理</template>
    </ReListHeading>
<section class="stats-grid list-page-summary">
      <div class="stat-card">
        <span>本页申请</span><strong>{{ rows.length }}</strong>
      </div>
      <div class="stat-card orange">
        <span>待教师确认</span
        ><strong>{{ pageStats.pendingCounterpart }}</strong>
      </div>
      <div class="stat-card blue">
        <span>待教务审批</span><strong>{{ pageStats.pendingEducation }}</strong>
      </div>
      <div class="stat-card green">
        <span>已通过</span><strong>{{ pageStats.approved }}</strong>
      </div>
    </section>

    <section class="table-card list-section">

      <section class="list-query-panel">
        <div class="filter-row list-filters">
          <el-input
            v-model="query.keyword"
            clearable
            placeholder="请输入申请单号/原因"
            @keyup.enter="loadData"
          />
          <el-select
            v-model="query.change_type_code"
            clearable
            placeholder="请选择申请类型"
          >
            <el-option
              v-for="item in typeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <el-select v-model="query.status_code" clearable placeholder="请选择流程状态">
            <el-option
              v-for="item in statusOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <div class="list-query-actions">
            <el-button
              data-list-query="search"
              type="primary"
              @click="
                query.page = 1;
                loadData();
              "
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </div>
        </div>

        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="loadData"
          v-loading="loading"
          :data="rows"
          stripe
        >
          <el-table-column prop="change_no" label="申请单号" width="150" />
          <el-table-column prop="change_type_label" label="类型" width="82">
            <template #default="{ row }"
              ><el-tag effect="plain">{{
                row.change_type_label
              }}</el-tag></template
            >
          </el-table-column>
          <el-table-column
            label="申请教师"
            width="110"
            prop="applicant_teacher_name"
          />
          <el-table-column prop="original_entry" label="调课课程" min-width="250">
            <template #default="{ row }">
              <div class="course-main">
                {{ row.original_entry?.class_name }} ·
                {{ row.original_entry?.course_name }}
              </div>
              <small
                >{{ row.original_date }}
                {{ weekdayNames[row.original_entry?.weekday] }}
                {{ row.original_entry?.slot_name }}</small
              >
            </template>
          </el-table-column>
          <el-table-column prop="target_entry" label="调整安排" min-width="210">
            <template #default="{ row }">
              <template v-if="row.change_type_code === 'swap'">
                <div class="course-main">
                  与《{{ row.target_entry?.course_name }}》互换
                </div>
                <small
                  >{{ row.target_date }} {{ row.target_entry?.slot_name }}</small
                >
              </template>
              <template v-else-if="row.change_type_code === 'substitute'">
                <div class="course-main">
                  {{ row.counterpart_teacher_name ? `${row.counterpart_teacher_name}代课` : '听从安排' }}
                </div>
                <small>原日期与节次不变</small>
              </template>
              <template v-else>
                <div class="course-main">班级自习</div>
                <small>使用班级固定教室</small>
              </template>
            </template>
          </el-table-column>
          <el-table-column prop="status_label" label="状态" width="150">
            <template #default="{ row }"
              ><el-tag :type="statusTag(row.status_code)">{{
                row.status_label
              }}</el-tag></template
            >
          </el-table-column>
          <el-table-column prop="submitted_at" label="提交时间" width="150">
            <template #default="{ row }">{{
              formatDateTime(row.submitted_at)
            }}</template>
          </el-table-column>
          <el-table-column label="操作" width="210" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openDetail(row)"
                >详情</el-button
              >
              <template v-if="row.can_confirm">
                <el-button data-action="success" link type="success" :disabled="confirming" @click="confirmCounterpart(row, true)">同意安排</el-button>
                <el-button data-action="warning" link type="danger" :disabled="confirming" @click="confirmCounterpart(row, false)">拒绝</el-button>
              </template>
              <template
                v-if="canApprove && row.status_code === 'pending_approval'"
              >
                <el-button data-action="success" link type="success" @click="review(row, true)"
                  >通过</el-button
                >
                <el-button data-action="warning" link type="danger" @click="review(row, false)"
                  >驳回</el-button
                >
              </template>
            </template>
          </el-table-column>

          <template #list-actions
            ><el-button data-action="primary" v-if="canApply" type="primary" @click="openCreate">
              发起申请
            </el-button></template
          >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              class="pagination"
              :total="total"
              @change="loadData"
          /></template>
        </ReListTable>
      </section>
    </section>

    <el-dialog
      v-model="createVisible"
      title="发起调（代）课申请"
      width="680px"
      destroy-on-close
      @closed="
        dateSequence++;
        targetSequence++;
      "
    >
      <el-alert
        title="申请关联具体日期；审批通过后仅生成一次性课表变更。"
        type="info"
        :closable="false"
      />
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="104px"
        class="request-form"
      >
        <el-form-item label="申请类型" prop="change_type_code">
          <el-radio-group v-model="form.change_type_code" @change="typeChanged">
            <el-radio-button
              v-for="item in typeOptions"
              :key="item.value"
              :value="item.value"
              >{{ item.label }}</el-radio-button
            >
          </el-radio-group>
        </el-form-item>
        <el-form-item label="申请教师" prop="applicant_teacher_id">
          <el-select
            v-model="form.applicant_teacher_id"
            :disabled="!options?.can_choose_applicant"
            filterable
            @change="applicantChanged"
          >
            <el-option
              v-for="item in options?.teachers || []"
              :key="item.value"
              :label="`${item.label}（${item.code}）`"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="调整日期" prop="original_date">
          <el-date-picker
            v-model="form.original_date"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            :disabled-date="originalDateDisabled"
            @change="originalDateChanged"
            placeholder="先选择日期，自动读取当天正式课表"
          />
        </el-form-item>
        <el-form-item label="调课课程" prop="original_entry_id">
          <el-alert
            v-if="options?.calendar_note"
            :title="options.calendar_note"
            type="info"
            :closable="false"
          />
          <el-select
            v-model="form.original_entry_id"
            filterable
            :disabled="!form.original_date || !options"
            placeholder="选择该日期正式课表中的课程"
            @change="originalEntryChanged"
          >
            <el-option
              v-for="entry in applicantEntries"
              :key="entry.id"
              :label="formatEntry(entry)"
              :value="entry.id"
            />
          </el-select>
        </el-form-item>
        <template v-if="form.change_type_code === 'swap'">
          <el-form-item label="被调日期" required>
            <el-date-picker
              v-model="form.target_date"
              type="date"
              value-format="YYYY-MM-DD"
              :disabled-date="targetDateDisabled"
              @change="targetDateChanged"
              placeholder="先选日期，再选当天实际课程"
            />
          </el-form-item>
          <el-form-item label="被调课程" required>
            <el-select
              v-model="form.target_entry_id"
              filterable
              :disabled="!targetOptions"
              placeholder="同班级、同课时长度课程"
              @change="targetEntryChanged"
            >
              <el-option
                v-for="entry in targetEntries"
                :key="entry.id"
                :label="formatEntry(entry)"
                :value="entry.id"
              />
            </el-select>
          </el-form-item>
        </template>
        <el-form-item
            v-if="form.change_type_code === 'substitute'"
            label="代课教师"
          >
            <el-select
              v-model="form.counterpart_teacher_id"
              filterable
              :disabled="!originalEntry"
              :loading="substitutesLoading"
              placeholder="听从安排（由教务处指定）"
            >
              <el-option label="听从安排（由教务处指定）" value="" />
              <el-option
                v-for="item in substituteTeachers"
                :key="item.teacher_id"
                :label="`${item.teacher_name} · ${item.tags.join(' / ')}`"
                :value="item.teacher_id"
              >
                <span>{{ item.teacher_name }}</span>
                <el-tag
                  v-for="tag in item.tags"
                  :key="tag"
                  size="small"
                  class="ml-1"
                  >{{ tag }}</el-tag
                >
              </el-option>
            </el-select>
            <div v-if="substitutesError" class="substitute-hint">
              {{ substitutesError }}
            </div>
            <div
              v-else-if="
                originalEntry &&
                !substitutesLoading &&
                !substituteTeachers.length
              "
              class="substitute-hint"
            >
              该时段暂无可安排教师，可听从教务处安排或申请改自习。
            </div>
          </el-form-item>
        <el-form-item label="申请原因" prop="reason">
          <el-input
            v-model="form.reason"
            type="textarea"
            :rows="4"
            maxlength="500"
            show-word-limit
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="createVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submit"
          >提交申请</el-button
        >
      </template>
    </el-dialog>

    <el-dialog
        v-model="assignmentVisible"
        title="安排代课并审批"
        width="640px"
      >
        <el-form label-width="90px" v-loading="assignmentLoading">
          <el-form-item label="课程"
            >{{ formatEntry(assignmentRow?.original_entry) }} ·
            {{ assignmentRow?.original_date }}</el-form-item
          >
          <el-form-item label="代课教师" required>
            <el-select
              v-model="assignmentTeacher"
              filterable
              placeholder="选择该时段空闲的教师"
              style="width: 100%"
            >
              <el-option
                v-for="item in assignmentCandidates"
                :key="item.teacher_id"
                :value="item.teacher_id"
                :label="`${item.teacher_name} · ${item.tags.join(' / ')}`"
              >
                <span>{{ item.teacher_name }}</span
                ><el-tag
                  v-for="tag in item.tags"
                  :key="tag"
                  size="small"
                  class="ml-1"
                  >{{ tag }}</el-tag
                >
              </el-option>
            </el-select>
          </el-form-item>
          <el-form-item label="审批意见"
            ><el-input v-model="assignmentNote" type="textarea" maxlength="500"
          /></el-form-item>
        </el-form>
        <template #footer
          ><el-button @click="assignmentVisible = false">取消</el-button
          ><el-button
            type="primary"
            :loading="assignmentSaving"
            :disabled="assignmentLoading || !assignmentTeacher"
            @click="approveAssignment"
            >安排并通过</el-button
          ></template
        >
      </el-dialog>
    <el-drawer v-model="detailVisible" title="调代课申请详情" size="620px">
      <template v-if="detail">
        <div class="detail-head">
          <div>
            <span>{{ detail.change_no }}</span>
            <h2>{{ detail.change_type_label }}申请</h2>
          </div>
          <el-tag :type="statusTag(detail.status_code)" size="large">{{
            detail.status_label
          }}</el-tag>
        </div>
        <el-descriptions :column="1" border>
          <el-descriptions-item label="申请教师"
            >{{ detail.applicant_teacher_name }}（{{
              detail.applicant_teacher_no
            }}）</el-descriptions-item
          >
          <el-descriptions-item label="调课课程">{{
            formatEntry(detail.original_entry)
          }}</el-descriptions-item>
          <el-descriptions-item label="调课日期">{{
            detail.original_date
          }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.target_entry" label="被调课程"
            >{{ formatEntry(detail.target_entry) }} ·
            {{ detail.target_date }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="detail.counterpart_teacher_name"
            label="相关教师"
            >{{ detail.counterpart_teacher_name }}（{{
              detail.counterpart_teacher_no
            }}）</el-descriptions-item
          >
          <el-descriptions-item label="申请原因">{{
            detail.reason
          }}</el-descriptions-item>
          <el-descriptions-item label="教师意见">{{
            detail.counterpart_note || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="教务意见">{{
            detail.review_note || "—"
          }}</el-descriptions-item>
        </el-descriptions>
        <h3 class="timeline-title">流程记录</h3>
        <el-timeline>
          <el-timeline-item
            v-for="item in detail.audits"
            :key="item.id"
            :timestamp="formatDateTime(item.created_at)"
            placement="top"
          >
            <strong>{{ item.event_label }}</strong>
            <p>{{ item.note || item.to_status_label }}</p>
          </el-timeline-item>
        </el-timeline>
        <div v-if="detail.can_confirm" class="drawer-actions">
          <el-button type="danger" :disabled="confirming" @click="confirmCounterpart(detail, false)">拒绝安排</el-button>
          <el-button type="success" :disabled="confirming" @click="confirmCounterpart(detail, true)">同意安排</el-button>
        </div>
        <div
          v-if="canApprove && detail.status_code === 'pending_approval'"
          class="drawer-actions"
        >
          <el-button data-action="warning" type="danger" @click="review(detail, false)"
            >驳回</el-button
          >
          <el-button data-action="success" type="success" @click="review(detail, true)"
            >审批通过</el-button
          >
        </div>
      </template>
    </el-drawer>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.substitute-hint {
  width: 100%;
  margin-top: 6px;
  color: var(--el-color-warning);
  font-size: 13px;
}
.change-page {
  min-height: calc(100vh - 110px);
  padding: 20px;
  color: #1d344b;
  background: #f4f7fb;
}

.hero-card,
.table-card,
.stat-card {
  background: #fff;
  border: 1px solid #e3eaf2;
  box-shadow: 0 8px 28px rgb(33 68 103 / 6%);
}

.hero-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24px 28px;
  background: linear-gradient(125deg, #fff 42%, #edf6ff);
  border-radius: 14px;
}

.eyebrow {
  font-size: 11px;
  font-weight: 700;
  color: #2475d2;
  letter-spacing: 1.4px;
}

h1,
h2,
h3,
p {
  margin: 0;
}

h1 {
  margin-top: 5px;
  font-size: 26px;
}

.hero-card p {
  margin-top: 7px;
  color: #718197;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin: 14px 0;
}

.stat-card {
  padding: 17px 20px;
  border-top: 3px solid #7f91a5;
  border-radius: 12px;
}

.stat-card span {
  display: block;
  font-size: 13px;
  color: #7d8ca0;
}

.stat-card strong {
  display: block;
  margin-top: 8px;
  font-size: 25px;
}

.stat-card.orange {
  border-top-color: #e79a35;
}

.stat-card.blue {
  border-top-color: #2f7ed9;
}

.stat-card.green {
  border-top-color: #27a672;
}

.table-card {
  padding: 18px;
  border-radius: 14px;
}

.filter-row {
  display: grid;
  grid-template-columns: 260px 160px 190px auto auto 1fr;
  gap: 10px;
  margin-bottom: 16px;
}

.course-main {
  font-weight: 600;
  color: #304a64;
}

.course-main + small,
td small {
  display: block;
  margin-top: 4px;
  color: #8996a7;
}

.pagination {
  justify-content: flex-end;
  margin-top: 18px;
}

.request-form {
  margin-top: 20px;
}

.request-form :deep(.el-select) {
  width: 100%;
}

.request-form :deep(.el-date-editor) {
  width: 100%;
}

.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}

.detail-head span {
  font-size: 12px;
  color: #8291a4;
}

.detail-head h2 {
  margin-top: 4px;
}

.timeline-title {
  margin: 26px 0 18px;
  font-size: 17px;
}

.el-timeline p {
  margin-top: 6px;
  color: #738196;
}

.drawer-actions {
  position: sticky;
  bottom: 0;
  display: flex;
  justify-content: flex-end;
  padding: 16px 0 4px;
  background: #fff;
}

@media (width <= 1100px) {
  .stats-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .filter-row {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
