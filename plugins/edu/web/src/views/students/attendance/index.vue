<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";
import { useUserStoreHook } from "@/store/modules/user";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { message } from "@/utils/message";
import {
  attendanceOptions,
  attendanceRoster,
  attendanceDetail,
  attendanceSummary,
  listAttendanceSessions,
  saveAttendance,
  type AttendanceMark,
  type AttendanceOptions,
  type AttendanceSession,
  type AttendanceSummary
} from "@plugins/edu/web/src/api/eduStudentAttendance";
import { attendanceLabel } from "./labels";

defineOptions({ name: "StuStudentAttendance" });
const permissions = computed(() => useUserStoreHook().permissions);
const canDetail = computed(() =>
  permissions.value.includes("attendance:detail")
);
const canCreate = computed(() =>
  permissions.value.includes("attendance:create")
);
const canUpdate = computed(() =>
  permissions.value.includes("attendance:update")
);
const options = ref<AttendanceOptions>({
  classes: [],
  session_types: [],
  attendance_statuses: []
});
const rows = ref<AttendanceSession[]>([]);
const summary = ref<AttendanceSummary | null>(null);
const loading = ref(false),
  saving = ref(false),
  rosterLoading = ref(false);
const total = ref(0),
  visible = ref(false),
  editing = ref(false);
const detail = ref<{ session: AttendanceSession; records: any[] } | null>(null);
const dates = ref<string[]>([]);
const query = reactive({
  class_id: "",
  session_type_code: "",
  status: "",
  page: 1,
  page_size: 20
});
const form = reactive({
  session_id: "",
  class_id: "",
  checked_at: "",
  session_type_code: "class",
  time_slot_id: null as string | null,
  schedule_entry_id: null as string | null,
  status: "draft",
  expected_updated_at: null as string | null,
  records: [] as AttendanceMark[]
});
const counts = computed(() => ({
  present: form.records.filter(r => r.attendance_status_code === "present")
    .length,
  absent: form.records.filter(r => r.attendance_status_code === "absent")
    .length,
  leave: form.records.filter(r => r.attendance_status_code === "on_leave")
    .length,
  other: form.records.filter(r =>
    ["late", "early_leave"].includes(r.attendance_status_code)
  ).length
}));
const label = (code: string) =>
  attendanceLabel(options.value.attendance_statuses, code, "status");
const typeLabel = (code: string) =>
  attendanceLabel(options.value.session_types, code, "session");
const params = () => ({
  ...query,
  date_from: dates.value?.[0],
  date_to: dates.value?.[1]
});
async function loadOptions(keyword = "") {
  options.value = (await attendanceOptions(keyword)).data;
}
async function load() {
  loading.value = true;
  try {
    const [listed, stats] = await Promise.all([
      listAttendanceSessions(params()),
      attendanceSummary(params())
    ]);
    rows.value = listed.data.items;
    total.value = listed.data.total;
    summary.value = stats.data;
  } finally {
    loading.value = false;
  }
}
let rosterRequest = 0;
async function loadRoster() {
  const request = ++rosterRequest;
  form.records = [];
  rosterLoading.value = false;
  if (!form.class_id || !form.checked_at || !form.session_type_code) return;
  rosterLoading.value = true;
  try {
    const { data } = await attendanceRoster({
      class_id: form.class_id,
      checked_at: form.checked_at,
      session_type_code: form.session_type_code,
      time_slot_id: form.time_slot_id,
      schedule_entry_id: form.schedule_entry_id
    });
    if (request !== rosterRequest) return;
    form.records = data.list;
    form.session_id = data.session_id || "";
    form.status = data.status;
    form.expected_updated_at = data.updated_at;
  } finally {
    if (request === rosterRequest) rosterLoading.value = false;
  }
}
function openCreate() {
  editing.value = false;
  ++rosterRequest;
  Object.assign(form, {
    session_id: "",
    class_id: "",
    checked_at: new Date().toLocaleString("sv-SE"),
    session_type_code: options.value.session_types[0]?.value || "class",
    time_slot_id: null,
    schedule_entry_id: null,
    status: "draft",
    expected_updated_at: null,
    records: []
  });
  visible.value = true;
}
async function openEdit(id: string) {
  const { data } = await attendanceDetail(id);
  editing.value = true;
  Object.assign(form, {
    session_id: id,
    class_id: data.session.class_id,
    checked_at: data.session.checked_at,
    session_type_code: data.session.session_type_code,
    time_slot_id: data.session.time_slot_id,
    schedule_entry_id: data.session.schedule_entry_id,
    status: data.session.status,
    expected_updated_at: data.session.updated_at,
    records: []
  });
  visible.value = true;
  await loadRoster();
}
async function openDetail(id: string) {
  detail.value = (await attendanceDetail(id)).data;
}
function allPresent() {
  form.records.forEach(row => {
    if (!row.leave_request_id) row.attendance_status_code = "present";
  });
}
async function submit(status: "draft" | "confirmed") {
  const missing = [
    [form.class_id, "班级"],
    [form.checked_at, "考勤时间"],
    [form.session_type_code, "场次"]
  ]
    .filter(([value]) => !value)
    .map(([, name]) => name);
  if (missing.length) {
    message(`请填写：${missing.join("、")}`, { type: "warning" });
    return;
  }
  if (!form.records.length) {
    message("该日期没有可登记的在班学生，请核对班级名单", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await saveAttendance({
      session_id: form.session_id || null,
      class_id: form.class_id,
      checked_at: form.checked_at,
      session_type_code: form.session_type_code,
      time_slot_id: form.time_slot_id,
      schedule_entry_id: form.schedule_entry_id,
      expected_updated_at: form.expected_updated_at,
      status,
      records: form.records.map(row => ({
        student_id: row.student_id,
        attendance_status_code: row.attendance_status_code,
        can_use_in_portrait: row.can_use_in_portrait,
        remark: row.remark
      }))
    });
    visible.value = false;
    message(status === "draft" ? "考勤草稿已保存" : "考勤已确认", {
      type: "success"
    });
    await load();
  } finally {
    saving.value = false;
  }
}
function reset() {
  Object.assign(query, {
    class_id: "",
    session_type_code: "",
    status: "",
    page: 1
  });
  dates.value = [];
  load();
}
let reviewCreate = false;
function openReviewCreate() {
  if (!reviewCreate) return;
  reviewCreate = false;
  if (!canCreate.value) {
    message("当前账号没有登记课堂考勤的权限", { type: "warning" });
    return;
  }
  openCreate();
  form.class_id = query.class_id;
  // 真实考勤时刻由用户填写，不能用当前时刻冒充历史点名。
  form.checked_at = "";
}
useDutyReviewSource(params => {
  Object.assign(query, { class_id: params.class_id || "", session_type_code: "class", status: "", page: 1 });
  dates.value = [params.date_from || "", params.date_to || ""];
  reviewCreate = params.open_create === "1";
}, async () => { await load(); openReviewCreate(); });
onMounted(async () => {
  await Promise.all([loadOptions(), load()]);
  openReviewCreate();
});
const columns: TableColumnList = [
  { label: "考勤时间", prop: "checked_at", minWidth: 170 },
  { label: "班级", prop: "class_name", minWidth: 130 },
  { label: "场次", slot: "sessionType", width: 100 },
  { label: "登记人数", prop: "class_size", width: 90 },
  { label: "出勤", prop: "present_count", width: 70 },
  { label: "缺勤", prop: "absent_count", width: 70 },
  { label: "请假", prop: "on_leave_count", width: 70 },
  { label: "迟到", prop: "late_count", width: 70 },
  { label: "早退", prop: "early_leave_count", width: 70 },
  { label: "状态", slot: "status", width: 90 },
  { label: "点名人", prop: "operator", width: 100 },
  { label: "操作", slot: "operation", width: 200, fixed: "right" }
];

const pagination = computed(() => ({
  total: total.value,
  pageSize: query.page_size,
  currentPage: query.page,
  background: true
}));
function onPageSizeChange(value: number) {
  query.page_size = value;
  query.page = 1;
  load();
}
function onPageCurrentChange(value: number) {
  query.page = value;
  load();
}
</script>

<template>
  <ReListPresentation>
  <div class="daily-page attendance-page list-page list-presentation-container">
    <PureTableBar
      title="考勤记录"
      table-key="student-attendance"
      :columns="columns"
      @refresh="load"
      ><template #buttons
        ><el-button data-action="primary" v-if="canCreate" type="primary" @click="openCreate"
          >登记考勤</el-button
        ></template
      ><template #default="{ size, dynamicColumns }">
        <div class="toolbar list-filters">
          <el-select
            v-model="query.class_id"
            filterable
            clearable
            placeholder="请选择班级"
            class="w-45!"
            ><el-option
              v-for="item in options.classes"
              :key="item.id"
              :label="item.class_name"
              :value="item.id"
          /></el-select>
          <el-select
            v-model="query.session_type_code"
            clearable
            placeholder="请选择场次"
            class="w-32!"
            ><el-option
              v-for="item in options.session_types"
              :key="item.value"
              :label="item.label"
              :value="item.value"
          /></el-select>
          <el-select
            v-model="query.status"
            clearable
            placeholder="请选择状态"
            class="w-32!"
            ><el-option label="草稿" value="draft" /><el-option
              label="已确认"
              value="confirmed"
          /></el-select>
          <el-date-picker
            v-model="dates"
            class="date-range"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
          <div class="list-query-actions">
            <el-button
              data-list-query="search"
              type="primary"
              @click="
                query.page = 1;
                load();
              "
              >查询</el-button
            ><el-button data-list-query="reset" @click="reset">重置</el-button>
          </div>
        </div>
        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="load"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          class="mt-4"
          :loading="loading"
          :size="size"
          :data="rows"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="{
            background: 'var(--el-fill-color-light)',
            color: 'var(--el-text-color-primary)'
          }"
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #sessionType="{ row }">{{
            typeLabel(row.session_type_code)
          }}</template>
          <template #status="{ row }">
            <el-tag
              :type="row.status === 'confirmed' ? 'success' : 'info'"
              effect="plain"
              >{{ row.status === "confirmed" ? "已确认" : "草稿" }}</el-tag
            >
          </template>
          <template #operation="{ row }">
            <el-button
              data-action="view"
              v-if="canDetail"
              link
              type="primary"
              @click="openDetail(row.id)"
              >详情</el-button
            >
            <el-button
              data-action="edit"
              v-if="canUpdate && canDetail"
              link
              type="primary"
              @click="openEdit(row.id)"
              >{{ row.status === "draft" ? "编辑确认" : "修正" }}</el-button
            >
          </template></ReListTable
        >
      </template></PureTableBar
    >
    <el-dialog
      v-model="visible"
      :title="editing ? '编辑考勤' : '登记考勤'"
      width="900px"
      destroy-on-close
    >
      <el-form :model="form" label-width="108px" class="attendance-form">
        <el-form-item label="班级" required
          ><el-select
            v-model="form.class_id"
            :disabled="editing"
            filterable
            remote
            :remote-method="loadOptions"
            class="w-full"
            @change="loadRoster"
            ><el-option
              v-for="item in options.classes"
              :key="item.id"
              :label="item.class_name"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="考勤时间" required
          ><el-date-picker
            v-model="form.checked_at"
            :disabled="editing"
            type="datetime"
            style="width: 100%"
            value-format="YYYY-MM-DD HH:mm:ss"
            @change="loadRoster"
        /></el-form-item>
        <el-form-item label="场次" required
          ><el-select
            v-model="form.session_type_code"
            :disabled="editing"
            class="w-full"
            @change="loadRoster"
            ><el-option
              v-for="item in options.session_types"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
      </el-form>
      <p class="summary">
        名单按考勤日期的班级成员加载；已批准的请假自动关联，不能手工覆盖。登记
        {{ form.records.length }} 人 · 出勤 {{ counts.present }} · 缺勤
        {{ counts.absent }} · 请假 {{ counts.leave }} · 迟到/早退
        {{ counts.other }}
      </p>
      <el-button data-action="edit" :disabled="rosterLoading" @click="allPresent"
        >其余全部出勤</el-button
      >
      <ReListTable
        list-key="index-1"
        :list-controls="false"
        v-loading="rosterLoading"
        :data="form.records"
        row-key="student_id"
        max-height="400"
      >
        <el-table-column
          prop="student_no"
          label="学号"
          min-width="150"
        /><el-table-column prop="full_name" label="学生" width="100" />
        <el-table-column label="考勤状态" width="140"
          ><template #default="{ row }"
            ><el-select
              v-model="row.attendance_status_code"
              :disabled="!!row.leave_request_id"
              ><el-option
                v-for="item in options.attendance_statuses"
                :key="item.value"
                :label="item.label"
                :value="item.value"
                :disabled="
                  item.value === 'on_leave' && !row.leave_request_id
                " /></el-select></template
        ></el-table-column>
        <el-table-column label="纳入学生画像" width="125"><template #default="{ row }"><el-checkbox v-model="row.can_use_in_portrait" /></template></el-table-column>
        <el-table-column label="备注" min-width="180"
          ><template #default="{ row }"
            ><el-input
              v-model="row.remark"
              maxlength="500" /></template></el-table-column
        ><el-table-column
          prop="leave_reason"
          label="已批准请假事由"
          min-width="150"
        />
      </ReListTable>
      <template #footer
        ><el-button data-action="neutral" @click="visible = false">取消</el-button
        ><el-button
          data-action="primary"
          v-if="form.status !== 'confirmed'"
          :loading="saving"
          :disabled="
            rosterLoading ||
            (!form.session_id && !canCreate) ||
            (!!form.session_id && !canUpdate)
          "
          @click="submit('draft')"
          >保存草稿</el-button
        ><el-button
          data-action="primary"
          type="primary"
          :loading="saving"
          :disabled="
            rosterLoading ||
            (!form.session_id && !canCreate) ||
            (!!form.session_id && !canUpdate)
          "
          @click="submit('confirmed')"
          >保存并确认</el-button
        ></template
      >
    </el-dialog>
    <el-drawer
      :model-value="!!detail"
      title="考勤详情"
      size="850px"
      @close="detail = null"
    >
      <template v-if="detail"
        ><el-descriptions :column="1" border class="detail-summary">
          <el-descriptions-item label="班级">{{
            detail.session.class_name
          }}</el-descriptions-item>
          <el-descriptions-item label="考勤时间">{{
            detail.session.checked_at
          }}</el-descriptions-item>
          <el-descriptions-item label="场次">{{
            typeLabel(detail.session.session_type_code)
          }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{
            detail.session.status === "confirmed" ? "已确认" : "草稿"
          }}</el-descriptions-item>
        </el-descriptions>
        <ReListTable
          list-key="index-2"
          :list-controls="false"
          :data="detail.records"
          stripe
          ><el-table-column prop="student_name" label="学生" /><el-table-column
            prop="student_no"
            label="学号" /><el-table-column
            prop="attendance_status_code"
            label="状态"
            ><template #default="{ row }">{{
              label(row.attendance_status_code)
            }}</template></el-table-column
          ><el-table-column prop="remark" label="备注" /><el-table-column
            prop="operator"
            label="登记人" /></ReListTable
      ></template>
    </el-drawer>
  </div>

  </ReListPresentation>
</template>
<style scoped>
.daily-page {
  padding: 18px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.summary {
  margin: 16px 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.toolbar :deep(.date-range) {
  flex: 0 0 260px;
  width: 260px;
  max-width: 100%;
}

.attendance-form {
  max-width: 640px;
}

.w-full {
  width: 100%;
}

.detail-summary {
  margin-bottom: 16px;
}
</style>
