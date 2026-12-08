<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { emitter } from "@/utils/mitt";
import WorkflowApprovalProgress from "@/components/workflow/WorkflowApprovalProgress.vue";
import WorkflowStarterSelector from "@/components/WorkflowStarterSelector/index.vue";
import {
  processStudentExit,
  updateStudentExit
} from "@plugins/edu/web/src/api/education";

const props = defineProps<{ record: Record<string, any>; studentId: string }>();
const emit = defineEmits<{ (event: "changed"): void }>();
const router = useRouter();
const busy = ref(false);
const editing = ref(false);
const form = reactive<Record<string, any>>({});
const starter = ref<InstanceType<typeof WorkflowStarterSelector>>();
const statusLabels: Record<string, string> = {
  running: "审批中",
  completed: "审批通过，待办结",
  rejected: "已驳回",
  cancelled: "已撤回"
};

function edit() {
  Object.assign(form, props.record);
  editing.value = true;
}
async function save() {
  if (
    !form.date_of_leaving ||
    !form.leaving_type ||
    !form.reason_for_leaving?.trim()
  ) {
    message("请填写离校日期、类型和原因", { type: "warning" });
    return;
  }
  busy.value = true;
  try {
    await updateStudentExit(props.record.id, {
      student_id: props.studentId,
      date_of_leaving: form.date_of_leaving,
      leaving_type: form.leaving_type,
      reason_for_leaving: form.reason_for_leaving.trim(),
      destination: form.destination || null,
      leaving_certificate_number: form.leaving_certificate_number || null
    });
    editing.value = false;
    message("已保存，请在审批进度中重新提交", { type: "success" });
    emit("changed");
  } catch (error) {
    message(getHttpErrorMessage(error, "保存失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
async function act(event: "prepare" | "complete" | "cancel") {
  if (busy.value) return;
  busy.value = true;
  try {
    await ElMessageBox.confirm(
      event === "complete"
        ? "审批已通过。完成离校将更新学籍和班级关系、停用学生账号，并为仍在住的学生自动办理退宿。确认继续？"
        : event === "prepare"
          ? "为本条历史离校申请发起学生离校审批？原科室记录不会代替新审批结果。"
          : "确认撤销本次离校申请及尚未完成的审批待办？",
      "学生离校", {
        confirmButtonClass:
          event === "complete"
            ? "app-button-success"
            : event === "prepare"
              ? ""
              : "app-button-warning"
      }
    );
    let choices;
    if (event === "prepare") {
      choices = await starter.value?.collect(props.record.org_id);
      if (choices == null) return;
    }
    await processStudentExit(
      props.record.id,
      event,
      choices ? { starter_choices: choices } : undefined
    );
    message("操作已完成", { type: "success" });
    emit("changed");
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      message(getHttpErrorMessage(error, "操作失败"), { type: "error" });
  } finally {
    busy.value = false;
  }
}
function changed(payload: { business_type?: string; business_id?: string }) {
  if (
    payload.business_type === "student_exit" &&
    payload.business_id === props.record.id
  )
    emit("changed");
}
onMounted(() => emitter.on("workflowBusinessChanged", changed));
onBeforeUnmount(() => emitter.off("workflowBusinessChanged", changed));
</script>

<template>
  <section class="exit-approval list-page" v-loading="busy">
    <header>
      <div>
        <span class="eyebrow">离校办理</span>
        <h3>学生离校审批</h3>
        <p>各负责人在对应业务模块处理后审批，离校流程只跟踪审批结果。</p>
      </div>
      <el-tag
        :type="
          record.approval_status_code === 'completed'
            ? 'success'
            : record.approval_status_code === 'rejected'
              ? 'danger'
              : 'info'
        "
        >{{
          record.status === "completed"
            ? "已完成离校"
            : record.status === "cancelled"
              ? "已撤销"
              : statusLabels[record.approval_status_code] || "尚未发起审批"
        }}</el-tag
      >
    </header>
    <div class="plan">
      <span
        >计划离校 <strong>{{ record.date_of_leaving }}</strong></span
      ><span
        >离校类型 <strong>{{ record.leaving_type }}</strong></span
      ><span
        >申请原因 <strong>{{ record.reason_for_leaving }}</strong></span
      >
    </div>
    <el-alert
      v-if="record.status === 'pending' && !record.wf_instance_id"
      title="这是尚未接入统一审批的历史离校单，请由原发起人发起审批。"
      type="warning"
      :closable="false"
      show-icon
    />
    <div class="actions">
      <el-button
        data-action="view"
        v-if="hasPerms('workflow_task:list')"
        @click="router.push('/system/workflow-task/index')"
        >前往审批中心</el-button
      >
      <el-button data-action="primary" @click="emit('changed')">刷新结果</el-button>
      <el-button
        data-action="primary"
        v-if="
          record.status === 'pending' &&
          !record.wf_instance_id &&
          hasPerms('student:update')
        "
        type="primary"
        @click="act('prepare')"
        >发起离校审批</el-button
      >
      <el-button data-list-action="edit" v-if="record.can_edit" @click="edit"
        >修改被驳回的申请</el-button
      >
      <el-button
        data-action="success"
        v-if="record.status === 'pending' && hasPerms('student:exit:complete')"
        type="primary"
        :disabled="record.approval_status_code !== 'completed'"
        @click="act('complete')"
        >完成离校</el-button
      >
      <el-button
        data-action="warning"
        v-if="record.status === 'pending' && hasPerms('student:update')"
        @click="act('cancel')"
        >撤销申请</el-button
      >
    </div>
    <WorkflowApprovalProgress
      v-if="record.wf_instance_id"
      :key="record.updated_at"
      business-type="student_exit"
      :business-id="record.id"
      :show-edit-button="record.can_edit"
      @edit="edit"
    />
    <el-collapse v-if="record.tasks?.length" class="legacy"
      ><el-collapse-item title="历史科室核查记录（不作为当前审批结果）"
        ><ReListTable
          list-compact
          list-key="StudentExitApproval-0"
          list-local
          :data="record.tasks"
          ><el-table-column
            prop="department_name"
            label="科室" /><el-table-column prop="status" label="结果"
            ><template #default="{ row }">{{
              { pending: "待核查", confirmed: "已确认", blocked: "未通过" }[
                row.status
              ] || row.status
            }}</template></el-table-column
          ><el-table-column prop="note" label="意见" /><el-table-column
            prop="confirmed_by_name"
            label="办理人" /></ReListTable></el-collapse-item
    ></el-collapse>
  </section>
  <WorkflowStarterSelector ref="starter" business-type="student_exit" />
  <el-dialog
    v-model="editing"
    title="修改离校申请"
    width="560px"
    append-to-body
  >
    <el-form label-position="top" :disabled="busy">
      <el-form-item label="离校日期" required
        ><el-date-picker
          v-model="form.date_of_leaving"
          value-format="YYYY-MM-DD"
          :disabled="!!record.flex_form?.registration_change_id"
      /></el-form-item>
      <el-form-item label="离校类型" required
        ><el-select
          v-model="form.leaving_type"
          :disabled="!!record.flex_form?.registration_change_id"
          ><el-option
            v-for="value in ['毕业', '退学', '转学']"
            :key="value"
            :label="value"
            :value="value" /></el-select
      ></el-form-item>
      <el-form-item label="离校原因" required
        ><el-input
          v-model="form.reason_for_leaving"
          type="textarea"
          :rows="3"
          maxlength="1000"
      /></el-form-item>
      <el-form-item label="去向"
        ><el-input v-model="form.destination" maxlength="255"
      /></el-form-item>
      <el-form-item label="离校证明编号"
        ><el-input v-model="form.leaving_certificate_number" maxlength="128"
      /></el-form-item> </el-form
    ><template #footer
      ><el-button data-action="neutral" @click="editing = false">取消</el-button
      ><el-button data-action="primary" type="primary" :loading="busy" @click="save"
        >保存修改</el-button
      ></template
    >
  </el-dialog>
</template>

<style scoped>
.exit-approval {
  padding: 24px;
  margin-bottom: 24px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
  background: var(--el-bg-color);
}
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
}
.eyebrow {
  color: var(--el-color-primary);
  font-size: 12px;
  font-weight: 600;
}
h3 {
  margin: 6px 0;
  font-size: 20px;
}
p {
  margin: 6px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.7;
}
.plan {
  display: flex;
  flex-wrap: wrap;
  gap: 16px 28px;
  margin: 20px 0;
  padding: 16px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.plan strong {
  margin-left: 8px;
  color: var(--el-text-color-primary);
  font-weight: 500;
  overflow-wrap: anywhere;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin: 20px 0;
}
.actions .el-button {
  margin-left: 0;
}
.legacy {
  margin-top: 24px;
}
@media (max-width: 640px) {
  .exit-approval {
    padding: 16px;
  }
}
</style>
