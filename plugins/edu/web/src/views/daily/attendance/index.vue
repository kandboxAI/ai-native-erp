<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import {
  batchApproveDailyLeave,
  executeDailyAction,
  getDailyList,
  getDailyOptions,
  saveDailyRow
} from "@plugins/edu/web/src/api/eduDailyManagement";
import { statusTagType } from "@plugins/edu/web/src/views/daily/schemas";
import { mergeDailyOptions } from "@plugins/edu/web/src/views/daily/options";
import { now, today } from "@plugins/edu/web/src/views/admissions/shared/utils/management";

defineOptions({ name: "DailyAttendance" });

const route = useRoute();
const router = useRouter();
const activeTab = ref(String(route.query.tab || "attendance"));
const loading = ref(false);
const attendanceRows = ref<Record<string, any>[]>([]);
const leaveRows = ref<Record<string, any>[]>([]);
const selectedLeaves = ref<Record<string, any>[]>([]);
const batchApproving = ref(false);
const profileRows = ref<Record<string, any>[]>([]);
const options = ref<Record<string, any[]>>(mergeDailyOptions());
const attendanceDialog = ref(false);
const attendanceSubmitting = ref(false);
const leaveDialog = ref(false);
const query = reactive({ keyword: "", class_name: "", status: "" });

const attendanceForm = reactive({
  date: today(),
  class_name: "计算机应用2601班",
  session: "晨间点名",
  students: [] as string[],
  status: "出勤",
  source: "班主任点名",
  operator: "演示人员19"
});

const leaveForm = reactive({
  student: "",
  class_name: "",
  leave_type: "病假",
  from_date: today(),
  to_date: today(),
  days: 1,
  reason: "",
  applicant: "教职工代录",
  applicant_type: "教职工",
  applicant_name: "当前用户",
  applicant_account: "current_user",
  source_channel: "PC管理端",
  is_proxy: "是",
  proxy_note: ""
});

function dateTimestamp(value: string) {
  const [year, month, day] = value.split("-").map(Number);
  if (!year || !month || !day) return Number.NaN;
  return Date.UTC(year, month - 1, day);
}

function syncLeaveDays() {
  const start = dateTimestamp(leaveForm.from_date);
  const end = dateTimestamp(leaveForm.to_date);
  leaveForm.days =
    Number.isFinite(start) && Number.isFinite(end) && end >= start
      ? Math.floor((end - start) / 86400000) + 1
      : 0;
}

watch(() => [leaveForm.from_date, leaveForm.to_date], syncLeaveDays, {
  immediate: true
});

watch(
  () => attendanceForm.class_name,
  () => {
    const allowed = new Set(
      attendanceStudentOptions.value.map(item => item.value)
    );
    attendanceForm.students = attendanceForm.students.filter(item =>
      allowed.has(item)
    );
  }
);

const filteredAttendance = computed(() =>
  attendanceRows.value.filter(row => {
    const keyword = query.keyword.trim();
    return (
      (!keyword ||
        `${row.student_name}${row.student}${row.name}`.includes(keyword)) &&
      (!query.class_name || row.class_name === query.class_name) &&
      (!query.status || row.status === query.status)
    );
  })
);

const filteredLeaves = computed(() =>
  leaveRows.value.filter(row => {
    const keyword = query.keyword.trim();
    return (
      (!keyword ||
        `${row.student_name}${row.student}${row.name}`.includes(keyword)) &&
      (!query.class_name || row.class_name === query.class_name) &&
      (!query.status || row.status === query.status)
    );
  })
);

const filteredProfiles = computed(() =>
  profileRows.value.filter(row => {
    const keyword = query.keyword.trim();
    return (
      (!keyword || `${row.student_name}${row.student}`.includes(keyword)) &&
      (!query.class_name || row.class_name === query.class_name)
    );
  })
);

function canQuickApprove(row: Record<string, any>) {
  return (
    row.status === "待审批" &&
    row.approval_level === "班主任" &&
    Number(row.days || 0) >= 1 &&
    Number(row.days || 0) < 3 &&
    Boolean(row.reason && row.from_date && row.to_date)
  );
}

const attendanceStudentOptions = computed(() =>
  (options.value.student || []).filter(item => {
    const matchesClass =
      !item.class_name || item.class_name === attendanceForm.class_name;
    const recorded = attendanceRows.value.some(
      row =>
        row.student === item.value &&
        row.date === attendanceForm.date &&
        row.session === attendanceForm.session
    );
    return matchesClass && !recorded;
  })
);

function studentName(student: string) {
  return (
    options.value.student?.find(item => item.value === student)?.label ||
    student
  );
}

async function loadData() {
  loading.value = true;
  try {
    const [attendance, leave, profiles, optionResult] = await Promise.all([
      getDailyList({ entity: "attendance", page: 1, pageSize: 200 }),
      getDailyList({ entity: "leaveRequest", page: 1, pageSize: 200 }),
      getDailyList({ entity: "studentProfile", page: 1, pageSize: 200 }),
      getDailyOptions()
    ]);
    attendanceRows.value = attendance.data.list;
    leaveRows.value = leave.data.list;
    profileRows.value = profiles.data.list;
    options.value = mergeDailyOptions(optionResult.data);
  } finally {
    loading.value = false;
  }
}

async function submitAttendance() {
  if (attendanceSubmitting.value) return;
  if (!attendanceForm.students.length) {
    message("请至少选择一名学生", { type: "warning" });
    return;
  }
  attendanceSubmitting.value = true;
  try {
    const results = await Promise.all(
      attendanceForm.students.map(student =>
        saveDailyRow({
          entity: "attendance",
          date: attendanceForm.date,
          class_name: attendanceForm.class_name,
          session: attendanceForm.session,
          student,
          student_name: studentName(student),
          status: attendanceForm.status,
          source: attendanceForm.source,
          operator: attendanceForm.operator,
          disposition: attendanceForm.status === "出勤" ? "无需处理" : "待处理"
        })
      )
    );
    const succeeded = results.filter(result => result.success).length;
    const failed = results.length - succeeded;
    await loadData();
    if (failed) {
      message(`提交完成：成功 ${succeeded} 条，失败 ${failed} 条`, {
        type: "warning"
      });
    } else {
      message(`已提交 ${succeeded} 条考勤`, { type: "success" });
    }
    if (succeeded) {
      attendanceDialog.value = false;
      attendanceForm.students = [];
    }
  } finally {
    attendanceSubmitting.value = false;
  }
}

async function submitLeave() {
  if (
    !leaveForm.student ||
    !leaveForm.class_name ||
    !leaveForm.from_date ||
    !leaveForm.to_date ||
    !leaveForm.reason
  ) {
    message("请完整填写学生、班级、请假日期和请假事由", {
      type: "warning"
    });
    return;
  }
  if (leaveForm.days < 1) {
    message("结束日期不能早于开始日期", { type: "warning" });
    return;
  }
  const result = await saveDailyRow({
    entity: "leaveRequest",
    ...leaveForm,
    student_name: studentName(leaveForm.student),
    approval_level: leaveForm.days >= 3 ? "班主任审核" : "班主任",
    current_handler: "演示人员19",
    status: "待审批",
    approval_note: "",
    operator: "当前用户",
    operator_role: "班主任"
  });
  if (!result.success) {
    message(result.message || "请假申请提交失败", { type: "warning" });
    return;
  }
  message("请假申请已提交", { type: "success" });
  leaveDialog.value = false;
  await loadData();
}

async function handleLeave(row: Record<string, any>, action: string) {
  const actionName = action === "approve" ? "批准" : "驳回";
  const { value } = await ElMessageBox.prompt(
    `请输入${actionName}意见`,
    `${actionName}请假`,
    {
      confirmButtonClass:
        action === "approve" ? "app-button-success" : "app-button-warning",
      inputValue: action === "approve" ? "同意，请按时返校" : "请补充证明材料",
      confirmButtonText: actionName,
      cancelButtonText: "取消"
    }
  );
  const result = await executeDailyAction({
    entity: "leaveRequest",
    name: row.name,
    action,
    note: value,
    operator: "当前用户",
    operator_role: row.approval_level || "班主任"
  });
  if (!result.success) {
    message(result.message || "请假审批失败", { type: "warning" });
    return;
  }
  const transferred =
    action === "approve" && result.data?.approval_level === "年级主任";
  message(
    action === "reject"
      ? "已驳回申请"
      : transferred
        ? "班主任审核已通过，已转年级主任审批"
        : "已批准，并同步生成请假考勤",
    { type: "success" }
  );
  await loadData();
}

async function quickApproveLeave(row: Record<string, any>) {
  await ElMessageBox.confirm(
    `确认通过 ${row.student_name} 的${row.leave_type}申请（${row.days}天）？通过后将同步生成请假考勤。`,
    "快速通过请假",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认通过",
      cancelButtonText: "取消"
    }
  );
  const result = await executeDailyAction({
    entity: "leaveRequest",
    name: row.name,
    action: "approve",
    quick: true,
    note: "快速审批通过，请按时返校",
    operator: "当前用户",
    operator_role: "班主任"
  });
  if (!result.success) {
    message(result.message || "快速审批失败", { type: "warning" });
    await loadData();
    return;
  }
  message("请假已快速通过，并同步生成请假考勤", { type: "success" });
  await loadData();
}

function handleLeaveSelection(rows: Record<string, any>[]) {
  selectedLeaves.value = rows;
}

async function batchApproveLeaves() {
  const rows = selectedLeaves.value.filter(canQuickApprove);
  if (!rows.length) {
    message("请选择可快速审批的短期请假", { type: "warning" });
    return;
  }
  await ElMessageBox.confirm(
    `确认快速通过已选择的 ${rows.length} 条短期请假？系统会逐条校验，并为通过记录生成请假考勤。`,
    "批量通过请假",
    {
      confirmButtonClass: "app-button-success",
      type: "warning",
      confirmButtonText: "确认批量通过",
      cancelButtonText: "取消"
    }
  );
  batchApproving.value = true;
  try {
    const result = await batchApproveDailyLeave({
      names: rows.map(row => row.name),
      note: "批量快速审批通过，请按时返校",
      operator: "当前用户",
      operator_role: "班主任"
    });
    const summary = result.data;
    if (!result.success || !summary) {
      message(result.message || "批量审批失败", { type: "warning" });
      return;
    }
    const failureText = summary.failures
      .map(item => `${item.name}：${item.message}`)
      .join("；");
    message(
      summary.failed
        ? `已通过 ${summary.approved} 条，失败 ${summary.failed} 条：${failureText}`
        : `已批量通过 ${summary.approved} 条请假申请`,
      { type: summary.failed ? "warning" : "success" }
    );
  } finally {
    batchApproving.value = false;
    await loadData();
  }
}

async function closeLeave(row: Record<string, any>) {
  const result = await executeDailyAction({
    entity: "leaveRequest",
    name: row.name,
    action: "close",
    return_at: now(),
    note: "学生已返校，完成销假"
  });
  if (!result.success) {
    message(result.message || "销假失败", { type: "warning" });
    return;
  }
  message("已完成销假", { type: "success" });
  await loadData();
}

async function resolveAttendance(row: Record<string, any>) {
  const { value } = await ElMessageBox.prompt(
    "记录核实结果或处置说明",
    "考勤异常处置",
    {
      inputValue: "已联系学生并完成核实",
      confirmButtonText: "完成处置"
    }
  );
  const result = await executeDailyAction({
    entity: "attendance",
    name: row.name,
    action: "resolve",
    note: value
  });
  if (!result.success) {
    message(result.message || "考勤异常处置失败", { type: "warning" });
    return;
  }
  message("考勤异常已处理", { type: "success" });
  await loadData();
}

function resetQuery() {
  Object.assign(query, { keyword: "", class_name: "", status: "" });
}

watch(activeTab, tab => {
  router.replace({ query: tab === "attendance" ? {} : { tab } });
  resetQuery();
});

onMounted(() => {
  query.keyword = String(route.query.source || "");
  loadData();
});
function resetSearch() {
  resetQuery();
  return loadData();
}
</script>

<template>
  <div v-loading="loading" class="daily-page">
    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="学生考勤" name="attendance" />
        <el-tab-pane label="请假审批" name="leave" />
        <el-tab-pane label="学生管理档案" name="profile" />
      </el-tabs>

      <div class="toolbar">
        <el-input
          v-model="query.keyword"
          clearable
          placeholder="搜索学生或单号"
          class="w-52.5!"
        />
        <el-select
          v-model="query.class_name"
          clearable
          placeholder="全部班级"
          class="w-50!"
        >
          <el-option
            v-for="item in options.class"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-if="activeTab !== 'profile'"
          v-model="query.status"
          clearable
          placeholder="全部状态"
          class="w-35!"
        >
          <el-option
            v-for="status in activeTab === 'attendance'
              ? ['出勤', '迟到', '早退', '缺勤', '请假']
              : [
                  '待审批',
                  '待补充材料',
                  '待返校',
                  '逾期未返校',
                  '已驳回',
                  '已销假'
                ]"
            :key="status"
            :label="status"
            :value="status"
          />
        </el-select>
        <div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="loadData"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetSearch">重置</el-button>
        </div>
        <div class="toolbar-spacer" />
        <el-button
          data-action="primary"
          v-if="activeTab === 'attendance'"
          v-perms="['daily:attendance:create']"
          type="primary"
          @click="attendanceDialog = true"
        >
          批量点名
        </el-button>
        <template v-else-if="activeTab === 'leave'">
          <el-button
            data-action="success"
            v-perms="['daily:leave:approve']"
            :disabled="!selectedLeaves.length"
            :loading="batchApproving"
            @click="batchApproveLeaves"
          >
            批量通过<span v-if="selectedLeaves.length">
              （{{ selectedLeaves.length }}）</span
            >
          </el-button>
          <el-button
            data-action="primary"
            v-perms="['daily:leave:create']"
            type="primary"
            @click="leaveDialog = true"
          >
            发起请假
          </el-button>
        </template>
      </div>

      <el-table
        v-if="activeTab === 'attendance'"
        :data="filteredAttendance"
        stripe
        class="mt-4"
      >
        <el-table-column prop="date" label="日期" width="110" />
        <el-table-column prop="student_name" label="学生" width="100" />
        <el-table-column prop="class_name" label="行政班" min-width="170" />
        <el-table-column prop="session" label="考勤时段" width="120" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" width="120" />
        <el-table-column prop="operator" label="登记人" width="90" />
        <el-table-column prop="disposition" label="处置状态" width="100" />
        <el-table-column
          prop="handling_note"
          label="处置说明"
          min-width="180"
        />
        <el-table-column label="操作" fixed="right" width="110">
          <template #default="{ row }">
            <el-button
              data-action="primary"
              v-if="row.disposition === '待处理'"
              v-perms="['daily:attendance:resolve']"
              link
              type="primary"
              @click="resolveAttendance(row)"
            >
              异常处置
            </el-button>
            <span v-else class="muted">已闭环</span>
          </template>
        </el-table-column>
      </el-table>

      <el-table
        v-else-if="activeTab === 'leave'"
        :data="filteredLeaves"
        stripe
        class="mt-4"
        @selection-change="handleLeaveSelection"
      >
        <el-table-column
          type="selection"
          width="46"
          :selectable="canQuickApprove"
        />
        <el-table-column prop="name" label="申请单号" min-width="160" />
        <el-table-column prop="student_name" label="学生" width="100" />
        <el-table-column prop="class_name" label="行政班" min-width="170" />
        <el-table-column prop="leave_type" label="类型" width="80" />
        <el-table-column label="请假时间" min-width="210">
          <template #default="{ row }">
            {{ row.from_date }} 至 {{ row.to_date }}（{{ row.days }}天）
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="事由" min-width="160" />
        <el-table-column label="申请来源" min-width="145">
          <template #default="{ row }">
            <div>{{ row.applicant_name || row.applicant }}</div>
            <div class="muted">
              {{ row.source_channel || "历史数据" }}
              <span v-if="row.relation"> / {{ row.relation }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="approval_level" label="审批层级" width="100" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column
          prop="approval_note"
          label="审批意见"
          min-width="160"
        />
        <el-table-column label="操作" fixed="right" width="225">
          <template #default="{ row }">
            <template v-if="row.status === '待审批'">
              <el-button
                data-action="success"
                v-if="canQuickApprove(row)"
                v-perms="['daily:leave:approve']"
                link
                type="success"
                @click="quickApproveLeave(row)"
              >
                快速通过
              </el-button>
              <el-button
                data-action="view"
                v-perms="['daily:leave:approve']"
                link
                type="primary"
                @click="handleLeave(row, 'approve')"
              >
                审批
              </el-button>
              <el-button
                data-action="warning"
                v-perms="['daily:leave:approve']"
                link
                type="danger"
                @click="handleLeave(row, 'reject')"
              >
                驳回
              </el-button>
            </template>
            <el-button
              data-action="success"
              v-else-if="
                ['已批准', '待返校', '逾期未返校'].includes(row.status)
              "
              v-perms="['daily:leave:close']"
              link
              type="primary"
              @click="closeLeave(row)"
            >
              销假
            </el-button>
            <span v-else class="muted">流程结束</span>
          </template>
        </el-table-column>
      </el-table>

      <el-table v-else :data="filteredProfiles" stripe class="mt-4">
        <el-table-column prop="student" label="学号" min-width="145" />
        <el-table-column prop="student_name" label="学生" width="100" />
        <el-table-column prop="class_name" label="行政班" min-width="170" />
        <el-table-column prop="campus" label="校区" width="100" />
        <el-table-column prop="dormitory" label="住宿信息" min-width="160" />
        <el-table-column prop="attendance_count" label="考勤记录" width="90" />
        <el-table-column
          prop="attendance_abnormal_count"
          label="考勤异常"
          width="90"
        />
        <el-table-column prop="leave_count" label="请假次数" width="90" />
        <el-table-column label="在途请假" width="110">
          <template #default="{ row }">
            <el-tag
              :type="statusTagType(row.current_leave_status)"
              effect="plain"
            >
              {{ row.current_leave_status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="待闭环预警" width="105">
          <template #default="{ row }">
            <el-tag :type="row.open_alert_count ? 'danger' : 'success'">
              {{ row.open_alert_count }} 项
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column
          prop="latest_risk"
          label="最新风险"
          min-width="190"
          show-overflow-tooltip
        />
      </el-table>
    </el-card>

    <el-dialog v-model="attendanceDialog" title="批量点名" width="560px">
      <el-form label-width="100px">
        <el-form-item label="日期" required>
          <el-date-picker
            v-model="attendanceForm.date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="行政班" required>
          <el-select v-model="attendanceForm.class_name" class="w-full">
            <el-option
              v-for="item in options.class"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="学生" required>
          <el-select
            v-model="attendanceForm.students"
            multiple
            filterable
            collapse-tags
            class="w-full"
          >
            <el-option
              v-for="item in attendanceStudentOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="时段">
          <el-select v-model="attendanceForm.session" class="w-full">
            <el-option
              v-for="item in ['晨间点名', '第一节课', '下午点名', '全天']"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="考勤结果">
          <el-radio-group v-model="attendanceForm.status">
            <el-radio-button
              v-for="item in ['出勤', '迟到', '早退', '缺勤']"
              :key="item"
              :value="item"
            >
              {{ item }}
            </el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="来源">
          <el-select v-model="attendanceForm.source" class="w-full">
            <el-option label="班主任点名" value="班主任点名" />
            <el-option label="任课教师点名" value="任课教师点名" />
            <el-option label="设备数据导入" value="设备数据导入" disabled />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="attendanceDialog = false">取消</el-button>
        <el-button
          data-action="primary"
          type="primary"
          :loading="attendanceSubmitting"
          @click="submitAttendance"
          >提交点名</el-button
        >
      </template>
    </el-dialog>

    <el-dialog v-model="leaveDialog" title="发起学生请假" width="560px">
      <el-form label-width="100px">
        <el-form-item label="学生" required>
          <el-select
            v-model="leaveForm.student"
            filterable
            class="w-full"
            @change="
              value => {
                const student = options.student?.find(
                  item => item.value === value
                );
                leaveForm.class_name =
                  student?.class_name || leaveForm.class_name;
              }
            "
          >
            <el-option
              v-for="item in options.student"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="行政班" required>
          <el-select v-model="leaveForm.class_name" class="w-full">
            <el-option
              v-for="item in options.class"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="请假类型">
          <el-select v-model="leaveForm.leave_type" class="w-full">
            <el-option label="病假" value="病假" />
            <el-option label="事假" value="事假" />
            <el-option label="其他" value="其他" />
          </el-select>
        </el-form-item>
        <el-form-item label="开始日期">
          <el-date-picker
            v-model="leaveForm.from_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="结束日期">
          <el-date-picker
            v-model="leaveForm.to_date"
            value-format="YYYY-MM-DD"
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="请假天数">
          <el-input-number
            v-model="leaveForm.days"
            :min="0"
            disabled
            class="w-full!"
          />
        </el-form-item>
        <el-form-item label="请假事由" required>
          <el-input v-model="leaveForm.reason" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item label="代录说明">
          <el-input
            v-model="leaveForm.proxy_note"
            type="textarea"
            :rows="2"
            placeholder="可记录家长来电、线下材料等代录依据"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="leaveDialog = false">取消</el-button>
        <el-button data-action="primary" type="primary" @click="submitLeave">提交申请</el-button>
      </template>
    </el-dialog>
  </div>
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

.toolbar-spacer {
  flex: 1;
}

.muted {
  color: var(--el-text-color-placeholder);
}

.form-hint {
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
