<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import {
  onBeforeRouteLeave,
  onBeforeRouteUpdate,
  useRoute,
  useRouter,
} from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { useUserStoreHook } from "@/store/modules/user";
import BusinessTable from "../components/BusinessTable.vue";
import ProjectTaskEditor from "../components/ProjectTaskEditor.vue";
import TaskEditableCell from "../components/TaskEditableCell.vue";
import { reportText as richTextText } from "../components/dailyReportContent";
import {
  useSampleApi,
  type ProjectTaskPage,
  type ProjectTaskRow,
  type ProjectTaskPatch,
} from "@plugins/mini/web/src/api/mini";

const route = useRoute();
const router = useRouter();
const canManage = computed(() =>
  useUserStoreHook().permissions.includes("mini:access"),
);
const { listTasks, deleteProjectTask, patchProjectTask } = useSampleApi();
const createVisible = ref(false);
const editVisible = ref(false);
const createProjectId = ref("");
const editingTask = ref<{ id: string; project_id: string } | null>(null);
const createEditor = ref<InstanceType<typeof ProjectTaskEditor>>();
const editEditor = ref<InstanceType<typeof ProjectTaskEditor>>();
const editorBusy = ref(false);
const savingRows = reactive(new Set<string>());
const pendingChanges = reactive<Record<string, ProjectTaskPatch>>({});
let reloadAfterSave = false;
const loading = ref(false);
const deleting = ref(false);
const failed = ref(false);
const page = ref(1);
const pageSize = ref(20);
const keyword = ref("");
const filters = reactive({
  project_id: "",
  status_code: "",
  priority_code: "",
  assignee_employee_id: "",
  tag: "",
});
const data = ref<ProjectTaskPage>({
  items: [],
  total: 0,
  page: 1,
  page_size: 20,
  summary: { total: 0, done: 0, estimated_hours: 0, actual_hours: 0 },
  projects: [],
  assignees: [],
  tags: [],
  statuses: [],
  priorities: [],
});
const assignees = computed(() => {
  const project = data.value.projects.find(
    (item) => item.id === filters.project_id,
  );
  return project
    ? data.value.assignees.filter((item) => item.org_id === project.org_id)
    : data.value.assignees;
});
let requestId = 0;
let active = true;
onBeforeUnmount(() => {
  active = false;
  ++requestId;
});
async function load() {
  if (!active) return;
  const request = ++requestId;
  loading.value = true;
  failed.value = false;
  try {
    const response = await listTasks({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
      project_id: filters.project_id || undefined,
      status_code: filters.status_code || undefined,
      priority_code: filters.priority_code || undefined,
      assignee_employee_id: filters.assignee_employee_id || undefined,
      tag: filters.tag || undefined,
    });
    if (request !== requestId) return;
    if (response.code !== 0) throw new Error(response.message);
    data.value = response.data;
    if (page.value > 1 && !response.data.items.length) {
      page.value = Math.max(1, Math.ceil(response.data.total / pageSize.value));
      await load();
    }
  } catch (error) {
    if (request !== requestId) return;
    failed.value = true;
    data.value.items = [];
    ElMessage.error(
      error instanceof Error ? error.message : "任务加载失败，请重试",
    );
  } finally {
    if (request === requestId) loading.value = false;
  }
}
function search(value: string) {
  keyword.value = value;
  page.value = 1;
  void load();
}
function resetFilters() {
  Object.assign(filters, {
    project_id: "",
    status_code: "",
    priority_code: "",
    assignee_employee_id: "",
    tag: "",
  });
}
watch(
  () => [
    route.name,
    route.query.project_id,
    route.params.project_id,
    route.params.task_id,
  ],
  () => {
    createVisible.value = false;
    editVisible.value = false;
    editingTask.value = null;
    resetFilters();
    const value =
      route.name === "MiniTaskEdit"
        ? route.params.project_id
        : route.query.project_id;
    filters.project_id = typeof value === "string" ? value : "";
    page.value = 1;
    keyword.value = "";
    void load();
    if (route.name === "MiniTaskCreate") create();
    if (
      route.name === "MiniTaskEdit" &&
      typeof route.params.task_id === "string"
    ) {
      edit({ id: route.params.task_id, project_id: filters.project_id });
    }
  },
  { immediate: true },
);
function create() {
  createProjectId.value = filters.project_id;
  createVisible.value = true;
}
function edit(row: { id: string; project_id: string }) {
  if (savingRows.has(row.id)) return;
  editingTask.value = { id: row.id, project_id: row.project_id };
  editVisible.value = true;
}
async function closeCompatibilityRoute() {
  if (!["MiniTaskCreate", "MiniTaskEdit"].includes(String(route.name)))
    return false;
  await router.replace({
    name: "MiniTask",
    query: filters.project_id ? { project_id: filters.project_id } : {},
  });
  return true;
}
async function closeCreate(done?: () => void) {
  if (
    editorBusy.value ||
    (createEditor.value && !(await createEditor.value.canClose()))
  )
    return;
  createVisible.value = false;
  done?.();
  await closeCompatibilityRoute();
}
async function closeEdit(done?: () => void) {
  if (
    editorBusy.value ||
    (editEditor.value && !(await editEditor.value.canClose()))
  )
    return;
  editVisible.value = false;
  done?.();
  await closeCompatibilityRoute();
}
async function saved() {
  createVisible.value = false;
  editVisible.value = false;
  editorBusy.value = false;
  if (!(await closeCompatibilityRoute())) await load();
}
async function canLeave() {
  if (editorBusy.value || savingRows.size) return false;
  if (createVisible.value && createEditor.value)
    return createEditor.value.canClose();
  if (editVisible.value && editEditor.value) return editEditor.value.canClose();
  return true;
}
onBeforeRouteLeave(canLeave);
onBeforeRouteUpdate(canLeave);

type EditableField = keyof ProjectTaskPatch;
function cellValue<K extends EditableField>(
  row: ProjectTaskRow,
  field: K,
): ProjectTaskRow[K] {
  const pending = pendingChanges[row.id];
  return pending && Object.hasOwn(pending, field)
    ? (pending[field] as ProjectTaskRow[K])
    : row[field];
}
function rowPeople(row: ProjectTaskRow) {
  return data.value.assignees.filter((item) => item.org_id === row.org_id);
}
function rosterName(row: ProjectTaskRow, identity: string) {
  return (
    rowPeople(row).find((item) => item.id === identity)?.full_name ||
    "人员已移除"
  );
}
function peopleOptions(row: ProjectTaskRow, multiple = false) {
  const roster = rowPeople(row);
  const members = new Set(
    data.value.projects.find((item) => item.id === row.project_id)
      ?.member_employee_ids ?? [],
  );
  const source = multiple
    ? roster
    : roster.filter((item) => members.has(item.id));
  const result = source.map((item) => ({
    value: item.id,
    label: item.full_name,
    detail: `${item.employee_no}${item.employment_status_code === "active" ? "" : " · 离职"}`,
    disabled: item.employment_status_code !== "active",
  }));
  const identities = multiple
    ? cellValue(row, "participant_employee_ids")
    : ([cellValue(row, "assignee_employee_id")].filter(Boolean) as string[]);
  for (const identity of identities) {
    if (!result.some((item) => item.value === identity)) {
      const known = roster.find((item) => item.id === identity);
      result.push({
        value: identity,
        label: known && !multiple ? `${known.full_name}（不是项目成员）` : "人员已移除",
        detail: "",
        disabled: true,
      });
    }
  }
  return result;
}
function optionLabel(
  options: Array<{ value: string; label: string }>,
  value: string,
) {
  return options.find((item) => item.value === value)?.label || value;
}
function statusColor(value: string) {
  return (
    {
      todo: "var(--el-color-primary)",
      in_progress: "var(--el-color-success)",
      blocked: "var(--el-color-danger)",
      done: "var(--el-text-color-placeholder)",
      cancelled: "var(--el-text-color-disabled)",
    }[value] || "var(--el-color-primary)"
  );
}
function priorityColor(value: string) {
  return (
    {
      low: "var(--el-text-color-placeholder)",
      normal: "var(--el-color-primary)",
      high: "var(--el-color-warning)",
      urgent: "var(--el-color-danger)",
    }[value] || "var(--el-text-color-placeholder)"
  );
}
const statusOptions = computed(() =>
  data.value.statuses.map((item) => ({
    ...item,
    color: statusColor(item.value),
  })),
);
const priorityOptions = computed(() =>
  data.value.priorities.map((item) => ({
    ...item,
    color: priorityColor(item.value),
  })),
);
function plannedTime(value: string | null) {
  return value
    ? new Date(value).toLocaleString("zh-CN", {
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      })
    : "—";
}
function participantNames(row: ProjectTaskRow) {
  return cellValue(row, "participant_employee_ids")
    .map((identity) => rosterName(row, identity))
    .join("、");
}
async function saveField<K extends EditableField>(
  row: ProjectTaskRow,
  field: K,
  value: ProjectTaskRow[K],
) {
  if (savingRows.has(row.id) || loading.value) return;
  const changes = { [field]: value } as ProjectTaskPatch;
  pendingChanges[row.id] = changes;
  savingRows.add(row.id);
  try {
    const response = await patchProjectTask(row.project_id, row.id, changes);
    if (response.code !== 0) throw new Error(response.message);
    const { project_name, org_name } = row;
    Object.assign(row, response.data, { project_name, org_name });
    reloadAfterSave = true;
    ElMessage.success("已保存");
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "保存失败，已恢复原值，请重试",
    );
  } finally {
    delete pendingChanges[row.id];
    savingRows.delete(row.id);
    if (!savingRows.size && reloadAfterSave) {
      reloadAfterSave = false;
      await load();
    }
  }
}
async function remove(row: ProjectTaskRow) {
  if (deleting.value || savingRows.has(row.id)) return;
  deleting.value = true;
  try {
    try {
      await ElMessageBox.confirm(
        `确认删除任务“${row.task_name}”？`,
        "删除任务",
        { type: "warning" },
      );
    } catch {
      return;
    }
    const response = await deleteProjectTask(row.project_id, row.id);
    if (response.code !== 0) throw new Error(response.message);
    ElMessage.success("任务已删除");
    await load();
  } catch (error) {
    ElMessage.error(
      error instanceof Error ? error.message : "任务删除失败，请重试",
    );
  } finally {
    deleting.value = false;
  }
}
function time(value: string | null) {
  return value
    ? new Date(value).toLocaleString("zh-CN", { hour12: false })
    : "—";
}
function overdue(row: ProjectTaskRow) {
  return (
    row.planned_end_at &&
    !["done", "cancelled"].includes(row.status_code) &&
    new Date(row.planned_end_at).getTime() < Date.now()
  );
}
const columns = computed<TableColumnList>(() => [
  { prop: "org_name", minWidth: 140 },
  {
    prop: "project_name",
    label: "项目",
    minWidth: 160,
    showOverflowTooltip: true,
  },
  { prop: "task_name", label: "任务", minWidth: 220, slot: "name" },
  { label: "状态", width: 130, slot: "status" },
  {
    label: "负责人",
    minWidth: 160,
    slot: "assignee",
  },
  { label: "参与者", minWidth: 180, slot: "participants" },
  { label: "优先级", width: 110, slot: "priority" },
  { label: "标签", minWidth: 190, slot: "tags" },
  {
    label: "计划开始",
    minWidth: 190,
    slot: "plannedStart",
  },
  {
    label: "计划完成",
    minWidth: 190,
    slot: "plannedEnd",
  },
  { label: "预计工时(h)", width: 130, slot: "estimatedHours" },
  { label: "实际工时(h)", width: 130, slot: "actualHours" },
  {
    label: "实际完成",
    minWidth: 185,
    formatter: (row) => time(row.completed_at),
  },
  ...(canManage.value
    ? [{ label: "操作", width: 125, slot: "actions" }]
    : []),
]);
</script>

<template>
  <section class="sample-page">
    <el-row :gutter="16" class="cash-summary">
      <el-col :xs="24" :sm="8"
        ><el-card shadow="never"
          ><span>已完成 / 全部任务</span>
          <h2>{{ data.summary.done }} / {{ data.summary.total }}</h2></el-card
        ></el-col
      >
      <el-col :xs="24" :sm="8"
        ><el-card shadow="never"
          ><span>预计总工时</span>
          <h2>
            {{ data.summary.estimated_hours }} <small>小时</small>
          </h2></el-card
        ></el-col
      >
      <el-col :xs="24" :sm="8"
        ><el-card shadow="never"
          ><span>实际总工时</span>
          <h2>{{ data.summary.actual_hours }} <small>小时</small></h2></el-card
        ></el-col
      >
    </el-row>
    <el-alert
      v-if="failed"
      title="任务加载失败，请点击刷新重试"
      type="error"
      :closable="false"
      class="mb-5"
    />
    <BusinessTable
      :data="data.items"
      :columns="columns"
      :loading="loading"
      title="任务管理"
      :organization-filter-visible="false"
      pagination-mode="server"
      :page="page"
      :page-size="pageSize"
      :total="data.total"
      @search="search"
      @reset="resetFilters"
      @refresh="load"
      @update:page="
        page = $event;
        load();
      "
      @update:page-size="
        pageSize = $event;
        page = 1;
        load();
      "
    >
      <template #buttons
        ><ActionButton
          v-if="canManage"
          intent="create"
          :disabled="loading || !!savingRows.size"
          @click="create"
          >新建任务</ActionButton
        ></template
      >
      <template #filters>
        <el-form-item label="项目"
          ><el-select
            v-model="filters.project_id"
            clearable
            filterable
            :placeholder="canManage ? '全部项目' : '我参与的项目'"
            class="filter-control"
            @change="filters.assignee_employee_id = ''"
            ><el-option
              v-for="item in data.projects"
              :key="item.id"
              :label="`${item.project_name} · ${item.org_name}`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="状态"
          ><el-select
            v-model="filters.status_code"
            clearable
            placeholder="全部状态"
            class="filter-control"
            ><el-option
              v-for="item in data.statuses"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="负责人"
          ><el-select
            v-model="filters.assignee_employee_id"
            clearable
            filterable
            placeholder="全部负责人"
            class="filter-control"
            ><el-option
              v-for="item in assignees"
              :key="item.id"
              :label="`${item.full_name} · ${item.employee_no} · ${item.org_name}`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="优先级"
          ><el-select
            v-model="filters.priority_code"
            clearable
            placeholder="全部优先级"
            class="filter-control"
            ><el-option
              v-for="item in data.priorities"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="标签"
          ><el-select
            v-model="filters.tag"
            clearable
            filterable
            placeholder="全部标签"
            class="filter-control"
            ><el-option
              v-for="tag in data.tags"
              :key="tag"
              :label="tag"
              :value="tag" /></el-select
        ></el-form-item>
      </template>
      <template #name="{ row }"
        ><div class="task-name">
          {{ row.task_name
          }}<el-tag v-if="overdue(row)" type="danger" size="small"
            >已逾期</el-tag
          >
        </div>
        <p
          v-if="row.description"
          class="task-description"
          :title="richTextText(row.description)"
        >
          {{ richTextText(row.description) }}
        </p></template
      >
      <template #status="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'status_code')"
          label="状态"
          kind="choice"
          :options="statusOptions"
          :disabled="loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'status_code', $event as string)"
          ><span
            class="task-status-pill"
            :class="`task-status-${cellValue(row, 'status_code')}`"
            >{{
              optionLabel(data.statuses, cellValue(row, "status_code"))
            }}</span
          ></TaskEditableCell
        ></template
      >
      <template #assignee="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'assignee_employee_id')"
          label="负责人"
          kind="person"
          :options="peopleOptions(row)"
          clearable
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="
            saveField(row, 'assignee_employee_id', $event as string | null)
          "
          ><span
            v-if="cellValue(row, 'assignee_employee_id')"
            class="task-person"
            ><span class="task-person-avatar" aria-hidden="true">{{
              rosterName(row, cellValue(row, "assignee_employee_id")!).slice(-2)
            }}</span
            ><span class="task-cell-text">{{
              rosterName(row, cellValue(row, "assignee_employee_id")!)
            }}</span></span
          ><span v-else class="task-cell-empty">未分配</span></TaskEditableCell
        ></template
      >
      <template #participants="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'participant_employee_ids')"
          label="参与者"
          kind="people"
          :options="peopleOptions(row, true)"
          :limit="100"
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="
            saveField(row, 'participant_employee_ids', $event as string[])
          "
          ><span
            v-if="cellValue(row, 'participant_employee_ids').length"
            class="task-person"
            :title="participantNames(row)"
            ><span class="task-avatar-stack" aria-hidden="true"
              ><span
                v-for="identity in cellValue(
                  row,
                  'participant_employee_ids',
                ).slice(0, 2)"
                :key="identity"
                class="task-person-avatar"
                >{{ rosterName(row, identity).slice(-2) }}</span
              ></span
            ><span class="task-cell-text">{{
              participantNames(row)
            }}</span></span
          ><span v-else class="task-cell-empty">—</span></TaskEditableCell
        ></template
      >
      <template #priority="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'priority_code')"
          label="优先级"
          kind="choice"
          :options="priorityOptions"
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'priority_code', $event as string)"
          ><span class="task-priority"
            ><span
              class="task-priority-dot"
              :style="{
                backgroundColor: priorityColor(cellValue(row, 'priority_code')),
              }"
            />{{
              optionLabel(data.priorities, cellValue(row, "priority_code"))
            }}</span
          ></TaskEditableCell
        ></template
      >
      <template #tags="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'tags')"
          label="标签"
          kind="tags"
          :options="data.tags.map((tag) => ({ value: tag, label: tag }))"
          :limit="20"
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'tags', $event as string[])"
          ><span
            v-if="cellValue(row, 'tags').length"
            class="task-tags"
            :title="cellValue(row, 'tags').join('、')"
            ><el-tag
              v-for="tag in cellValue(row, 'tags').slice(0, 2)"
              :key="tag"
              size="small"
              effect="plain"
              >{{ tag }}</el-tag
            ><span
              v-if="cellValue(row, 'tags').length > 2"
              class="task-cell-empty"
              >+{{ cellValue(row, "tags").length - 2 }}</span
            ></span
          ><span v-else class="task-cell-empty">—</span></TaskEditableCell
        ></template
      >
      <template #plannedStart="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'planned_start_at')"
          label="计划开始时间"
          kind="datetime"
          clearable
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'planned_start_at', $event as string | null)"
          ><span
            :class="{ 'task-cell-empty': !cellValue(row, 'planned_start_at') }"
            >{{ plannedTime(cellValue(row, "planned_start_at")) }}</span
          ></TaskEditableCell
        ></template
      >
      <template #plannedEnd="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'planned_end_at')"
          label="计划完成时间"
          kind="datetime"
          clearable
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'planned_end_at', $event as string | null)"
          ><span
            :class="{ 'task-cell-empty': !cellValue(row, 'planned_end_at') }"
            >{{ plannedTime(cellValue(row, "planned_end_at")) }}</span
          ></TaskEditableCell
        ></template
      >
      <template #estimatedHours="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'estimated_hours')"
          label="预计工时"
          kind="hours"
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'estimated_hours', $event as number)"
          ><span class="task-hours-value">{{
            cellValue(row, "estimated_hours").toLocaleString("zh-CN", {
              maximumFractionDigits: 2,
            })
          }}</span></TaskEditableCell
        ></template
      >
      <template #actualHours="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'actual_hours')"
          label="实际工时"
          kind="hours"
          :disabled="!canManage || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'actual_hours', $event as number)"
          ><span class="task-hours-value">{{
            cellValue(row, "actual_hours").toLocaleString("zh-CN", {
              maximumFractionDigits: 2,
            })
          }}</span></TaskEditableCell
        ></template
      >
      <template #actions="{ row }"
        ><el-button
          link
          type="primary"
          :disabled="loading || savingRows.has(row.id)"
          @click="edit(row)"
          >编辑</el-button
        ><el-button
          link
          type="danger"
          :disabled="deleting || savingRows.has(row.id)"
          @click="remove(row)"
          >删除</el-button
        ></template
      >
    </BusinessTable>
    <el-dialog
      v-model="createVisible"
      title="新建任务"
      width="760px"
      align-center
      destroy-on-close
      :before-close="closeCreate"
      :close-on-click-modal="false"
      :close-on-press-escape="!editorBusy"
      :show-close="!editorBusy"
      class="task-create-dialog"
    >
      <ProjectTaskEditor
        v-if="createVisible"
        ref="createEditor"
        :project-id="createProjectId"
        @saved="saved"
        @cancel="closeCreate()"
        @busy="editorBusy = $event"
      />
    </el-dialog>
    <el-drawer
      v-model="editVisible"
      title="编辑任务"
      size="min(820px, 96vw)"
      destroy-on-close
      :before-close="closeEdit"
      :close-on-click-modal="false"
      :close-on-press-escape="!editorBusy"
      :show-close="!editorBusy"
    >
      <ProjectTaskEditor
        v-if="editVisible && editingTask"
        ref="editEditor"
        :project-id="editingTask.project_id"
        :task-id="editingTask.id"
        @saved="saved"
        @cancel="closeEdit()"
        @busy="editorBusy = $event"
      />
    </el-drawer>
    <p class="task-hint">
      点击字段直接修改，确认后自动保存。汇总为所选项目（未选时为全部授权项目）的有效任务，包含全部状态。工时为人工登记的累计小时，不自动计入工资和项目成本。
    </p>
  </section>
</template>

<style scoped>
.task-status-pill {
  display: inline-block;
  min-width: 76px;
  padding: 3px 10px;
  border-radius: 4px;
  color: var(--el-color-white);
  background: var(--el-color-primary);
  text-align: center;
  font-size: 12px;
}
.task-status-in_progress {
  background: var(--el-color-success);
}
.task-status-blocked {
  background: var(--el-color-danger);
}
.task-status-done,
.task-status-cancelled {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-dark);
}
.task-person,
.task-priority {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.task-cell-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-person-avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-8);
  font-size: 10px;
}
.task-avatar-stack {
  display: flex;
  flex-shrink: 0;
}
.task-avatar-stack .task-person-avatar + .task-person-avatar {
  margin-left: -8px;
  outline: 2px solid var(--el-bg-color);
}
.task-priority-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.task-cell-empty {
  color: var(--el-text-color-placeholder);
}
.task-hours-value {
  font-variant-numeric: tabular-nums;
}

:global(.task-create-dialog) {
  max-width: calc(100vw - 32px);
}
.cash-summary span,
.task-hint {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.cash-summary h2 {
  margin: 12px 0 0;
  font-size: 24px;
}
.cash-summary small {
  font-size: 13px;
  font-weight: 400;
}
.task-name,
.task-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.task-description {
  display: -webkit-box;
  overflow: hidden;
  margin: 5px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.task-hint {
  margin-top: 20px;
  line-height: 1.7;
}
</style>
