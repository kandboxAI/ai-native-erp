<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import { useRouter } from "vue-router";
import WorkflowApprovalProgress from "@/components/workflow/WorkflowApprovalProgress.vue";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import {
  actStatusApplication,
  getStatusStudents,
  getStatusGuardians,
  createStatusApplication,
  updateStatusApplication,
  resubmitStatusApplication,
  getStatusApplication,
  listStatusApplications,
  type StatusRow,
  type StatusStudentOption,
  type StatusGuardianOption
} from "@plugins/edu/web/src/api/eduStudentStatus";
defineOptions({ name: "StuAcademicStatus" });
const router = useRouter();
const can = (action: string) =>
  useUserStoreHook().permissions.includes(`registration_change:${action}`);
const types = {
  suspend: "休学",
  resume: "复学",
  withdraw: "退学",
  transfer_out: "转学"
};
const statuses = {
  submitted: "待审批",
  approved: "已批准",
  rejected: "已驳回",
  cancelled: "已撤回"
};
const rows = ref<StatusRow[]>([]);
const students = ref<StatusStudentOption[]>([]);
const guardians = ref<StatusGuardianOption[]>([]);
const selectedGuardianId = ref("");
const guardiansLoading = ref(false);
const guardiansError = ref("");
let guardianRequest = 0;
let studentRequest = 0;
const guardianRelations: Record<string, string> = {
  father: "父亲",
  mother: "母亲",
  grandfather: "祖父",
  grandmother: "祖母",
  other: "其他"
};
const loading = ref(false),
  saving = ref(false),
  visible = ref(false);
const current = ref<StatusRow | null>(null);
const query = reactive({
  keyword: "",
  status_code: "",
  change_type_code: "",
  page: 1,
  page_size: 20
});
const total = ref(0);
const editingId = ref("");
const form = reactive<Record<string, string>>({
  student_id: "",
  change_type_code: "suspend",
  effective_date: "",
  end_date: "",
  reason: "",
  guardian_name: "",
  guardian_mobile: "",
  transfer_school: ""
});
async function load() {
  loading.value = true;
  try {
    const { data } = await listStatusApplications(query);
    rows.value = data.items;
    total.value = data.total;
  } finally {
    loading.value = false;
  }
}
async function searchStudents(keyword = "") {
  const request = ++studentRequest;
  try {
    const { data } = await getStatusStudents(keyword);
    if (request === studentRequest) students.value = data;
  } catch {
    if (request === studentRequest) students.value = [];
  }
}
function resetGuardians() {
  guardianRequest++;
  guardians.value = [];
  selectedGuardianId.value = "";
  guardiansError.value = "";
  guardiansLoading.value = false;
}
async function loadGuardians(preserveContact = false) {
  const previousName = form.guardian_name;
  const previousMobile = form.guardian_mobile;
  resetGuardians();
  form.guardian_name = "";
  form.guardian_mobile = "";
  const studentId = form.student_id;
  if (!studentId) return;
  const request = ++guardianRequest;
  guardiansLoading.value = true;
  try {
    const { data } = await getStatusGuardians(studentId);
    if (request !== guardianRequest || studentId !== form.student_id) return;
    guardians.value = data;
    if (preserveContact) {
      const original = data.find(
        item =>
          item.full_name === previousName && item.mobile === previousMobile
      );
      if (original) {
        selectedGuardianId.value = original.id;
        selectGuardian(original.id);
      }
    }
  } catch {
    if (request === guardianRequest)
      guardiansError.value = "监护人加载失败，请重试";
  } finally {
    if (request === guardianRequest) guardiansLoading.value = false;
  }
}
function selectGuardian(id: string) {
  const selected = guardians.value.find(item => item.id === id);
  form.guardian_name = selected?.full_name || "";
  form.guardian_mobile = selected?.mobile || "";
}
function openCreate() {
  resetGuardians();
  editingId.value = "";
  Object.keys(form).forEach(key => {
    form[key] = "";
  });
  form.change_type_code = "suspend";
  form.effective_date = new Date().toLocaleDateString("sv-SE");
  visible.value = true;
  searchStudents();
}
async function edit(id: string) {
  const { data } = await getStatusApplication(id);
  editingId.value = id;
  Object.keys(form).forEach(key => {
    form[key] = String(data[key] || "");
  });
  await searchStudents(data.student_no);
  if (!students.value.some(item => item.id === data.student_id))
    students.value.push({
      id: data.student_id,
      full_name: data.student_name,
      student_no: data.student_no
    });
  await loadGuardians(true);
  visible.value = true;
}
async function submit() {
  if (guardiansLoading.value || !selectedGuardianId.value) {
    message("请选择该学生绑定的监护人", { type: "warning" });
    return;
  }
  const required = {
    student_id: "学生",
    effective_date: "生效日期",
    reason: "事由",
    guardian_name: "监护人",
    guardian_mobile: "监护人电话",
    ...(form.change_type_code === "suspend"
      ? { end_date: "休学结束日期" }
      : {}),
    ...(form.change_type_code === "transfer_out"
      ? { transfer_school: "拟转入学校" }
      : {})
  };
  const missing = Object.entries(required)
    .filter(([key]) => !form[key]?.trim())
    .map(([, label]) => label);
  if (missing.length) {
    message(`请填写：${missing.join("、")}`, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const payload = {
      ...form,
      end_date: form.change_type_code === "suspend" ? form.end_date : null,
      transfer_school:
        form.change_type_code === "transfer_out" ? form.transfer_school : null
    };
    if (editingId.value) {
      await updateStatusApplication(editingId.value, payload);
      await resubmitStatusApplication(editingId.value);
    } else await createStatusApplication(payload);
    visible.value = false;
    message("申请已提交，审批人在“我的审批”办理", { type: "success" });
    await load();
  } finally {
    saving.value = false;
  }
}
async function detail(id: string) {
  current.value = (await getStatusApplication(id)).data;
}
async function act(id: string, action: "cancel" | "execute") {
  const row = rows.value.find(item => item.id === id);
  let confirmText = "确认撤回此申请？";
  if (action === "execute") {
    confirmText =
      row?.change_type_code === "suspend"
        ? "确认办理休学？将停用登录账号；若学生仍在住将自动退宿。"
        : row?.change_type_code === "resume"
          ? "确认办理复学？将恢复在籍与登录；宿舍需另行办理入住。"
          : "确认办理此学籍异动？";
  }
  await ElMessageBox.confirm(confirmText, "确认操作", {
    confirmButtonClass: action === "cancel" ? "app-button-warning" : ""
  });
  await actStatusApplication(id, action);
  message("操作成功", { type: "success" });
  await load();
}
onMounted(load);
function searchList() {
  query.page = 1;
  return load();
}

function resetList() {
  Object.assign(query, { keyword: "", status_code: "", change_type_code: "" });
  return searchList();
}
</script>
<template>
  <ReListPresentation>
  <div class="status-page list-page list-presentation-container">
    <ReListHeading data-list-key="index-0" />
    <section class="list-query-panel">
      <div class="toolbar list-filters">
        <el-input
          v-model="query.keyword"
          placeholder="请输入学生姓名 / 学号"
          clearable
          style="width: 220px"
        />
        <el-select
          v-model="query.change_type_code"
          placeholder="请选择变动类型"
          clearable
          style="width: 140px"
          ><el-option
            v-for="(label, value) in types"
            :key="value"
            :value="value"
            :label="label"
        /></el-select>
        <el-select
          v-model="query.status_code"
          placeholder="请选择状态"
          clearable
          style="width: 140px"
          ><el-option
            v-for="(label, value) in statuses"
            :key="value"
            :value="value"
            :label="label"
        /></el-select>
        <div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="searchList"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetList">重置</el-button>
        </div>
      </div>
      <ReListTable
        :list-heading="false"
        list-key="index-0"
        :list-refresh="load"
        v-loading="loading"
        :data="rows"
        stripe
      >
        <el-table-column prop="student_name" label="学生" /><el-table-column
          prop="student_no"
          label="学号"
        /><el-table-column
          prop="change_type"
          label="类型"
          width="80"
        /><el-table-column
          prop="effective_date"
          label="生效日期"
          width="120"
        /><el-table-column label="休学结束" width="120"
          ><template #default="{ row }">{{
            row.change_type_code === "suspend" ? row.end_date || "—" : "—"
          }}</template></el-table-column
        ><el-table-column prop="reason" label="事由" show-overflow-tooltip />
        <el-table-column prop="status_code" label="审批状态"
          ><template #default="{ row }">{{
            statuses[row.status_code] || row.status_code
          }}</template></el-table-column
        >
        <el-table-column label="办理结果"
          ><template #default="{ row }">{{
            row.execution_status === "completed"
              ? "已办理"
              : row.execution_status === "awaiting_exit"
                ? "离校联办中"
                : row.execution_status === "exit_cancelled"
                  ? "离校联办已撤销"
                  : row.status_code === "approved"
                    ? "待生效办理"
                    : "—"
          }}</template></el-table-column
        >
        <el-table-column label="操作" width="200"
          ><template #default="{ row }">
            <el-button
              data-action="view"
              v-if="can('detail')"
              link
              type="primary"
              @click="detail(row.id)"
              >详情</el-button
            >
            <el-button
              data-list-action="edit"
              v-if="
                can('update') &&
                can('detail') &&
                can('create') &&
                row.is_applicant &&
                row.status_code === 'rejected'
              "
              link
              type="primary"
              @click="edit(row.id)"
              >修改重提</el-button
            >
            <el-button
              data-action="warning"
              v-if="
                can('cancel') &&
                row.is_applicant &&
                row.status_code === 'submitted'
              "
              link
              type="danger"
              @click="act(row.id, 'cancel')"
              >撤回</el-button
            >
            <el-button
              data-action="primary"
              v-if="
                can('execute') &&
                row.status_code === 'approved' &&
                row.execution_status === 'pending' &&
                ['suspend', 'resume'].includes(row.change_type_code)
              "
              link
              type="primary"
              @click="act(row.id, 'execute')"
              >办理</el-button
            >
            <el-button
              data-action="primary"
              v-if="
                row.exit_id &&
                useUserStoreHook().permissions.includes('student:list')
              "
              link
              type="primary"
              @click="router.push(`/students/list/profile/${row.student_id}`)"
              >离校联办</el-button
            >
          </template></el-table-column
        >

        <template #list-actions
          ><el-button data-action="primary" v-if="can('create')" type="primary" @click="openCreate"
            >发起学籍变更</el-button
          ></template
        >

        <template #list-pagination
          ><ReListPagination
            v-model:current-page="query.page"
            v-model:page-size="query.page_size"
            :total="total"
            @current-change="load"
        /></template>
      </ReListTable>
    </section>

    <el-dialog
      v-model="visible"
      title="发起学籍变更"
      width="620px"
      @closed="resetGuardians"
    >
      <el-form label-width="110px">
        <el-form-item label="变动类型" required
          ><el-select v-model="form.change_type_code"
            ><el-option
              v-for="(label, value) in types"
              :key="value"
              :value="value"
              :label="label" /></el-select
        ></el-form-item>
        <el-form-item label="学生" required
          ><el-select
            v-model="form.student_id"
            :disabled="!!editingId"
            filterable
            remote
            :remote-method="searchStudents"
            style="width: 100%"
            @change="loadGuardians(false)"
            ><el-option
              v-for="stu in students"
              :key="stu.id"
              :value="stu.id"
              :label="`${stu.full_name}（${stu.student_no}）`" /></el-select
        ></el-form-item>
        <el-form-item label="生效日期" required
          ><el-date-picker
            v-model="form.effective_date"
            value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item
          v-if="form.change_type_code === 'suspend'"
          label="休学结束日期"
          required
          ><el-date-picker v-model="form.end_date" value-format="YYYY-MM-DD"
        /></el-form-item>
        <el-form-item label="事由" required
          ><el-input v-model="form.reason" type="textarea" maxlength="1000"
        /></el-form-item>
        <el-form-item
          v-if="form.change_type_code === 'transfer_out'"
          label="拟转入学校"
          required
          ><el-input v-model="form.transfer_school"
        /></el-form-item>
        <el-form-item label="监护人" required
          ><el-select
            v-model="selectedGuardianId"
            :loading="guardiansLoading"
            :disabled="!form.student_id || guardiansLoading"
            placeholder="先选学生，再选择绑定的监护人"
            style="width: 100%"
            @change="selectGuardian"
          >
            <el-option
              v-for="guardian in guardians"
              :key="guardian.id"
              :value="guardian.id"
              :disabled="!guardian.mobile"
              :label="`${guardian.full_name}（${guardianRelations[guardian.relation_code] || guardian.relation_code}）${guardian.mobile ? ' ' + guardian.mobile : ' · 未维护电话'}`"
            /> </el-select></el-form-item
        ><el-form-item label="监护人电话" required
          ><el-input
            v-model="form.guardian_mobile"
            readonly
            placeholder="选择监护人后自动带入"
        /></el-form-item>
        <el-alert
          v-if="guardiansError"
          :title="guardiansError"
          type="error"
          :closable="false"
        />
        <el-button
          data-action="primary"
          v-if="guardiansError"
          link
          type="primary"
          @click="loadGuardians(false)"
          >重新加载监护人</el-button
        >
        <el-alert
          v-else-if="form.student_id && !guardiansLoading && !guardians.length"
          title="该学生尚未绑定有效监护人，请先在学生档案的监护人页签中关联。"
          type="warning"
          :closable="false"
        />
        <el-alert
          v-else-if="guardians.some((item) => !item.mobile)"
          title="未维护联系电话的监护人不可选择，请先到监护人页面补齐。"
          type="warning"
          :closable="false"
        /> </el-form
      ><template #footer
        ><el-button data-action="neutral" @click="visible = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="submit"
          >提交申请</el-button
        ></template
      >
    </el-dialog>
    <el-drawer
      :model-value="!!current"
      title="学籍变更详情"
      size="550px"
      @close="current = null"
    >
      <template v-if="current"
        ><el-descriptions :column="1" border
          ><el-descriptions-item label="单号">{{
            current.id
          }}</el-descriptions-item
          ><el-descriptions-item label="学生"
            >{{ current.student_name }} /
            {{ current.student_no }}</el-descriptions-item
          ><el-descriptions-item label="类型">{{
            current.change_type
          }}</el-descriptions-item
          ><el-descriptions-item label="生效日期">{{
            current.effective_date
          }}</el-descriptions-item
          ><el-descriptions-item v-if="current.end_date" label="休学结束日期">{{
            current.end_date
          }}</el-descriptions-item>
          <el-descriptions-item label="监护人"
            >{{ current.guardian_name }} /
            {{ current.guardian_mobile }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="current.transfer_school"
            label="拟转入学校"
            >{{ current.transfer_school }}</el-descriptions-item
          >
          <el-descriptions-item label="事由">{{
            current.reason
          }}</el-descriptions-item></el-descriptions
        >
        <WorkflowApprovalProgress
          class="detail-progress"
          business-type="registration_change"
          :business-id="current.id"
      /></template>
    </el-drawer>
  </div>

  </ReListPresentation>
</template>
<style scoped>
.status-page {
  padding: 20px;
  background: var(--el-bg-color);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.hint {
  margin: 16px 0;
  color: var(--el-text-color-secondary);
}

.el-pagination {
  margin-top: 16px;
}

.detail-progress {
  margin-top: 8px;
}
</style>
