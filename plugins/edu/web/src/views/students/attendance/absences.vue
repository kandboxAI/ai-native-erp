<script setup lang="ts">
import { useMenuView } from "@/utils/menuView";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { useUserStoreHook } from "@/store/modules/user";
import { PureTableBar } from "@/components/RePureTableBar/index";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import ReviewPanel from "./ReviewPanel.vue";
import {
  attendanceOptions,
  attendanceSummary,
  listAttendanceAbsences,
  correctAttendance,
  notifyAttendanceParent,
  type AttendanceOptions,
  type AttendanceRecord,
  type AttendanceSummary,
  type AttendanceCode,
  type AttendanceNotice
} from "@plugins/edu/web/src/api/eduStudentAttendance";
import { attendanceLabel } from "./labels";

defineOptions({ name: "StuStudentAbsences" });
const route = useRoute();
const permissions = computed(() => useUserStoreHook().permissions);
const canReview = computed(() => permissions.value.includes("attendance:review:list"));
const activeTab = useMenuView(route.query.review_id ? "reviews" : "records", ["records","reviews"]);
const reviewPanel = ref<InstanceType<typeof ReviewPanel> | null>(null);
const canUpdate = computed(() =>
  permissions.value.includes("attendance:update")
);
const options = ref<AttendanceOptions>({
  classes: [],
  session_types: [],
  attendance_statuses: []
});
const rows = ref<AttendanceRecord[]>([]),
  total = ref(0),
  loading = ref(false),
  saving = ref(false);
const current = ref<AttendanceRecord | null>(null);
const summary = ref<AttendanceSummary | null>(null);
const dates = ref<string[]>([]);
const query = reactive({
  keyword: "",
  class_id: "",
  session_type_code: "",
  attendance_status_code: "",
  session_id: String(route.query.session_id || ""),
  page: 1,
  page_size: 20
});
const form = reactive({
  attendance_status_code: "absent" as AttendanceCode,
  remark: ""
});
const notifying = ref("");
const canNotify = (row: AttendanceRecord) =>
  ["absent", "late", "early_leave"].includes(row.attendance_status_code);
const label = (code: string) =>
  attendanceLabel(options.value.attendance_statuses, code, "status");
const typeLabel = (code: string) =>
  attendanceLabel(options.value.session_types, code, "session");
function absenceNotice(row: AttendanceRecord) {
  const period = row.slot_name || typeLabel(row.session_type_code);
  const remark = (row.remark || "").trim() || "无";
  return `${row.student_name} ${period}${label(row.attendance_status_code)}，备注：${remark}。`;
}
function noticeText(notice: AttendanceNotice, recipients: number) {
  if (notice === "sent") return `已发送给 ${recipients} 位家长`;
  if (notice === "duplicate") return "这条记录此前已通知过家长";
  if (notice === "no_account")
    return "已关联家长，但家长暂无可用登录账号，站内消息无法送达";
  if (notice === "unbound") return "没有已绑定的家长";
  if (notice === "unavailable") return "缺勤通知尚未启用";
  return "未发送";
}
const params = () => ({
  ...query,
  date_from: dates.value?.[0],
  date_to: dates.value?.[1]
});
async function load() {
  loading.value = true;
  try {
    const [listed, stats] = await Promise.all([
      listAttendanceAbsences(params()),
      attendanceSummary(params())
    ]);
    rows.value = listed.data.items;
    total.value = listed.data.total;
    summary.value = stats.data;
  } finally {
    loading.value = false;
  }
}
function reset() {
  Object.assign(query, {
    keyword: "",
    class_id: "",
    session_type_code: "",
    attendance_status_code: "",
    session_id: String(route.query.session_id || ""),
    page: 1
  });
  dates.value = [];
  load();
}
function openEdit(id: string) {
  current.value = rows.value.find(row => row.id === id) || null;
  if (current.value)
    Object.assign(form, {
      attendance_status_code: current.value.attendance_status_code,
      remark: current.value.remark || ""
    });
}
function openReviewCorrection(row: AttendanceRecord) {
  current.value = row;
  Object.assign(form, { attendance_status_code: row.attendance_status_code, remark: row.remark || "" });
}
async function save() {
  if (!current.value) return;
  saving.value = true;
  try {
    await correctAttendance(current.value.id, {
      attendance_status_code: form.attendance_status_code,
      remark: form.remark,
      expected_updated_at: current.value.updated_at
    });
    current.value = null;
    message("考勤记录已修正", { type: "success" });
    await load();
    await reviewPanel.value?.refresh();
  } finally {
    saving.value = false;
  }
}
async function notifyParent(row: AttendanceRecord) {
  if (notifying.value) return;
  try {
    await ElMessageBox.confirm(absenceNotice(row), "通知家长", {
      confirmButtonText: "发送",
      cancelButtonText: "取消"
    });
  } catch {
    return;
  }
  notifying.value = row.id;
  try {
    const { data } = await notifyAttendanceParent(row.id);
    message(noticeText(data.notice, data.recipients), {
      type:
        data.notice === "sent" || data.notice === "duplicate"
          ? "success"
          : "warning"
    });
  } finally {
    notifying.value = "";
  }
}
watch(
  () => route.query.session_id,
  () => {
    if (activeTab.value !== "records" || (route.meta.menuView && route.meta.menuView !== activeTab.value)) return;
    query.session_id = String(route.query.session_id || "");
    query.page = 1;
    load();
  }
);
onMounted(async () => {
  query.session_id = String(route.query.session_id || "");
  if (activeTab.value !== "records") return;
  await Promise.all([
    attendanceOptions().then(({ data }) => {
      options.value = data;
    }),
    load()
  ]);
});
const columns: TableColumnList = [
  { label: "考勤时间", prop: "checked_at", minWidth: 170 },
  { label: "班级", prop: "class_name", minWidth: 130 },
  { label: "场次", slot: "sessionType", width: 100 },
  { label: "学生", prop: "student_name", width: 100 },
  { label: "学号", prop: "student_no", minWidth: 150 },
  { label: "状态", slot: "status", width: 90 },
  { label: "备注", prop: "remark", minWidth: 160 },
  { label: "登记人", prop: "operator", width: 100 },
  {
    label: "操作",
    slot: "operation",
    width: 160,
    fixed: "right",
    hide: () => !canUpdate.value
  }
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
  <div class="daily-page absence-page list-page list-presentation-container">
    <ReMenuViews class="list-tabs" v-if="canReview" v-model="activeTab"
      ><el-tab-pane label="缺勤记录" name="records" /><el-tab-pane
        label="缺勤核验"
        name="reviews"
    /></ReMenuViews>
    <ReviewPanel
      v-if="canReview && activeTab === 'reviews'"
      ref="reviewPanel"
      :key="query.session_id"
      :session-id="query.session_id"
      @corrected="load"
      @correct-record="openReviewCorrection"
    />
    <div v-show="activeTab === 'records'">
      <PureTableBar
        title="缺勤记录"
        table-key="student-absence"
        :columns="columns"
        @refresh="load"
        ><template #default="{ size, dynamicColumns }">
          <div class="toolbar list-filters">
            <el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入姓名 / 学号 / 备注"
              class="w-55!"
              @keyup.enter="
                query.page = 1;
                load();
              "
            />
            <el-select
              v-model="query.class_id"
              filterable
              clearable
              placeholder="请选择班级"
              class="w-40!"
              ><el-option
                v-for="item in options.classes"
                :key="item.id"
                :label="item.class_name"
                :value="item.id"
            /></el-select>
            <el-select
              v-model="query.attendance_status_code"
              clearable
              placeholder="请选择类型"
              class="w-32!"
              ><el-option
                v-for="item in options.attendance_statuses.filter(
                  item => item.value !== 'present'
                )"
                :key="item.value"
                :label="item.label"
                :value="item.value"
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
              ><el-button data-list-query="reset" @click="reset"
                >重置</el-button
              >
            </div>
          </div>
          <ReListTable
            list-key="absences-0"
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
              row.slot_name || typeLabel(row.session_type_code)
            }}</template>
            <template #status="{ row }">
              <el-tag
                :type="
                  row.attendance_status_code === 'on_leave'
                    ? 'warning'
                    : 'danger'
                "
                effect="plain"
                >{{ label(row.attendance_status_code) }}</el-tag
              >
            </template>
            <template #operation="{ row }">
              <el-button
                data-action="view"
                v-if="canUpdate && canNotify(row)"
                link
                type="primary"
                :loading="notifying === row.id"
                @click="notifyParent(row)"
                >通知家长</el-button
              >
              <el-button
                data-action="edit"
                v-if="canUpdate"
                link
                type="primary"
                @click="openEdit(row.id)"
                >修正</el-button
              >
            </template></ReListTable
          >
        </template></PureTableBar
      >
    </div>
    <el-dialog
      :model-value="!!current"
      title="修正考勤记录"
      width="640px"
      @close="current = null"
    >
      <el-form v-if="current" :model="form" label-width="108px"
        ><el-form-item label="学生"
          >{{ current.student_name }} / {{ current.student_no }}</el-form-item
        ><el-form-item label="班级">{{ current.class_name }}</el-form-item
        ><el-form-item label="考勤时间">{{ current.checked_at }}</el-form-item
        ><el-form-item label="考勤状态" required
          ><el-select
            v-model="form.attendance_status_code"
            class="w-full"
            :disabled="!!current.leave_request_id"
            ><el-option
              v-for="item in options.attendance_statuses"
              :key="item.value"
              :label="item.label"
              :value="item.value"
              :disabled="
                item.value === 'on_leave' && !current.leave_request_id
              " /></el-select></el-form-item
        ><el-form-item label="备注"
          ><el-input
            v-model="form.remark"
            type="textarea"
            maxlength="500" /></el-form-item
      ></el-form>
      <template #footer
        ><el-button data-action="neutral" @click="current = null">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="save"
          >保存</el-button
        ></template
      >
    </el-dialog>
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
  color: var(--el-text-color-secondary);
}

.toolbar :deep(.date-range) {
  flex: 0 0 260px;
  width: 260px;
  max-width: 100%;
}

.w-full {
  width: 100%;
}
</style>
