<script setup lang="ts">
import { useMenuNavigation, useMenuView } from "@/utils/menuView";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { computed, h, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import type { FormInstance, FormRules, UploadUserFile } from "element-plus";
import { toUploadFiles, uploadFile } from "@/api/systemFile";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import ActionButton from "@/components/ActionButton/index.vue";
import {
  addDaysText,
  asOfDate,
  dateRange,
  statusLabel,
  todayText,
  kindOptions,
  getHomeworkOptions,
  listHomeworkBatches,
  getHomeworkTracking,
  getHomeworkRecord,
  saveHomeworkBatch,
  getHttpErrorMessage,
  type DayStatus,
  type HolidayBatch,
  type HolidayKind,
  type StudentLinkRow,
  type OptionItem,
  type Submission
} from "@plugins/edu/web/src/api/eduHolidayHomework";

defineOptions({ name: "StuHolidayHomework" });
const can = (action: string) => hasPerms(`holiday_homework:${action}`);
const batches = ref<HolidayBatch[]>([]);
const now = ref(new Date());
const loading = ref(false);
const loadError = ref("");
const menuContext = { ...useRoute().query };
const router = useRouter();
const navigateMenu = useMenuNavigation();
const query = reactive({
  batch_id: String(menuContext.batch_id || ""),
  class_id: "",
  date: String(menuContext.date || ""),
  keyword: "",
  alert_only: false,
  status: String(menuContext.status || "")
});
const tab = useMenuView("assignment", ["assignment", "tracking"]);
const view = ref("list");
const matrixRange = ref<string[]>([]);
const page = ref(1);
const batch = computed(() =>
  batches.value.find(item => item.id === query.batch_id)
);
const roster = ref<StudentLinkRow[]>([]);
const rows = computed(() =>
  roster.value.filter(
    row =>
      !query.keyword ||
      `${row.student_name} ${row.student_no}`.includes(query.keyword.trim())
  )
);
const trackRows = computed(() =>
  rows.value.filter(
    row =>
      (!query.alert_only || row.alert) &&
      (!query.status ||
        (query.status === "uploaded"
          ? ["submitted", "late"].includes(statusOf(row, query.date))
          : statusOf(row, query.date) === query.status))
  )
);
const pagedRows = computed(() =>
  trackRows.value.slice((page.value - 1) * 20, page.value * 20)
);
const matrixDays = computed(() =>
  dateRange(matrixRange.value?.[0], matrixRange.value?.[1])
);
const fullDays = computed(() =>
  batch.value ? dateRange(batch.value.start_date, batch.value.end_date) : []
);
const uploadedCount = computed(
  () =>
    roster.value.filter(row =>
      ["submitted", "late"].includes(statusOf(row, query.date))
    ).length
);
const unsubmittedCount = computed(
  () =>
    roster.value.filter(row =>
      ["pending", "missed"].includes(statusOf(row, query.date))
    ).length
);
const currentAlertCount = computed(
  () => roster.value.filter(row => row.alert).length
);
const dayIsDue = computed(
  () =>
    batch.value &&
    query.date &&
    now.value.getTime() >
      new Date(`${query.date}T${batch.value.deadline}:00+08:00`).getTime()
);
const labels: Record<DayStatus, string> = {
  future: "未到日期",
  pending: "待上传",
  submitted: "已上传",
  late: "逾期上传 / 补交",
  missed: "缺交"
};
const statusOptions = Object.entries(labels)
  .filter(([value]) => value !== "future")
  .map(([value, label]) => ({ value, label }));
const tones: Record<DayStatus, "info" | "warning" | "success" | "danger"> = {
  future: "info",
  pending: "warning",
  submitted: "success",
  late: "warning",
  missed: "danger"
};
function statusOf(row: StudentLinkRow, date: string): DayStatus {
  return row.days[date]?.status || "future";
}
function recordOf(row: StudentLinkRow, date: string) {
  return row.days[date];
}
function disabledDate(date: Date) {
  const text = todayText(date);
  return (
    !batch.value || text < batch.value.start_date || text > batch.value.end_date
  );
}
function resetMatrix() {
  if (batch.value && query.date)
    matrixRange.value = [
      addDaysText(query.date, -13) < batch.value.start_date
        ? batch.value.start_date
        : addDaysText(query.date, -13),
      query.date
    ];
}
function filterStatus(status = "") {
  if (tab.value !== "tracking" && navigateMenu("tracking", { batch_id: query.batch_id, date: query.date, status })) return;
  tab.value = "tracking";
  view.value = "list";
  query.status = status;
  query.alert_only = false;
  query.keyword = "";
}
let boardRequest = 0;
async function loadTracking() {
  const id = query.batch_id;
  const request = ++boardRequest;
  roster.value = [];
  loadError.value = "";
  if (!id) return;
  loading.value = true;
  try {
    const { data } = await getHomeworkTracking(id, query.class_id);
    if (request !== boardRequest) return;
    roster.value = data.items;
    now.value = new Date(data.server_time);
  } catch (error) {
    if (request === boardRequest)
      loadError.value = getHttpErrorMessage(error, "提交跟踪加载失败");
  } finally {
    if (request === boardRequest) loading.value = false;
  }
}
async function refresh() {
  loading.value = true;
  loadError.value = "";
  try {
    const { data } = await listHomeworkBatches();
    batches.value = data;
    if (!data.some(item => item.id === query.batch_id))
      query.batch_id =
        data.find(item => item.status === "active")?.id || data[0]?.id || "";
    else await loadTracking();
    if (!query.batch_id) {
      roster.value = [];
      loading.value = false;
    }
  } catch (error) {
    roster.value = [];
    loadError.value = getHttpErrorMessage(error, "假期作业加载失败");
    loading.value = false;
  }
}

const studentVisible = ref(false);
const currentStudent = ref<StudentLinkRow | null>(null);
const selectedDay = ref("");
const historyPage = ref(1);
const detailLoading = ref(false);
const detailError = ref("");
const selectedRecord = ref<Submission | null>(null);
const selectedStatus = computed(() =>
  currentStudent.value
    ? statusOf(currentStudent.value, selectedDay.value)
    : "future"
);
const studentDays = computed(() =>
  currentStudent.value
    ? fullDays.value
        .slice()
        .reverse()
        .slice((historyPage.value - 1) * 10, historyPage.value * 10)
        .map(date => ({ date, status: statusOf(currentStudent.value!, date) }))
    : []
);
const sourceLabels = { student: "学生", parent: "家长", homeroom: "班主任" };
let detailRequest = 0;
async function loadRecord() {
  const request = ++detailRequest;
  selectedRecord.value = null;
  detailError.value = "";
  if (!currentStudent.value || !batch.value) return;
  // 尚未到日期或不在班期间没有上传记录，不发出无意义的照片请求。
  if (selectedStatus.value === "future") {
    detailLoading.value = false;
    return;
  }
  detailLoading.value = true;
  try {
    const { data } = await getHomeworkRecord(
      batch.value.id,
      currentStudent.value.student_id,
      selectedDay.value
    );
    if (request !== detailRequest || !currentStudent.value) return;
    selectedRecord.value = data.record;
    Object.assign(currentStudent.value, {
      guardian_name: data.guardian_name,
      relation: data.relation,
      mobile: data.mobile
    });
  } catch (error) {
    if (request === detailRequest)
      detailError.value = getHttpErrorMessage(error, "上传记录加载失败");
  } finally {
    if (request === detailRequest) detailLoading.value = false;
  }
}
function openStudent(row: StudentLinkRow, date = query.date) {
  if (!can("detail")) return;
  currentStudent.value = { ...row };
  studentVisible.value = true;
  chooseDay(date);
}
function chooseDay(date: string) {
  selectedDay.value = date;
  historyPage.value =
    Math.floor(
      (fullDays.value.length - 1 - fullDays.value.indexOf(date)) / 10
    ) + 1;
  void loadRecord();
}

const createVisible = ref(false);
const saving = ref(false);
const assignmentFiles = ref<UploadUserFile[]>([]);
const formRef = ref<FormInstance>();
const editingId = ref("");
const editingVersion = ref<number>();
const classOptions = ref<OptionItem[]>([]);
const yearOptions = ref<OptionItem[]>([]);
const termAllOptions = ref<OptionItem[]>([]);
const defaults = ref({ academic_year: "", academic_term: "" });
const form = reactive({
  academic_year: "",
  academic_term: "",
  kind: "winter" as HolidayKind,
  range: [] as string[],
  class_ids: [] as string[],
  deadline: "21:00",
  alert_days: 2,
  assignment: ""
});
const termOptions = computed(() =>
  termAllOptions.value.filter(
    item => !item.academic_year || item.academic_year === form.academic_year
  )
);
const rules: FormRules = {
  academic_year: [{ required: true, message: "请选择学年", trigger: "change" }],
  academic_term: [{ required: true, message: "请选择学期", trigger: "change" }],
  kind: [{ required: true, message: "请选择假期类型", trigger: "change" }],
  range: [
    {
      type: "array",
      required: true,
      len: 2,
      message: "请选择完整的作业起止日期",
      trigger: "change"
    }
  ],
  class_ids: [
    {
      type: "array",
      required: true,
      min: 1,
      message: "请至少选择一个班级",
      trigger: "change"
    }
  ],
  deadline: [
    { required: true, message: "请选择每日截止时间", trigger: "change" }
  ],
  alert_days: [
    {
      type: "number",
      required: true,
      min: 1,
      max: 30,
      message: "连续未交天数须为 1 至 30 天",
      trigger: "change"
    }
  ]
};
async function loadAcademicOptions(
  action: "list" | "create" | "update" = "list"
) {
  const { data } = await getHomeworkOptions(action);
  classOptions.value = data.classes;
  yearOptions.value = data.academicYear;
  termAllOptions.value = data.academicTerm;
  defaults.value = {
    academic_year: data.current_academic_year,
    academic_term: data.current_academic_term
  };
  now.value = new Date(data.server_time);
}
async function openCreate(item?: HolidayBatch) {
  try {
    await loadAcademicOptions(item ? "update" : "create");
  } catch (error) {
    message(getHttpErrorMessage(error, "布置选项加载失败"), { type: "error" });
    return;
  }
  editingId.value = item?.id || "";
  editingVersion.value = item?.version;
  assignmentFiles.value = toUploadFiles(item?.attachments);
  Object.assign(form, {
    academic_year: item?.academic_year || defaults.value.academic_year,
    academic_term: item?.academic_term || defaults.value.academic_term,
    kind:
      item?.kind ||
      (defaults.value.academic_term.includes("第二") ? "summer" : "winter"),
    range: item ? [item.start_date, item.end_date] : [],
    class_ids: item ? [...item.class_ids] : [],
    deadline: item?.deadline || "21:00",
    alert_days: item?.alert_days || 2,
    assignment: item?.assignment || ""
  });
  if (
    form.academic_year &&
    !yearOptions.value.some(o => o.value === form.academic_year)
  )
    yearOptions.value.push({
      label: form.academic_year,
      value: form.academic_year
    });
  if (
    form.academic_term &&
    !termAllOptions.value.some(o => o.value === form.academic_term)
  )
    termAllOptions.value.push({
      label: form.academic_term,
      value: form.academic_term,
      academic_year: form.academic_year
    });
  createVisible.value = true;
}
async function submitCreate() {
  if (saving.value) return;
  const valid = await formRef.value?.validate().catch(fields => {
    const errors = Object.values(fields).flat() as { message?: string }[];
    message(
      errors
        .map(e => e.message)
        .filter(Boolean)
        .join("；") || "请检查表单中标红的字段",
      { type: "warning" }
    );
    return false;
  });
  if (!valid) return;
  if (!form.assignment.trim() && !assignmentFiles.value.length) {
    message("请填写作业要求或上传附件", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const attachmentIds: string[] = [];
    for (const file of assignmentFiles.value) {
      let id = (file.response as { id: string } | undefined)?.id;
      if (!id) {
        if (!file.raw || file.raw.size > 20 * 1024 * 1024) {
          throw new Error(`文件“${file.name}”不可用或超过 20 MB`);
        }
        id = (await uploadFile(file.raw, "holiday_homework_attachment")).id;
        // 保存失败后重试时复用已上传的文件。
        file.response = { id };
      }
      attachmentIds.push(id);
    }
    const { range, ...values } = form;
    const { data } = await saveHomeworkBatch(
      {
        ...values,
        start_date: range[0],
        end_date: range[1],
        expected_version: editingVersion.value,
        assignment: form.assignment.trim(),
        attachment_ids: attachmentIds
      },
      editingId.value
    );
    createVisible.value = false;
    studentVisible.value = false;
    const archive = data.knowledge_archive;
    if (!archive) {
      message("作业已保存，服务端未返回知识库归档结果", {
        type: "warning",
        duration: 8000
      });
    } else if (archive.target && router.hasRoute("KnowledgeAuthorization")) {
      const target = {
        name: "KnowledgeAuthorization",
        query: {
          knowledge_base_id: archive.target.knowledge_base_id,
          id: archive.target.version_id
        }
      };
      message(h("span", [
        archive.message
          ? `作业已保存，${archive.message}。`
          : "作业已保存，正文已同步到班级知识库，将自动发布。",
        h(RouterLink, { to: target }, () => "查看归档版本")
      ]), { type: archive.message ? "warning" : "success", duration: 10000, showClose: true });
    } else if (archive.message) {
      message(`作业已保存，${archive.message}`, { type: "warning" });
    } else {
      message(archive.archived ? "作业已保存，归档内容将在班级知识库自动发布" : "作业已保存", {
        type: "success"
      });
    }
    await refresh();
    query.batch_id = data.id;
    if (batch.value) {
      if (!batch.value.class_ids.includes(query.class_id)) query.class_id = "";
      if (
        query.date < batch.value.start_date ||
        query.date > batch.value.end_date
      )
        query.date = batch.value.start_date;
    }
    resetMatrix();
    if (tab.value !== "assignment" && navigateMenu("assignment", { batch_id: data.id })) return;
    tab.value = "assignment";
  } catch (error) {
    message(getHttpErrorMessage(error, "作业保存失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}
watch(
  () => query.batch_id,
  () => {
    query.class_id = "";
    query.status = "";
    query.alert_only = false;
    currentStudent.value = null;
    studentVisible.value = false;
    ++detailRequest;
    if (batch.value)
      query.date =
        asOfDate(batch.value, now.value) < batch.value.start_date
          ? batch.value.start_date
          : asOfDate(batch.value, now.value);
  }
);
watch(
  () => [query.batch_id, query.class_id],
  () => {
    void loadTracking();
  }
);
watch(
  () => query.date,
  () => {
    page.value = 1;
    resetMatrix();
  }
);
watch(
  () => [
    query.batch_id,
    query.class_id,
    query.keyword,
    query.status,
    query.alert_only
  ],
  () => {
    page.value = 1;
  }
);
let timer: ReturnType<typeof setInterval>;
onMounted(async () => {
  try {
    await loadAcademicOptions();
  } catch (error) {
    message(getHttpErrorMessage(error, "选项加载失败"), { type: "warning" });
  }
  await refresh();
  timer = setInterval(() => {
    if (!loading.value && query.batch_id) void loadTracking();
  }, 30000);
});
onUnmounted(() => {
  clearInterval(timer);
  ++boardRequest;
  ++detailRequest;
});
function searchList() {
  return loadTracking();
}

function resetList() {
  query.class_id = "";
  return searchList();
}

function searchList1() {
  return loadTracking();
}

function resetList1() {
  query.keyword = "";
  query.status = "";
  query.alert_only = false;
  view.value = "list";
  if (batch.value)
    query.date =
      asOfDate(batch.value, now.value) < batch.value.start_date
        ? batch.value.start_date
        : asOfDate(batch.value, now.value);
  return searchList1();
}
</script>

<template>
  <ReListPresentation>
  <div class="homework-page list-page list-presentation-container">
    <div v-loading="loading" class="panel">
      <el-alert
        v-if="loadError"
        :title="loadError"
        type="error"
        :closable="false"
        show-icon
      />
      <el-form inline class="filters list-filters" @submit.prevent>
        <el-form-item label="作业批次"
          ><el-select v-model="query.batch_id" class="batch-select"
            ><el-option
              v-for="item in batches"
              :key="item.id"
              :label="`${item.title} · ${statusLabel(item.status)}`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="班级"
          ><el-select
            v-model="query.class_id"
            clearable
            placeholder="请选择班级"
            class="class-select"
            ><el-option
              v-for="item in batch?.classes || []"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item></el-form-item>
      <el-form-item><div class="list-query-actions">
        <el-button data-list-query="search" type="primary" @click="searchList"
          >查询</el-button
        >
        <el-button data-list-query="reset" @click="resetList">重置</el-button>
      </div></el-form-item>
        <el-form-item v-if="can('create')">
          <ActionButton intent="create" @click="openCreate()">布置作业</ActionButton>
        </el-form-item>
</el-form>
      <template v-if="batch">
        <div class="rule-note">
          {{ batch.start_date }} 至 {{ batch.end_date }} · 每日
          {{ batch.deadline }} 截止 · 连续
          {{ batch.alert_days }} 个应提交日未上传标红
        </div>
        <div class="stats">
          <button class="stat" @click="filterStatus()">
            <span>覆盖学生</span
            ><strong>{{ roster.length }}<small>人</small></strong>
          </button>
          <button class="stat success" @click="filterStatus('uploaded')">
            <span>{{ query.date }} 已上传</span
            ><strong>{{ uploadedCount }}<small>人（含补交）</small></strong>
          </button>
          <button
            class="stat warning"
            @click="filterStatus(dayIsDue ? 'missed' : 'pending')"
          >
            <span>{{ query.date }} {{ dayIsDue ? "缺交" : "待上传" }}</span
            ><strong>{{ unsubmittedCount }}<small>人</small></strong>
          </button>
          <button
            class="stat danger"
            @click="
              filterStatus();
              query.alert_only = true;
            "
          >
            <span>连续未交 ≥ {{ batch.alert_days }} 天</span
            ><strong>{{ currentAlertCount }}<small>人</small></strong>
          </button>
        </div>
        <ReMenuViews v-model="tab">
          <el-tab-pane label="作业布置" name="assignment">
            <div class="section-head">
              <h3>{{ batch.title }}</h3>
              <el-button
                data-list-action="edit"
                v-if="can('update') && batch.can_edit"
                type="primary"
                plain
                @click="openCreate(batch)"
                >编辑作业</el-button
              >
            </div>
            <el-descriptions :column="2" border>
              <el-descriptions-item label="学年 / 学期"
                >{{ batch.academic_year }} /
                {{ batch.academic_term }}</el-descriptions-item
              >
              <el-descriptions-item label="状态">{{
                statusLabel(batch.status)
              }}</el-descriptions-item>
              <el-descriptions-item label="作业日期"
                >{{ batch.start_date }} 至
                {{ batch.end_date }}</el-descriptions-item
              >
              <el-descriptions-item label="上传要求"
                >每日上传作业照片，{{
                  batch.deadline
                }}
                截止</el-descriptions-item
              >
              <el-descriptions-item label="布置班级">{{
                batch.class_names.join("、")
              }}</el-descriptions-item>
              <el-descriptions-item label="标红条件"
                >连续
                {{ batch.alert_days }} 个应提交日未上传</el-descriptions-item
              >
            </el-descriptions>
            <h3 class="requirements-title">作业要求</h3>
            <div class="requirements">
              {{ batch.assignment || "暂无作业要求" }}
            </div>
            <template v-if="batch.attachments?.length">
              <h3 class="requirements-title">布置附件</h3>
              <ul>
                <li v-for="file in batch.attachments" :key="file.id">
                  <a :href="file.url" target="_blank" rel="noopener noreferrer">{{ file.name }}</a>
                </li>
              </ul>
            </template>
          </el-tab-pane>
          <el-tab-pane label="提交跟踪" name="tracking">
            <section class="list-query-panel">
              <div class="toolbar list-filters">
                <div class="toolbar-fields">
                  <span>查看日期</span
                  ><el-date-picker
                    v-model="query.date"
                    type="date"
                    value-format="YYYY-MM-DD"
                    :clearable="false"
                    :disabled-date="disabledDate"
                    class="day-picker"
                  />
                  <el-input
                    v-model="query.keyword"
                    placeholder="请输入学生姓名 / 学号"
                    clearable
                    class="student-search"
                  />
                  <el-select
                    v-model="query.status"
                    clearable
                    placeholder="请选择状态"
                    class="status-select"
                    ><el-option
                      label="已上传（含补交）"
                      value="uploaded" /><el-option
                      v-for="item in statusOptions"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                  /></el-select>
                </div>
                <el-radio-group v-model="view"
                  ><el-radio-button value="list">上传列表</el-radio-button
                  ><el-radio-button value="matrix"
                    >每日矩阵</el-radio-button
                  ></el-radio-group
                >
              <div class="list-query-actions">
                <el-button data-list-query="search" type="primary" @click="searchList1"
                  >查询</el-button
                >
                <el-button data-list-query="reset" @click="resetList1">重置</el-button>
              </div>
</div>
              <el-checkbox v-model="query.alert_only"
                >仅看连续未交 ≥ {{ batch.alert_days }} 天</el-checkbox
              >
              <p class="helper">
                截止前未上传为待上传；截止后才计为缺交。默认按当前连续未交天数从高到低排序；上传一次即清零，之后重新累计。累计应交统计截至当前已到期或已上传的日期。
              </p>
              <template v-if="view === 'list'">
                <ReListTable
                  list-key="index-0"
                  :list-local-data="trackRows"
                  :list-page="page"
                  :list-page-size="20"
                  @sort-change="page = 1"
                  :list-refresh="loadTracking"
                  :data="pagedRows"
                  border
                  row-key="student_id"
                  empty-text="没有符合条件的学生"
                >
                  <el-table-column
                    prop="student_name"
                    label="学生"
                    min-width="160"
                    ><template #default="{ row }"
                      ><b>{{ row.student_name }}</b>
                      <div class="muted">
                        {{ row.class_name }} · {{ row.student_no }}
                      </div></template
                    ></el-table-column
                  >
                  <el-table-column label="所选日期状态" width="145"
                    ><template #default="{ row }"
                      ><el-tag
                        :type="tones[statusOf(row as StudentLinkRow, query.date)]"
                        >{{
                          labels[statusOf(row as StudentLinkRow, query.date)]
                        }}</el-tag
                      ></template
                    ></el-table-column
                  >
                  <el-table-column label="上传时间" min-width="160"
                    ><template #default="{ row }">{{
                      recordOf(row as StudentLinkRow, query.date)?.submitted_at ||
                      "—"
                    }}</template></el-table-column
                  >
                  <el-table-column label="作业图片" width="105"
                    ><template #default="{ row }"
                      ><el-button
                        data-action="view"
                        v-if="
                          recordOf(row as StudentLinkRow, query.date)
                            ?.photo_count && can('detail')
                        "
                        link
                        type="primary"
                        @click="openStudent(row as StudentLinkRow)"
                        >查看
                        {{
                          recordOf(row as StudentLinkRow, query.date)?.photo_count
                        }}
                        张</el-button
                      ><span v-else class="muted">—</span></template
                    ></el-table-column
                  >
                  <el-table-column
                    prop="submitted_count"
                    label="累计已交 / 应交"
                    width="140"
                    ><template #default="{ row }"
                      >{{ row.submitted_count }} / {{ row.due_count }}</template
                    ></el-table-column
                  >
                  <el-table-column prop="streak" label="连续未交" width="110"
                    ><template #default="{ row }"
                      ><span :class="{ 'danger-text': row.alert }"
                        >{{ row.streak }} 天</span
                      ></template
                    ></el-table-column
                  >
                  <el-table-column
                    v-if="can('detail')"
                    label="操作"
                    width="105"
                    fixed="right"
                    ><template #default="{ row }"
                      ><el-button
                        data-action="view"
                        link
                        type="primary"
                        @click="openStudent(row as StudentLinkRow)"
                        >查看记录</el-button
                      ></template
                    ></el-table-column
                  >

                  <template #list-title>提交跟踪</template>

                  <template #list-pagination
                    ><ReListPagination
                      v-model:current-page="page"
                      :page-size="20"
                      :total="trackRows.length"
                      class="pagination"
                  /></template>
                </ReListTable>
              </template>
              <template v-else>
                <div class="matrix-tools">
                  <span>矩阵日期</span
                  ><el-date-picker
                    v-model="matrixRange"
                    type="daterange"
                    value-format="YYYY-MM-DD"
                    :clearable="false"
                    :disabled-date="disabledDate"
                    class="range-picker"
                  /><span class="helper"
                    >绿：已上传 · 橙：逾期 / 待上传 · 红：缺交 ·
                    灰：未到日期，点击日期格查看详情</span
                  >
                </div>
                <div class="matrix-wrap">
                  <table class="matrix">
                    <thead>
                      <tr>
                        <th>学生</th>
                        <th v-for="date in matrixDays" :key="date">
                          {{ date.slice(5) }}
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in trackRows" :key="row.student_id">
                        <th>
                          {{ row.student_name
                          }}<small>{{ row.class_name }}</small>
                        </th>
                        <td v-for="date in matrixDays" :key="date">
                          <button
                            :disabled="!can('detail')"
                            :class="[
                              'day-cell',
                              statusOf(row as StudentLinkRow, date),
                            ]"
                            :aria-label="`${row.student_name} ${date} ${labels[statusOf(row as StudentLinkRow, date)]}`"
                            :title="`${date} ${labels[statusOf(row as StudentLinkRow, date)]}`"
                            @click="openStudent(row as StudentLinkRow, date)"
                          >
                            {{
                              {
                                submitted: "✓",
                                late: "补",
                                missed: "缺",
                                pending: "待",
                                future: "—",
                              }[statusOf(row as StudentLinkRow, date)]
                            }}
                          </button>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <el-empty
                  v-if="!trackRows.length"
                  description="没有符合条件的学生"
                />
              </template>
            </section>
          </el-tab-pane>
        </ReMenuViews>
      </template>
      <el-empty
        v-else-if="!loadError && !loading"
        description="尚未布置假期作业"
      />
    </div>

    <el-dialog
      v-model="createVisible"
      :title="editingId ? '编辑作业' : '布置作业'"
      width="680px"
      @closed="formRef?.clearValidate()"
    >
      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-width="110px"
        status-icon
      >
        <el-form-item label="学年" prop="academic_year"
          ><el-select
            v-model="form.academic_year"
            placeholder="请选择学年"
            @change="form.academic_term = ''"
            ><el-option
              v-for="item in yearOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="学期" prop="academic_term"
          ><el-select v-model="form.academic_term" placeholder="请选择学期"
            ><el-option
              v-for="item in termOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="假期类型" prop="kind"
          ><el-radio-group v-model="form.kind"
            ><el-radio
              v-for="item in kindOptions"
              :key="item.value"
              :value="item.value"
              >{{ item.label }}</el-radio
            ></el-radio-group
          ></el-form-item
        >
        <el-form-item label="作业日期" prop="range"
          ><el-date-picker
            v-model="form.range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
        /></el-form-item>
        <el-form-item label="布置班级" prop="class_ids"
          ><el-select v-model="form.class_ids" multiple placeholder="请选择班级"
            ><el-option
              v-for="item in classOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="每日截止" prop="deadline"
          ><el-time-select
            v-model="form.deadline"
            start="00:00"
            end="23:59"
            step="00:15"
            placeholder="请选择截止时间"
        /></el-form-item>
        <el-form-item label="标红天数" prop="alert_days"
          ><el-input-number
            v-model="form.alert_days"
            :min="1"
            :max="30"
            :precision="0"
          /><span class="field-tip"
            >连续未交几个应提交日后标红</span
          ></el-form-item
        >
        <el-form-item label="作业要求"
          ><el-input
            v-model="form.assignment"
            type="textarea"
            :rows="6"
            maxlength="5000"
            show-word-limit
            placeholder="填写作业内容、每日上传要求及注意事项"
        /></el-form-item>
        <el-form-item label="布置附件">
          <el-upload
            v-model:file-list="assignmentFiles"
            :auto-upload="false"
            :disabled="saving"
            :limit="6"
            accept=".jpg,.jpeg,.png,.webp,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx"
            multiple
            @exceed="message('最多上传 6 个文件', { type: 'warning' })"
          >
            <ActionButton intent="upload" :disabled="saving">选择附件</ActionButton>
            <template #tip>
              <div class="el-upload__tip">
                最多 6 个，单个不超过 20 MB。保存后，作业文字归档为 Markdown，附件逐个归档到班级知识库。
              </div>
            </template>
          </el-upload>
        </el-form-item>
      </el-form>
      <footer class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <el-button data-action="neutral" :disabled="saving" @click="createVisible = false">取消</el-button>
          <el-button data-action="primary" type="primary" :loading="saving" @click="submitCreate">保存作业</el-button>
        </div>
      </footer>
    </el-dialog>

    <el-drawer
      v-model="studentVisible"
      :title="`${currentStudent?.student_name || ''} · 作业记录`"
      size="620px"
    >
      <template v-if="currentStudent && batch">
        <el-descriptions :column="2" border
          ><el-descriptions-item label="班级">{{
            currentStudent.class_name
          }}</el-descriptions-item
          ><el-descriptions-item label="学号">{{
            currentStudent.student_no
          }}</el-descriptions-item
          ><el-descriptions-item label="监护人"
            >{{ currentStudent.guardian_name }}（{{
              currentStudent.relation
            }}）</el-descriptions-item
          ><el-descriptions-item label="联系电话"
            ><a :href="`tel:${currentStudent.mobile}`">{{
              currentStudent.mobile
            }}</a></el-descriptions-item
          ></el-descriptions
        >
        <div class="detail-heading">
          <el-date-picker
            :model-value="selectedDay"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            :disabled-date="disabledDate"
            class="day-picker"
            @update:model-value="chooseDay"
          /><el-tag :type="tones[selectedStatus]">{{
            labels[selectedStatus]
          }}</el-tag>
        </div>
        <el-skeleton v-if="detailLoading" :rows="4" animated /><el-alert
          v-else-if="detailError"
          :title="detailError"
          type="error"
          :closable="false"
          ><el-button data-action="primary" link type="primary" @click="loadRecord"
            >重试</el-button
          ></el-alert
        ><template v-else-if="selectedRecord"
          ><p class="helper">
            {{ selectedRecord.submitted_at }} ·
            {{ sourceLabels[selectedRecord.source] }}上传
          </p>
          <div class="photo-grid">
            <el-image
              v-for="(photo, index) in selectedRecord.photos"
              :key="index"
              :src="photo"
              :preview-src-list="selectedRecord.photos"
              :initial-index="index"
              preview-teleported
              fit="cover"
            />
          </div>
          <p class="note">备注：{{ selectedRecord.note || "无" }}</p></template
        >
        <el-empty
          v-else
          :description="
            selectedStatus === 'future'
              ? '尚未到上传日期'
              : selectedStatus === 'pending'
                ? `今日 ${batch.deadline} 截止，等待上传`
                : '该日未上传作业'
          "
          :image-size="70"
        />
        <h3 class="requirements-title">
          全假期记录（{{ fullDays.length }} 天）
        </h3>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :list-refresh="refresh"
          :data="studentDays"
          :row-class-name="
            ({ row }) => (row.date === selectedDay ? 'selected-day' : '')
          "
          ><el-table-column prop="date" label="日期"
            ><template #default="{ row }"
              ><el-button data-action="neutral" link type="primary" @click="chooseDay(row.date)">{{
                row.date
              }}</el-button></template
            ></el-table-column
          ><el-table-column prop="status" label="上传状态"
            ><template #default="{ row }"
              ><el-tag :type="tones[row.status as DayStatus]">{{
                labels[row.status as DayStatus]
              }}</el-tag></template
            ></el-table-column
          ></ReListTable
        >
        <ReListPagination
          v-model:current-page="historyPage"
          :page-size="10"
          :total="fullDays.length"
          class="pagination"
        />
      </template>
    </el-drawer>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.homework-page {
  padding: 18px;
}

.page-head,
.section-head,
.toolbar {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.page-head {
  margin-bottom: 18px;
}

h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}

h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.page-head p,
.helper,
.muted,
.field-tip {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.page-head p {
  margin: 6px 0 0;
}

.panel {
  padding: 20px;
  background: var(--el-bg-color);
  border-radius: 8px;
}

.filters :deep(.el-form-item) {
  margin-right: 18px;
  margin-bottom: 12px;
}

.batch-select {
  width: 330px;
}

.class-select {
  width: 160px;
}

.rule-note {
  padding: 10px 14px;
  margin-bottom: 16px;
  font-size: 13px;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 20px;
}

.stat {
  padding: 16px;
  color: var(--el-text-color-regular);
  text-align: left;
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.stat:hover,
.stat:focus-visible {
  border-color: var(--el-color-primary);
}

.stat span {
  display: block;
  font-size: 13px;
}

.stat strong {
  display: block;
  margin-top: 8px;
  font-size: 28px;
}

.stat small {
  margin-left: 7px;
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.success strong {
  color: var(--el-color-success);
}

.warning strong {
  color: var(--el-color-warning);
}

.danger strong,
.danger-text {
  color: var(--el-color-danger);
}

.section-head {
  margin: 8px 0 18px;
}

.requirements-title {
  margin: 22px 0 12px;
}

.requirements {
  padding: 18px;
  line-height: 1.8;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.toolbar {
  flex-wrap: wrap;
  margin: 8px 0 12px;
}

.toolbar-fields,
.matrix-tools,
.detail-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.toolbar-fields > span,
.matrix-tools > span:first-child {
  font-size: 14px;
  color: var(--el-text-color-regular);
}

.day-picker {
  flex-grow: 0 !important;
  width: 155px !important;
}

.student-search {
  width: 180px;
}

.status-select {
  width: 170px;
}

.helper {
  margin: 10px 0 16px;
  line-height: 1.6;
}

.muted {
  margin-top: 4px;
  font-size: 12px;
}

.thumbnail {
  width: 44px;
  height: 44px;
  border-radius: 4px;
}

.pagination {
  justify-content: flex-end;
  margin-top: 16px;
}

.matrix-tools {
  margin-bottom: 14px;
}

.range-picker {
  flex-grow: 0 !important;
  max-width: 280px;
}

.matrix-wrap {
  max-height: 540px;
  overflow: auto;
}

.matrix {
  width: 100%;
  font-size: 12px;
  border-spacing: 0;
  border-collapse: separate;
}

.matrix th,
.matrix td {
  padding: 8px;
  text-align: center;
  white-space: nowrap;
  border-right: 1px solid var(--el-border-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.matrix thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--el-fill-color-light);
}

.matrix th:first-child {
  position: sticky;
  left: 0;
  z-index: 1;
  min-width: 110px;
  text-align: left;
  background: var(--el-bg-color);
}

.matrix thead th:first-child {
  z-index: 3;
  background: var(--el-fill-color-light);
}

.matrix th small {
  display: block;
  margin-top: 3px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.day-cell {
  min-width: 32px;
  height: 28px;
  cursor: pointer;
  border: 0;
  border-radius: 4px;
}

.day-cell.submitted {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}

.day-cell.missed {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}

.day-cell.late,
.day-cell.pending {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
}

.day-cell.future {
  color: var(--el-text-color-placeholder);
  background: var(--el-fill-color-light);
}

.day-cell:hover,
.day-cell:focus-visible {
  outline: 2px solid var(--el-color-primary);
}

.field-tip {
  margin-left: 12px;
}

.detail-heading {
  margin-top: 22px;
}

.photo-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

.photo-grid .el-image {
  width: 100%;
  height: 125px;
  border-radius: 4px;
}

.note {
  font-size: 14px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

:deep(.selected-day) {
  --el-table-tr-bg-color: var(--el-color-primary-light-9);
}

a {
  color: var(--el-color-primary);
}

@media (width <= 900px) {
  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .panel {
    padding: 14px;
  }

  .batch-select {
    width: 280px;
  }
}
</style>
