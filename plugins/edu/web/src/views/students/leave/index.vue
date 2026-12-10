<template>
  <ReListPresentation>
  <div class="daily-page leave-page list-page list-presentation-container">
    <PureTableBar
      :title="pageTitle"
      :table-key="`student-leave-${view}`"
      :columns="columns"
      @refresh="refreshRows"
    >
      <template #buttons>
        <el-button
          v-if="view === 'apply' && canConfigureReturn"
          :loading="loadingReturnSettings"
          @click="openReturnSettings"
        >
          回校打卡设置
        </el-button>
        <el-button
          data-action="primary"
          v-if="view === 'apply' && canCreate"
          type="primary"
          @click="openCreate"
        >
          发起请假
        </el-button>
      </template>
      <template #default="{ size, dynamicColumns }">
        <div class="toolbar list-filters">
          <el-input
            v-model="query.keyword"
            clearable
            :placeholder="
              view === 'gate' ? '输入学号或姓名核验' : '学生 / 学号 / 单号'
            "
            class="w-55!"
            @keyup.enter="onSearch"
          />
          <el-select
            v-if="view === 'apply'"
            v-model="query.status_code"
            clearable
            placeholder="请选择状态"
            class="w-40!"
          >
            <el-option
              v-for="item in statusOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <el-select
            v-if="view !== 'gate'"
            v-model="query.leave_type_code"
            clearable
            placeholder="请选择类型"
            class="w-32!"
          >
            <el-option
              v-for="item in leaveTypeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="onSearch"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            >
          </div>
        </div>
        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="refreshRows"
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
          <template #student="{ row }">
            <span class="leave-student">
              <el-avatar :key="row.student_avatar_url" :src="row.student_avatar_url || undefined" :size="28" aria-hidden="true">
                {{ row.student_name?.slice(0, 1) || "学" }}
              </el-avatar>
              {{ row.student_name || "—" }}
            </span>
          </template>
          <template #leaveType="{ row }">
            {{ leaveTypeLabel(row.leave_type_code) }}
          </template>
          <template #leaveTime="{ row }">
            {{ row.from_at }} ~ {{ row.to_at }}
          </template>
          <template #applicantType="{ row }">
            {{ applicantTypeLabel(row.applicant_type_code) }}
          </template>
          <template #status="{ row }">
            <el-tag :type="statusTag(row.status_code)" effect="plain">
              {{ statusText(row as StudentLeaveRow) }}
            </el-tag>
          </template>
          <template #gateAdvice="{ row }">
            <el-tag
              :type="isLeaveActive(row as StudentLeaveRow) ? 'success' : 'info'"
              effect="plain"
            >
              {{
                isLeaveActive(row as StudentLeaveRow) ? "可放行" : "不在时段内"
              }}
            </el-tag>
          </template>
          <template #operation="{ row }">
            <el-button
              data-action="view"
              link
              type="primary"
              @click="openDetail(row as StudentLeaveRow)"
            >
              详情
            </el-button>
          </template>
        </ReListTable>
        <el-empty
          v-if="view === 'gate' && !query.keyword"
          description="请输入学号或姓名后查看可放行请假"
          :image-size="72"
        />
      </template>
    </PureTableBar>

    <el-dialog v-model="returnSettingsVisible" title="回校打卡设置" width="min(480px, 95vw)">
      <el-form label-position="top" @submit.prevent="saveReturnSettings">
        <el-form-item label="打卡地点" required>
          <el-select v-model="returnRule.location_id" placeholder="请选择启用的 GCJ-02 地点" class="w-full">
            <el-option v-for="item in returnLocations" :key="item.value" v-bind="item" />
          </el-select>
          <el-text v-if="!returnLocations.length" type="info">请先在「位置信息」中配置并启用 GCJ-02 地点。</el-text>
        </el-form-item>
        <el-form-item label="允许半径（米）" required>
          <el-input-number v-model="returnRule.radius_m" :min="1" :max="5000" />
        </el-form-item>
        <el-form-item label="定位精度上限（米）" required>
          <el-input-number v-model="returnRule.max_accuracy_m" :min="1" :max="1000" />
        </el-form-item>
        <div class="erp-form-actions">
          <el-button @click="returnSettingsVisible = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="savingReturnSettings" :disabled="!returnRule.location_id">
            保存
          </el-button>
        </div>
      </el-form>
    </el-dialog>
    <el-dialog
      v-model="createVisible"
      title="发起学生请假"
      width="640px"
      destroy-on-close
    >
      <el-form :model="form" label-width="108px">
        <el-form-item label="学生" required>
          <el-select
            v-model="form.student_id"
            filterable
            remote
            :remote-method="searchStudents"
            :loading="studentsLoading"
            placeholder="输入学号或姓名搜索"
            class="w-full"
          >
            <el-option
              v-for="item in studentOptions"
              :key="item.id"
              :label="`${item.student_name}（${item.student_no} · ${item.class_name}）`"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="请假范围" required>
          <el-select v-model="form.leave_scope_code" class="w-full">
            <el-option label="校内请假" value="on_campus" />
            <el-option label="外出请假" value="off_campus" />
          </el-select>
        </el-form-item>
        <el-form-item label="请假类型" required>
          <el-select v-model="form.leave_type_code" class="w-full">
            <el-option
              v-for="item in leaveTypeOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间" required>
          <el-date-picker
            v-model="form.from_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm"
            placeholder="精确到分钟"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="结束时间" required>
          <el-date-picker
            v-model="form.to_at"
            type="datetime"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm"
            placeholder="精确到分钟"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="请假事由" required>
          <el-input v-model="form.reason" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item v-if="studentOptions.find(s => s.id === form.student_id)?.is_homeroom" label="画像"><el-checkbox v-model="canUseInPortrait">纳入学生画像</el-checkbox></el-form-item>
        <div class="muted form-tip">
          申请人身份按与学生的关系自动识别：本班班主任为代填，监护人为家长申请，学生本人为本人申请。
        </div>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="createVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="submitCreate">
          提交
        </el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="请假详情" size="460px">
      <template v-if="current">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="单号">{{
            current.request_no
          }}</el-descriptions-item>
          <el-descriptions-item label="学生">
            <span class="leave-student">
              <el-avatar :key="current.student_avatar_url" :src="current.student_avatar_url || undefined" :size="32" aria-hidden="true">
                {{ current.student_name?.slice(0, 1) || "学" }}
              </el-avatar>
              <span>{{ current.student_name }} / {{ current.student_no }} / {{ current.class_name_snapshot }}</span>
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="类型">{{
            leaveTypeLabel(current.leave_type_code)
          }}</el-descriptions-item>
          <el-descriptions-item label="时段"
            >{{ current.from_at }} ~ {{ current.to_at }}（{{
              current.leave_days
            }}
            天）</el-descriptions-item
          >
          <el-descriptions-item label="事由">{{
            current.reason || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="来源">{{
            applicantTypeLabel(current.applicant_type_code)
          }}</el-descriptions-item>
          <el-descriptions-item label="申请人">{{
            current.applicant_name || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="提交时间">{{
            current.created_at || "—"
          }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{
            statusText(current)
          }}</el-descriptions-item>
          <el-descriptions-item v-if="current.returned_at" label="销假时间">{{
            current.returned_at
          }}</el-descriptions-item>
        </el-descriptions>
        <el-alert v-if="current.return_reminder_closed_at" type="info" :closable="false">
          <template #title>未归核实：{{ current.return_reminder_closed_at }} 已关闭提醒{{ current.returned_at ? "" : "，尚未销假" }}</template>
          {{ current.return_reminder_close_reason }}
        </el-alert>
        <div class="drawer-actions">
          <el-button v-if="current.guardian_confirmation_task_id" type="primary" @click="guardianConfirmationVisible = true">
            办理家长同意确认
          </el-button>
          <el-button
            data-action="warning"
            v-if="canCancel(current)"
            type="warning"
            plain
            @click="doCancel(current)"
          >
            撤销申请
          </el-button>
          <el-button
            data-action="success"
            v-if="current.status_code === 'approved' && canReturn"
            type="success"
            plain
            @click="doReturn(current)"
          >
            销假
          </el-button>
        </div>
        <el-descriptions v-if="current.guardian_consent_files?.length" class="mt-4" :column="1" border>
          <el-descriptions-item label="家长同意凭证">
            <el-image v-for="(file, index) in current.guardian_consent_files" :key="file.id"
              class="mr-2 h-16 w-16" fit="cover" :src="file.url"
              :preview-src-list="current.guardian_consent_files.map(item => item.url)"
              :initial-index="index" preview-teleported />
          </el-descriptions-item>
        </el-descriptions>
        <el-button v-if="current.can_extend" @click="openExtension"
          >申请续假</el-button
        >
        <el-form
          v-if="extensionVisible && current.can_extend"
          label-position="top"
          class="mt-4"
        >
          <el-form-item label="新的结束时间" required>
            <el-date-picker
              v-model="extensionTo"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ss"
            />
          </el-form-item>
          <el-form-item label="续假原因" required
            ><el-input
              v-model="extensionReason"
              type="textarea"
              maxlength="500"
          /></el-form-item>
          <el-button
            type="primary"
            :loading="extensionSaving"
            @click="submitExtension"
            >提交班主任审批</el-button
          >
          <el-button @click="extensionVisible = false">取消</el-button>
        </el-form>
        <div
          v-for="extension in current.extensions || []"
          :key="extension.id"
          class="mt-4"
        >
          <p>续假 {{ extension.previous_to_at }} → {{ extension.to_at }}</p>
          <p>{{ extension.reason }}</p>
          <el-tag v-if="extension.is_overdue" type="warning">逾期续假</el-tag>
          <WorkflowApprovalProgress
            business-type="student_leave_extension"
            :business-id="extension.id"
          />
        </div>
        <WorkflowApprovalProgress
          class="detail-progress"
          business-type="student_leave"
          :business-id="current.id"
        />
      </template>
    </el-drawer>
    <WorkflowTaskDialog v-model="guardianConfirmationVisible" :task-id="current?.guardian_confirmation_task_id"
      @success="current && reloadCurrent(current)" />
  </div>

  </ReListPresentation>
</template>

<script setup lang="ts">
import { extendStudentLeave } from "@plugins/edu/web/src/api/eduStudentLeave";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessageBox } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar/index";
import WorkflowApprovalProgress from "@/components/workflow/WorkflowApprovalProgress.vue";
import WorkflowTaskDialog from "@/layout/components/lay-notice/components/WorkflowTaskDialog.vue";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";
import {
  cancelStudentLeave,
  createStudentLeave,
  getStudentLeaveDetail,
  getReturnCheckInSettings,
  listLeaveStudents,
  listStudentLeaves,
  returnStudentLeave,
  saveReturnCheckInSettings,
  type ReturnCheckInRule,
  type LeaveStudentOption,
  type StudentLeaveListParams,
  type StudentLeaveRow,
  type StudentLeaveStatus
} from "@plugins/edu/web/src/api/eduStudentLeave";

defineOptions({ name: "StuStudentLeave" });

const canConfigureReturn = computed(() => hasPerms("system_setting:update") && hasPerms("md_location:list"));
const guardianConfirmationVisible = ref(false);
const returnSettingsVisible = ref(false);
const loadingReturnSettings = ref(false);
const savingReturnSettings = ref(false);
const returnLocations = ref<{ value: string; label: string }[]>([]);
const returnRule = reactive<ReturnCheckInRule>({ location_id: "", radius_m: 200, max_accuracy_m: 50 });

async function openReturnSettings() {
  loadingReturnSettings.value = true;
  try {
    const { data } = await getReturnCheckInSettings();
    returnLocations.value = data.locations;
    Object.assign(returnRule, data.rule || { location_id: "", radius_m: 200, max_accuracy_m: 50 });
    if (!data.locations.some(item => item.value === returnRule.location_id)) returnRule.location_id = "";
    returnSettingsVisible.value = true;
  } catch (error) {
    message(getHttpErrorMessage(error, "加载打卡设置失败"), { type: "error" });
  } finally {
    loadingReturnSettings.value = false;
  }
}

async function saveReturnSettings() {
  if (savingReturnSettings.value || !returnRule.location_id || !returnRule.radius_m || !returnRule.max_accuracy_m) return;
  savingReturnSettings.value = true;
  try {
    await saveReturnCheckInSettings({ ...returnRule });
    message("回校打卡设置已保存", { type: "success" });
    returnSettingsVisible.value = false;
  } catch (error) {
    message(getHttpErrorMessage(error, "保存打卡设置失败"), { type: "error" });
  } finally {
    savingReturnSettings.value = false;
  }
}

/** 字典 edu_leave_type */
const leaveTypeOptions = [
  { label: "病假", value: "sick_leave" },
  { label: "事假", value: "personal_leave" },
  { label: "公假", value: "public_leave" },
  { label: "其他", value: "other" }
];
/** 字典 edu_leave_status */
const statusOptions: Array<{ label: string; value: StudentLeaveStatus }> = [
  { label: "草稿", value: "draft" },
  { label: "待审批", value: "submitted" },
  { label: "已批准", value: "approved" },
  { label: "已驳回", value: "rejected" },
  { label: "已撤销", value: "cancelled" },
  { label: "已销假", value: "returned" }
];
/** 字典 edu_leave_applicant_type */
const applicantTypeLabels: Record<string, string> = {
  student: "学生本人",
  parent: "家长",
  homeroom: "班主任代填"
};

const route = useRoute();
const rows = ref<StudentLeaveRow[]>([]);
const extensionVisible = ref(false);
const extensionSaving = ref(false);
const extensionTo = ref("");
const extensionReason = ref("");
function openExtension() {
  extensionVisible.value = true;
  extensionTo.value = "";
  extensionReason.value = "";
}
async function submitExtension() {
  if (!current.value || extensionSaving.value) return;
  if (!extensionTo.value || !extensionReason.value.trim()) {
    message("请填写新的结束时间和续假原因", { type: "warning" });
    return;
  }
  extensionSaving.value = true;
  try {
    await extendStudentLeave(current.value.id, {
      to_at: extensionTo.value,
      reason: extensionReason.value.trim(),
    });
    current.value = (await getStudentLeaveDetail(current.value.id)).data;
    extensionVisible.value = false;
    message("续假已提交班主任审批", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, "续假提交失败"), { type: "error" });
  } finally {
    extensionSaving.value = false;
  }
}
const loading = ref(false);
const saving = ref(false);
const createVisible = ref(false);
const detailVisible = ref(false);
const current = ref<StudentLeaveRow | null>(null);
const studentOptions = ref<LeaveStudentOption[]>([]);
const studentsLoading = ref(false);

const canCreate = computed(() => hasPerms("student_leave:create"));
const canReturn = computed(() => hasPerms("student_leave:return"));

const view = computed(
  () => String(route.meta.leaveView || "apply") as "apply" | "gate"
);
const pageTitle = computed(
  () => ({ apply: "请假申请", gate: "门禁核验" })[view.value]
);

const query = reactive({
  keyword: "",
  status_code: "" as string,
  leave_type_code: "" as string
});
const canUseInPortrait = ref(true);
const form = reactive({
  student_id: "",
  leave_scope_code: "off_campus" as "on_campus" | "off_campus",
  leave_type_code: "personal_leave",
  from_at: "",
  to_at: "",
  reason: ""
});

const applyColumns: TableColumnList = [
  { label: "单号", prop: "request_no", minWidth: 150 },
  { label: "学生", prop: "student_name", minWidth: 132, slot: "student" },
  { label: "学号", prop: "student_no", width: 120 },
  { label: "班级", prop: "class_name_snapshot", minWidth: 120 },
  { label: "类型", width: 80, slot: "leaveType" },
  { label: "请假时间", minWidth: 220, slot: "leaveTime" },
  { label: "天数", prop: "leave_days", width: 70 },
  { label: "申请来源", width: 110, slot: "applicantType" },
  { label: "状态", width: 150, slot: "status" },
  { label: "操作", width: 90, fixed: "right", slot: "operation" }
];

const gateColumns: TableColumnList = [
  { label: "学生", prop: "student_name", minWidth: 132, slot: "student" },
  { label: "学号", prop: "student_no", width: 120 },
  { label: "班级", prop: "class_name_snapshot", minWidth: 120 },
  { label: "有效请假时段", minWidth: 220, slot: "leaveTime" },
  { label: "类型", width: 80, slot: "leaveType" },
  { label: "放行建议", width: 120, slot: "gateAdvice" }
];

const columns = computed(
  () => ({ apply: applyColumns, gate: gateColumns })[view.value]
);

const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});

function leaveTypeLabel(code: string) {
  return leaveTypeOptions.find(item => item.value === code)?.label ?? code;
}

function applicantTypeLabel(code: string) {
  return applicantTypeLabels[code] ?? code;
}

function statusText(row: StudentLeaveRow) {
  const label =
    statusOptions.find(item => item.value === row.status_code)?.label ??
    row.status_code;
  return row.status_code === "submitted" && row.current_task_name
    ? `待${row.current_task_name}`
    : label;
}

function statusTag(code: string) {
  if (code === "approved" || code === "returned") return "success";
  if (code === "rejected") return "danger";
  if (code === "cancelled") return "info";
  return "warning";
}

function isLeaveActive(row: StudentLeaveRow) {
  const now = Date.now();
  const from = new Date(row.from_at.replace(" ", "T")).getTime();
  const to = new Date(row.to_at.replace(" ", "T")).getTime();
  return now >= from && now <= to;
}

/** 撤销只对申请人本人生效（服务端校验） */
function canCancel(row: StudentLeaveRow) {
  return (
    view.value === "apply" &&
    hasPerms("student_leave:cancel") &&
    ["draft", "submitted", "rejected"].includes(row.status_code)
  );
}

watch(view, () => {
  pagination.currentPage = 1;
  resetQueryFields();
  refreshRows();
});

function listParams(): StudentLeaveListParams {
  const base: StudentLeaveListParams = {
    page: pagination.currentPage,
    page_size: pagination.pageSize,
    keyword: query.keyword.trim() || undefined
  };
  if (view.value === "apply") {
    return {
      ...base,
      status_code: query.status_code || undefined,
      leave_type_code: query.leave_type_code || undefined
    };
  }
  return { ...base, status_code: "approved" };
}

async function refreshRows() {
  if (view.value === "gate" && !query.keyword.trim()) {
    rows.value = [];
    pagination.total = 0;
    return;
  }
  loading.value = true;
  try {
    const {
      code,
      data,
      message: apiMessage
    } = await listStudentLeaves(listParams());
    if (code === 0) {
      rows.value = data.items || [];
      pagination.total = data.total;
      pagination.pageSize = data.page_size;
      pagination.currentPage = data.page;
    } else {
      message(apiMessage || "查询请假失败", { type: "error" });
    }
  } catch (error) {
    message(getHttpErrorMessage(error, "查询请假失败"), { type: "error" });
  } finally {
    loading.value = false;
  }
}

function onSearch() {
  pagination.currentPage = 1;
  refreshRows();
}

function resetQueryFields() {
  query.keyword = "";
  query.status_code = "";
  query.leave_type_code = "";
}

function resetQuery() {
  resetQueryFields();
  onSearch();
}

function onPageSizeChange(value: number) {
  pagination.pageSize = value;
  pagination.currentPage = 1;
  refreshRows();
}

function onPageCurrentChange(value: number) {
  pagination.currentPage = value;
  refreshRows();
}

async function searchStudents(keyword = "") {
  studentsLoading.value = true;
  try {
    const { code, data } = await listLeaveStudents(keyword.trim());
    if (code === 0) studentOptions.value = data;
  } catch (error) {
    message(getHttpErrorMessage(error, "加载学生失败"), { type: "error" });
  } finally {
    studentsLoading.value = false;
  }
}

function openCreate() {
  canUseInPortrait.value = true;
  Object.assign(form, {
    student_id: "",
    leave_scope_code: "off_campus",
    leave_type_code: "personal_leave",
    from_at: "",
    to_at: "",
    reason: ""
  });
  createVisible.value = true;
  searchStudents();
}

async function submitCreate() {
  if (!form.student_id || !form.from_at || !form.to_at || !form.reason) {
    message("请完整填写学生、时段和事由", { type: "warning" });
    return;
  }
  if (form.from_at >= form.to_at) {
    message("结束时间必须晚于开始时间", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const res = await createStudentLeave({ ...form, ...(studentOptions.value.find(s => s.id === form.student_id)?.is_homeroom ? { can_use_in_portrait: canUseInPortrait.value } : {}) });
    if (res.code !== 0) throw new Error(res.message);
    createVisible.value = false;
    message("请假已提交，进入审批流程", { type: "success" });
    await refreshRows();
  } catch (error) {
    message(getHttpErrorMessage(error, "提交请假失败"), { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function openDetail(row: Pick<StudentLeaveRow, "id">) {
  extensionVisible.value = false;
  try {
    const { code, data } = await getStudentLeaveDetail(row.id);
    if (code !== 0 || !data) throw new Error("无法读取请假详情");
    current.value = data;
    detailVisible.value = true;
  } catch (error) {
    message(getHttpErrorMessage(error, "无法读取请假详情"), { type: "error" });
  }
}

async function reloadCurrent(row: StudentLeaveRow) {
  await refreshRows();
  await openDetail(row);
}

async function doCancel(row: StudentLeaveRow) {
  try {
    await ElMessageBox.confirm("确定撤销该请假申请？", "撤销申请", {
      confirmButtonClass: "app-button-warning",
      type: "warning"
    });
    await cancelStudentLeave(row.id);
    message("已撤销", { type: "success" });
    await reloadCurrent(row);
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "撤销失败"), { type: "error" });
  }
}

async function doReturn(row: StudentLeaveRow) {
  try {
    await ElMessageBox.confirm("确认学生已返校并销假？", "销假", {
      confirmButtonClass: "app-button-success",
      type: "info"
    });
    await returnStudentLeave(row.id);
    message("已销假", { type: "success" });
    await reloadCurrent(row);
  } catch (error) {
    if (error === "cancel" || error === "close") return;
    message(getHttpErrorMessage(error, "销假失败"), { type: "error" });
  }
}

onMounted(() => {
  refreshRows();
});
watch(() => route.query.leave_id, id => {
  if (typeof id === "string" && id) void openDetail({ id });
}, { immediate: true });
</script>

<style scoped>
.leave-student {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.leave-student :deep(.el-avatar) {
  flex-shrink: 0;
}
.daily-page {
  padding: 18px;
}

.text-primary {
  color: var(--el-color-primary);
}

.text-success {
  color: var(--el-color-success);
}

.text-warning {
  color: var(--el-color-warning);
}

.text-danger {
  color: var(--el-color-danger);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.title-toolbar {
  justify-content: space-between;
  margin-bottom: 8px;
}

.title-toolbar h2 {
  margin: 0;
  font-size: 18px;
}

.title-toolbar p {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.mb-tabs {
  margin-bottom: 4px;
}

.muted {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.thumb,
.preview-img {
  width: 40px;
  height: 40px;
  border-radius: 6px;
}

.photo-preview {
  display: flex;
  gap: 10px;
  align-items: center;
}

.detail-title {
  margin: 22px 0 16px;
  font-size: 16px;
}

.w-full {
  width: 100%;
}

.form-tip {
  padding-left: 108px;
}

.drawer-actions {
  display: flex;
  gap: 8px;
  margin: 16px 0;
}

.detail-progress {
  margin-top: 8px;
}
</style>
