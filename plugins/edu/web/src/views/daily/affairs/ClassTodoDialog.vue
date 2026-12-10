<script setup lang="ts">
import { ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { createTodo, todoAssignmentOptions } from "@/api/todo";
import { notifyTodosChanged } from "@/utils/todoRefresh";
import { logOptions, logStudents } from "@plugins/edu/web/src/api/eduClassLog";

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [] }>();
type Option = { value: string; label: string; org_id?: string };
const classes = ref<Option[]>([]),
  students = ref<Option[]>([]);
const users = ref<Option[]>([]),
  roles = ref<Option[]>([]);
const classId = ref(""),
  studentId = ref("");
const typeKey = ref("education.manual_monthly_interview");
const userIds = ref<string[]>([]),
  roleIds = ref<string[]>([]);
const notify = ref(true),
  saving = ref(false);
let roundKey = "";
const report = (error: unknown) =>
  ElMessage.error(getHttpErrorMessage(error, "待办操作失败"));
watch(visible, async (value) => {
  if (!value) return;
  roundKey = crypto.randomUUID();
  classId.value = studentId.value = "";
  userIds.value = [];
  roleIds.value = [];
  try {
    classes.value = (await logOptions()).data.classes;
  } catch (error) {
    report(error);
  }
});
let optionsSequence = 0;
async function loadUsers(keyword = "") {
  const org = classes.value.find((c) => c.value === classId.value)?.org_id;
  const sequence = ++optionsSequence;
  if (!org) return;
  try {
    const result = await todoAssignmentOptions(org, keyword);
    if (sequence !== optionsSequence) return;
    users.value = result.data.users;
    roles.value = result.data.roles;
  } catch (error) {
    report(error);
  }
}
watch(classId, async (id) => {
  studentId.value = "";
  userIds.value = [];
  roleIds.value = [];
  students.value = [];
  users.value = [];
  roles.value = [];
  if (!id) return;
  try {
    const result = await logStudents(
      id,
      new Date().toLocaleDateString("sv-SE"),
    );
    if (id === classId.value) students.value = result.data;
    await loadUsers();
  } catch (error) {
    report(error);
  }
});
async function submit() {
  if (saving.value || !studentId.value) return;
  saving.value = true;
  try {
    await createTodo({
      todo_type_key: typeKey.value,
      source_id: studentId.value,
      round_key: roundKey,
      user_ids: userIds.value,
      role_ids: roleIds.value,
      notify_assignees: notify.value,
    });
    notifyTodosChanged();
    ElMessage.success("待办已创建");
    visible.value = false;
    emit("created");
  } catch (error) {
    report(error);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="创建业务待办"
    width="520px"
    :close-on-click-modal="false"
  >
    <el-form label-width="90px">
      <el-form-item label="类型">
        <el-select v-model="typeKey">
          <el-option label="月度约谈" value="education.manual_monthly_interview" />
          <el-option label="月度家访" value="education.monthly_home_visit" />
        </el-select>
      </el-form-item>
      <el-form-item label="班级"
        ><el-select v-model="classId" filterable>
          <el-option
            v-for="c in classes"
            :key="c.value"
            :label="c.label"
            :value="c.value"
          /> </el-select
      ></el-form-item>
      <el-form-item label="学生" required
        ><el-select v-model="studentId" filterable>
          <el-option
            v-for="s in students"
            :key="s.value"
            :label="s.label"
            :value="s.value"
          /> </el-select
      ></el-form-item>
      <el-form-item label="指定人员"
        ><el-select
          v-model="userIds"
          multiple
          filterable
          remote
          :remote-method="loadUsers"
          clearable
        >
          <el-option
            v-for="u in users"
            :key="u.value"
            :label="u.label"
            :value="u.value"
          /> </el-select
      ></el-form-item>
      <el-form-item label="指定角色"
        ><el-select v-model="roleIds" multiple filterable clearable>
          <el-option
            v-for="r in roles"
            :key="r.value"
            :label="r.label"
            :value="r.value"
          /> </el-select
      ></el-form-item>
      <p>人员与角色合并分配。均留空时分配给本人，办理时仍须具备业务权限。</p>
      <el-checkbox v-model="notify">发送待办提醒</el-checkbox>
    </el-form>
    <template #footer
      ><el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="!studentId"
        @click="submit"
        >创建</el-button
      ></template
    >
  </el-dialog>
</template>
