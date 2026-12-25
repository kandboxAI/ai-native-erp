<script setup lang="ts">
import { useUserStoreHook } from "@/store/modules/user";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox, type FormInstance } from "element-plus";
import TaskDescriptionEditor from "./TaskDescriptionEditor.vue";
import { reportText as richTextText } from "./dailyReportContent";
import {
  useSampleApi,
  type ProjectTaskInput,
  type ProjectTaskOptions,
  type ProjectTaskRow,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{
  projectId?: string;
  taskId?: string;
  parentId?: string;
  requirement?: { id: string; updated_at: string };
}>();
const summaryTask = ref(false);
const emit = defineEmits<{
  saved: [row: ProjectTaskRow];
  cancel: [];
  busy: [value: boolean];
}>();
const { getTaskOptions, getProjectTask, saveProjectTask } = useSampleApi();
const loading = ref(false);
const saving = ref(false);
const ready = ref(false);
const errorMessage = ref("");
const formRef = ref<FormInstance>();
const projectId = ref("");
const options = ref<ProjectTaskOptions>({
  projects: [],
  assignees: [],
  tags: [],
  statuses: [],
  priorities: [],
});
const defaults = (): ProjectTaskInput => ({
  task_name: "",
  description: null,
  status_code: "todo",
  priority_code: "normal",
  assignee_employee_id: null,
  participant_employee_ids: [],
  planned_start_at: null,
  planned_end_at: null,
  estimated_hours: 0,
  actual_hours: 0,
  progress_rate: 0,
  tags: [],
});
const form = reactive<ProjectTaskInput>(defaults());
const selectedProject = computed(() =>
  options.value.projects.find((item) => item.id === projectId.value),
);
const user = useUserStoreHook();
const roster = computed(() =>
  options.value.assignees.filter(
    (item) => item.org_id === selectedProject.value?.org_id &&
      (user.permissions.includes("mini:access") || selectedProject.value?.member_employee_ids?.includes(item.id)),
  ),
);
const assignees = computed(() => {
  const members = new Set(selectedProject.value?.member_employee_ids ?? []);
  return roster.value.filter((item) => members.has(item.id));
});
const missingParticipants = computed(() =>
  form.participant_employee_ids.filter(
    (identity) => !roster.value.some((item) => item.id === identity),
  ),
);
const initialState = ref("");
const snapshot = () => JSON.stringify({ project_id: projectId.value, ...form });
const dirty = computed(() => ready.value && snapshot() !== initialState.value);
let requestId = 0;
onBeforeUnmount(() => {
  ++requestId;
});
watch(saving, (value) => emit("busy", value), { flush: "sync" });

async function load() {
  const request = ++requestId;
  const identity = props.taskId;
  const parent = props.projectId || "";
  ready.value = false;
  loading.value = true;
  errorMessage.value = "";
  try {
    if (identity && !parent)
      throw new Error("任务地址不完整，请从任务列表重新进入");
    const [choices, detail] = await Promise.all([
      getTaskOptions(),
      identity ? getProjectTask(parent, identity) : Promise.resolve(null),
    ]);
    if (request !== requestId) return;
    if (choices.code !== 0) throw new Error(choices.message);
    if (detail && detail.code !== 0) throw new Error(detail.message);
    options.value = { ...choices.data, projects: choices.data.projects.filter(item => item.can_manage) };
    summaryTask.value = !!detail?.data.has_children;
    Object.assign(form, defaults());
    projectId.value = parent;
    if (detail) {
      const row = detail.data;
      Object.assign(form, {
        task_name: row.task_name,
        description: row.description,
        status_code: row.status_code,
        priority_code: row.priority_code,
        assignee_employee_id: row.assignee_employee_id,
        participant_employee_ids: [...(row.participant_employee_ids || [])],
        planned_start_at: row.planned_start_at,
        planned_end_at: row.planned_end_at,
        estimated_hours: row.estimated_hours,
        actual_hours: row.actual_hours,
        progress_rate: row.progress_rate ?? 0,
        tags: [...row.tags],
      });
    }
    if (projectId.value && !selectedProject.value)
      throw new Error("项目不存在或不在当前授权范围内");
    initialState.value = snapshot();
    ready.value = true;
    formRef.value?.clearValidate();
  } catch (error) {
    if (request !== requestId) return;
    errorMessage.value =
      error instanceof Error ? error.message : "任务加载失败，请重试";
  } finally {
    if (request === requestId) loading.value = false;
  }
}
watch(() => [props.projectId, props.taskId], load, { immediate: true });
function changeProject() {
  form.assignee_employee_id = null;
  form.participant_employee_ids = [];
}
async function canClose() {
  if (saving.value) return false;
  if (!dirty.value) return true;
  try {
    await ElMessageBox.confirm("任务尚未保存，确认关闭？", "关闭确认", {
      type: "warning",
      confirmButtonText: "关闭",
      cancelButtonText: "继续编辑",
    });
    return true;
  } catch {
    return false;
  }
}
defineExpose({ canClose });
async function save() {
  if (saving.value || !ready.value) return;
  saving.value = true;
  try {
    if (!selectedProject.value) {
      ElMessage.warning("请选择所属项目");
      return;
    }
    if (!(await formRef.value?.validate().catch(() => false))) return;
    const description = richTextText(form.description)
      ? form.description?.trim() || null
      : null;
    if ((description?.length || 0) > 10000) {
      ElMessage.warning(
        "任务说明内容过长（含排版格式最多 10000 字符），请精简后保存",
      );
      return;
    }
    if (
      form.planned_start_at &&
      form.planned_end_at &&
      new Date(form.planned_end_at) < new Date(form.planned_start_at)
    ) {
      ElMessage.warning("计划完成时间不能早于计划开始时间");
      return;
    }
    const tags = [...new Set(form.tags.map((tag) => tag.trim()))];
    if (tags.some((tag) => !tag || tag.length > 32)) {
      ElMessage.warning("每个标签请填写 1～32 个字符");
      return;
    }
    const response = await saveProjectTask(
      projectId.value,
      {
        ...form,
        tags,
        task_name: form.task_name.trim(),
        description,
        assignee_employee_id: form.assignee_employee_id || null,
        participant_employee_ids: [...form.participant_employee_ids],
        planned_start_at: form.planned_start_at || null,
        planned_end_at: form.planned_end_at || null,
        estimated_hours: form.estimated_hours ?? 0,
        actual_hours: form.actual_hours ?? 0,
        progress_rate: form.status_code === "done" ? 100 : ["in_progress", "blocked"].includes(form.status_code) ? (form.progress_rate === 100 ? 0 : form.progress_rate || 0) : 0,
      },
      props.taskId,
      props.parentId,
      props.requirement,
    );
    if (response.code !== 0) throw new Error(response.message);
    initialState.value = snapshot();
    ElMessage.success("任务已保存");
    emit("saved", response.data);
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "任务保存失败，请重试",
    );
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section v-loading="loading" class="task-editor">
    <el-alert
      v-if="errorMessage"
      :title="errorMessage"
      type="error"
      :closable="false"
      show-icon
    />
    <div v-if="errorMessage" class="erp-form-actions">
      <div class="erp-form-actions__primary">
        <el-button @click="emit('cancel')">关闭</el-button
        ><el-button type="primary" @click="load">重新加载</el-button>
      </div>
    </div>
    <template v-if="ready">
      <el-form
        ref="formRef"
        :model="form"
        label-width="100px"
        :disabled="saving"
        class="task-form"
      >
        <el-form-item label="所属项目" required
          ><el-select
            v-model="projectId"
            filterable
            :disabled="!!props.taskId || !!props.parentId || !!props.requirement"
            placeholder="选择任务所属项目"
            @change="changeProject"
            ><el-option
              v-for="item in options.projects"
              :key="item.id"
              :label="`${item.project_name} · ${item.org_name}`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item
          label="任务名称"
          prop="task_name"
          :rules="[
            {
              required: true,
              whitespace: true,
              message: '请填写任务名称',
              trigger: 'blur',
            },
          ]"
          ><el-input
            v-model="form.task_name"
            maxlength="200"
            show-word-limit
            placeholder="例如：完成需求评审"
        /></el-form-item>
        <el-form-item label="任务说明"
          ><TaskDescriptionEditor v-model="form.description" :disabled="saving"
        /></el-form-item>
        <div class="task-form-grid">
          <el-form-item :label="summaryTask ? '原状态（进度按下级汇总）' : '状态'"
            ><el-select v-model="form.status_code" :disabled="summaryTask"
              ><el-option
                v-for="item in options.statuses"
                :key="item.value"
                :label="item.label"
                :value="item.value" /></el-select
          ></el-form-item>
          <el-form-item label="优先级"
            ><el-select v-model="form.priority_code"
              ><el-option
                v-for="item in options.priorities"
                :key="item.value"
                :label="item.label"
                :value="item.value" /></el-select
          ></el-form-item>
        </div>
        <el-form-item label="负责人"
          ><el-select
            v-model="form.assignee_employee_id"
            clearable
            filterable
            :disabled="!projectId"
            placeholder="选择该项目的成员"
            ><el-option
              v-for="item in assignees"
              :key="item.id"
              :label="`${item.full_name} · ${item.employee_no}${item.employment_status_code === 'active' ? '' : '（离职）'}`"
              :value="item.id"
              :disabled="item.employment_status_code !== 'active'" /><el-option
              v-if="
                form.assignee_employee_id &&
                !assignees.some((item) => item.id === form.assignee_employee_id)
              "
              :value="form.assignee_employee_id"
              :label="
                roster.some((item) => item.id === form.assignee_employee_id)
                  ? '不是项目成员（可重新分配）'
                  : '人员已移除（可重新分配）'
              "
              disabled
          /></el-select>
          <div class="field-hint">
            只能选择该项目的成员，且须为项目所属组织的在职人员。
          </div></el-form-item
        >
        <el-form-item label="参与者"
          ><el-select
            v-model="form.participant_employee_ids"
            multiple
            clearable
            filterable
            :multiple-limit="100"
            :disabled="!projectId"
            placeholder="选择参与人员，可多选"
            ><el-option
              v-for="item in roster"
              :key="item.id"
              :label="`${item.full_name} · ${item.employee_no}${item.employment_status_code === 'active' ? '' : '（离职）'}`"
              :value="item.id"
              :disabled="
                item.employment_status_code !== 'active' &&
                !form.participant_employee_ids.includes(item.id)
              " /><el-option
              v-for="identity in missingParticipants"
              :key="identity"
              :value="identity"
              label="人员已移除（可移除参与关系）" /></el-select
        ></el-form-item>
        <el-form-item label="标签"
          ><el-select
            v-model="form.tags"
            multiple
            filterable
            allow-create
            default-first-option
            :multiple-limit="20"
            placeholder="选择或输入标签后按回车，最多 20 个"
            ><el-option
              v-for="tag in options.tags"
              :key="tag"
              :label="tag"
              :value="tag" /></el-select
        ></el-form-item>
        <div class="task-form-grid">
          <el-form-item label="计划开始"
            ><el-date-picker
              v-model="form.planned_start_at"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ssZ"
              placeholder="选择计划开始时间"
          /></el-form-item>
          <el-form-item label="计划完成"
            ><el-date-picker
              v-model="form.planned_end_at"
              type="datetime"
              value-format="YYYY-MM-DDTHH:mm:ssZ"
              placeholder="选择计划完成时间"
          /></el-form-item>
          <el-form-item v-if="!summaryTask" label="执行进度（%）">
            <el-input-number :model-value="form.status_code === 'done' ? 100 : ['todo','cancelled'].includes(form.status_code) ? 0 : form.progress_rate === 100 ? 0 : form.progress_rate"
              :disabled="!['in_progress','blocked'].includes(form.status_code)" :min="0"
              :max="form.status_code === 'done' ? 100 : 99" :precision="0" controls-position="right"
              @update:model-value="form.progress_rate = $event" />
          </el-form-item>
          <el-form-item :label="summaryTask ? '原预计工时（不计入汇总）' : '预计工时'"
            ><el-input-number
              :disabled="summaryTask"
              v-model="form.estimated_hours"
              :min="0"
              :max="99999999.99"
              :precision="2"
              :step="0.5"
              controls-position="right"
          /></el-form-item>
          <el-form-item :label="summaryTask ? '原实际工时（不计入汇总）' : '实际工时'"
            ><el-input-number
              :disabled="summaryTask"
              v-model="form.actual_hours"
              :min="0"
              :max="99999999.99"
              :precision="2"
              :step="0.5"
              controls-position="right"
          /></el-form-item>
        </div>
      </el-form>
      <div class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <el-button :disabled="saving" @click="emit('cancel')">取消</el-button
          ><el-button type="primary" :loading="saving" @click="save"
            >保存</el-button
          >
        </div>
      </div>
    </template>
  </section>
</template>
<style scoped>
.task-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 20px;
}
.task-form :deep(.el-select),
.task-form :deep(.el-date-editor),
.task-form :deep(.el-input-number) {
  width: 100%;
}
.field-hint {
  margin-top: 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;
}
@media (max-width: 800px) {
  .task-form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
