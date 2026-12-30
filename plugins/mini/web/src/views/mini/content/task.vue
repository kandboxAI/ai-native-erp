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
import ReListHeading from "@/components/ReListHeading/index";
import { useAiPageContext } from "@/composables/useAiPageContext";
import { useUserStoreHook } from "@/store/modules/user";
import BusinessTable from "../components/BusinessTable.vue";
import ProjectTaskEditor from "../components/ProjectTaskEditor.vue";
import ProjectTaskDetail from "../components/ProjectTaskDetail.vue";
import { projectLocation, projectSection, projectViews } from "../components/projectNavigation";
import ProjectTaskBoard from "../components/ProjectTaskBoard.vue";
import ProjectOverview from "../components/ProjectOverview.vue";
import ProjectMilestones from "../components/ProjectMilestones.vue";
import ProjectTaskOutline from "../components/ProjectTaskOutline.vue";
import ProjectGantt from "../components/ProjectGantt.vue";
import ProjectCalendar from "../components/ProjectCalendar.vue";
import ProjectEditor from "../components/ProjectEditor.vue";
import ProjectCollaboration from "../components/ProjectCollaboration.vue";
import ProjectProgress from "../components/ProjectProgress.vue";
import ProjectSpecification from "../components/ProjectSpecification.vue";
import TaskEditableCell from "../components/TaskEditableCell.vue";
import { reportText as richTextText } from "../components/dailyReportContent";
import {
  useSampleApi,
  type ProjectTaskPage,
  type ProjectTaskQuery,
  type ProjectTaskRow,
  type RequirementRow,
  type TaskNode,
  type ProjectTaskPatch,
} from "@plugins/mini/web/src/api/mini";

const route = useRoute();
const router = useRouter();
const user = useUserStoreHook();
const isAdmin = computed(() => user.permissions.includes("mini:access"));
function manages(projectId: string) {
  return data.value.projects.find(p => p.id === projectId)?.can_manage === true;
}
const canManage = computed(() => currentProject.value ? !!currentProject.value.can_manage : isAdmin.value);
const { listTasks, getProjectTask, deleteProjectTask, patchProjectTask } = useSampleApi();
const workView = ref<ProjectTaskQuery["work_view"]>("all");
const createVisible = ref(false);
const editVisible = ref(false);
const detailTask = ref<ProjectTaskRow>();
const detailDrawer = ref<InstanceType<typeof ProjectTaskDetail>>();
function editDetail() {
  if (detailTask.value) edit(detailTask.value);
  detailTask.value = undefined;
}
const createProjectId = ref("");
const parentTask = ref<TaskNode>();
const sourceRequirement = ref<RequirementRow>();
const outlineVersion = ref(0);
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
const board = ref(false);
const workspaceId = computed(() => {
  if (route.name === "MiniProjectSpace") return String(route.params.project_id);
  return route.name === "MiniTask" && typeof route.query.project_id === "string" &&
    projectViews.includes(String(route.query.view)) ? route.query.project_id : "";
});
const section = computed(() => projectSection(String(route.query.view)));
const overview = computed(() => !!workspaceId.value && route.query.view === "overview");
const wbs = computed(() => !!workspaceId.value && route.query.view === "wbs");
const gantt = computed(() => !!workspaceId.value && route.query.view === "gantt");
const calendar = computed(() => !!workspaceId.value && route.query.view === "calendar");
const milestones = computed(() => !!workspaceId.value && route.query.view === "milestones");
const specView = computed(() => !!workspaceId.value && ["materials", "requirements"].includes(String(route.query.view)));
const projectEditor = ref<InstanceType<typeof ProjectEditor>>();
const projectProgress = ref<InstanceType<typeof ProjectProgress>>();
const specification = ref<InstanceType<typeof ProjectSpecification>>();
function openView(view: string, status = "") {
  void router.push(projectLocation(router, workspaceId.value, view, {
    ...route.query, analysis: undefined, task_id: undefined, status: status || undefined,
  }));
}
function workspaceBusy() {
  return loading.value || !!savingRows.size;
}
function openSection(name: string | number) {
  if (workspaceBusy() || String(name) === section.value) return;
  openView(String(name));
}
function openDisplay(view: string) {
  if (workspaceBusy() || view === String(route.query.view)) return;
  openView(
    view,
    ["list", "board"].includes(view) && typeof route.query.status === "string"
      ? route.query.status
      : "",
  );
}
const appliedQuery = ref<ProjectTaskQuery>();
function switchView(value: boolean) {
  board.value = value;
  appliedQuery.value = undefined;
  page.value = 1;
  void load();
}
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
const currentProject = computed(() =>
  data.value.projects.find(item => item.id === appliedQuery.value?.project_id),
);
const pageTitle = computed(() =>
  workspaceId.value
    ? currentProject.value?.project_name || "项目空间"
    : "我的任务",
);
useAiPageContext({
  pageKey: () => detailTask.value ? "mini.task" : "mini.project.tasks",
  title: () => detailTask.value ? "任务详情" : currentProject.value ? "项目工作空间" : "任务管理",
  getContext() {
    const task = detailTask.value;
    const projectId = task?.project_id || currentProject.value?.id;
    return {
      data_source: appliedQuery.value && !failed.value ? "live" : "unknown",
      filters: {
        ...(projectId ? { project_id: projectId } : {}),
        ...(task ? { task_id: task.id } : { work_view_code: appliedQuery.value?.work_view || "all" }),
      },
    };
  },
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
    const query = {
      work_view: workView.value,
      page: page.value,
      page_size: overview.value ? 6 : board.value ? 100 : pageSize.value,
      keyword: keyword.value || undefined,
      project_id: filters.project_id || undefined,
      status_code: filters.status_code || undefined,
      priority_code: filters.priority_code || undefined,
      assignee_employee_id: filters.assignee_employee_id || undefined,
      tag: filters.tag || undefined,
    };
    const response = await listTasks(query);
    if (request !== requestId) return;
    if (response.code !== 0) throw new Error(response.message);
    data.value = response.data;
    appliedQuery.value = query;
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
    project_id: workspaceId.value,
    status_code: "",
    priority_code: "",
    assignee_employee_id: "",
    tag: "",
  });
}
watch(
  () => [
    route.name,
    workspaceId.value || route.query.project_id,
    route.query.view,
    route.query.status,
    route.params.project_id,
    route.params.task_id,
    route.query.task_id,
    route.query.work_view,
  ],
  async (_, previous) => {
    if (workspaceId.value) {
      const view = String(route.query.view);
      const target = projectLocation(router, workspaceId.value,
        projectViews.includes(view) ? view : "overview", route.query);
      if (target.name !== route.name || !projectViews.includes(view)) {
        await router.replace(target);
        return;
      }
    }
    createVisible.value = false;
    detailTask.value = undefined;
    editVisible.value = false;
    editingTask.value = null;
    const work = route.query.work_view;
    workView.value = workspaceId.value || route.name !== "MiniTask" ? "all"
      : work === "today" || work === "mine" || work === "all" ? work
      : route.query.project_id || route.query.task_id ? "all" : "mine";
    const keepFilters = workspaceId.value && ["list", "board"].includes(String(route.query.view)) &&
      !route.query.task_id && previous?.[1] === workspaceId.value &&
      ["list", "board"].includes(String(previous[2])) &&
      previous[3] === route.query.status;
    board.value = route.query.view === "board";
    page.value = 1;
    appliedQuery.value = undefined;
    if (keepFilters) {
      void load();
      return;
    }
    resetFilters();
    const value =
      route.name === "MiniTaskEdit"
        ? route.params.project_id
        : route.query.project_id;
    filters.project_id = workspaceId.value || (typeof value === "string" ? value : "");
    if (workspaceId.value && !overview.value && typeof route.query.status === "string") {
      filters.status_code = route.query.status;
    }
    keyword.value = "";
    const taskId = route.query.task_id;
    if ((workspaceId.value || route.name === "MiniTask") && taskId && filters.project_id) {
      const pending = load();
      const request = requestId;
      await pending;
      if (!active || request !== requestId || failed.value || !currentProject.value) return;
      const projectId = currentProject.value.id;
      if (typeof taskId !== "string" || !/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(taskId)) {
        ElMessage.error("任务编号无效");
        return;
      }
      try {
        const result = await getProjectTask(projectId, taskId);
        if (request !== requestId || detailTask.value || editVisible.value || createVisible.value) return;
        if (result.code !== 0) throw new Error(result.message);
        detailTask.value = result.data;
      } catch {
        if (request === requestId) ElMessage.error("任务不存在或无权查看");
      }
      return;
    }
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
  sourceRequirement.value = undefined;
  parentTask.value = undefined;
  createProjectId.value = filters.project_id;
  createVisible.value = true;
}
function createFromRequirement(row: RequirementRow) {
  create();
  sourceRequirement.value = row;
}
function createChild(row: TaskNode) {
  create();
  parentTask.value = row;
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
  outlineVersion.value++;
  createVisible.value = false;
  editVisible.value = false;
  editorBusy.value = false;
  if (!(await closeCompatibilityRoute())) await load();
}
async function canLeave() {
  if (editorBusy.value || savingRows.size) return false;
  if (detailDrawer.value) return detailDrawer.value.canClose();
  if (projectEditor.value && !(await projectEditor.value.canLeave())) return false;
  if (projectProgress.value && !(await projectProgress.value.canLeave())) return false;
  if (specification.value && !(await specification.value.canLeave())) return false;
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
  const source = multiple && isAdmin.value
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
    outlineVersion.value++;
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
  ...(!workspaceId.value ? [{
    prop: "project_name",
    label: "项目",
    slot: "projectLink",
    minWidth: 160,
    showOverflowTooltip: true,
  }] : []),
  { prop: "task_name", label: "任务", minWidth: 220, slot: "name" },
  { label: "状态", width: 130, slot: "status" },
  { label: "执行进度", width: 132, slot: "progress" },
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
  ...(canManage.value || data.value.items.some(row => manages(row.project_id))
    ? [{ label: "操作", width: 125, slot: "actions" }]
    : []),
]);
</script>

<template>
  <ReListPresentation
    :title="pageTitle"
    page-key="mini.project.tasks"
    :register-context="false"
  >
  <section class="sample-page list-page" :class="{ 'workspace-page': workspaceId }">
    <ReListHeading v-if="workspaceId" :title="pageTitle" />
    <el-alert
      v-if="failed"
      :title="workView === 'all' ? '任务加载失败，请点击重新加载' : '个人任务加载失败，请检查员工绑定，或切换到全部任务查看授权范围内的任务'"
      type="error"
      :closable="false"
      class="mb-5"
    />
    <el-tabs
      v-if="workspaceId"
      class="list-tabs workspace-tabs"
      :class="{ 'is-busy': loading || !!savingRows.size }"
      :model-value="section"
      @tab-change="openSection"
    >
      <el-tab-pane label="概览" name="overview" />
      <el-tab-pane label="需求" name="requirements" />
      <el-tab-pane label="任务" name="list" />
      <el-tab-pane label="计划" name="gantt" />
      <el-tab-pane label="里程碑" name="milestones" />
      <el-tab-pane label="资料" name="materials" />
      <el-tab-pane label="AI 协作" name="collaboration" />
      <el-tab-pane v-if="canManage" label="项目设置" name="settings" />
    </el-tabs>
    <div v-if="workspaceId && ['settings', 'collaboration'].includes(section)" v-loading="loading" class="workspace-panel list-query-panel">
      <el-button v-if="failed" @click="load">重新加载</el-button>
      <template v-else-if="currentProject?.id === workspaceId">
        <ProjectCollaboration v-if="section === 'collaboration'" :key="workspaceId" :project="currentProject"
          :can-manage="canManage" @settings="openView('settings')" />
        <el-empty v-else-if="!canManage" description="当前没有项目管理权限" />
        <ProjectEditor v-else ref="projectEditor" :key="workspaceId" :project-id="workspaceId" :team-only="!isAdmin"
          @saved="ElMessage.success('项目设置已保存'); openView('overview')" @cancel="openView('overview')" />
      </template>
    </div>
    <div v-else-if="specView" v-loading="loading" class="workspace-panel list-query-panel">
      <el-button v-if="failed" @click="load">重新加载</el-button>
      <ProjectSpecification v-if="currentProject?.id === workspaceId && !failed" ref="specification"
        :key="workspaceId + route.query.view" :project-id="workspaceId" :version="outlineVersion"
        :materials-view="route.query.view === 'materials'" @detail="detailTask = $event"
        @create-task="createFromRequirement" @view="openView($event)" />
    </div>
    <div v-else-if="calendar" v-loading="loading" class="workspace-panel list-query-panel">
      <el-button v-if="failed" @click="load">重新加载</el-button>
      <ProjectCalendar v-if="currentProject?.id === workspaceId && !failed"
        :key="workspaceId" :project-id="workspaceId" :version="outlineVersion"
        :statuses="data.statuses" :assignees="assignees"
        :display-view="String(route.query.view)" :view-disabled="loading || !!savingRows.size"
        @detail="detailTask = $event" @edit="edit" @milestones="openView('milestones')"
        @view="openDisplay" />
    </div>
    <div v-else-if="gantt" v-loading="loading" class="workspace-panel list-query-panel">
      <el-button v-if="failed" @click="load">重新加载</el-button>
      <ProjectGantt v-if="currentProject?.id === workspaceId && !failed"
        :key="workspaceId" :project-id="workspaceId" :version="outlineVersion"
        :statuses="data.statuses" :display-view="String(route.query.view)"
        :view-disabled="loading || !!savingRows.size"
        @edit="edit" @detail="detailTask = $event"
        @milestones="openView('milestones')" @view="openDisplay" />
    </div>
    <div v-else-if="wbs" v-loading="loading" class="workspace-panel list-query-panel">
      <el-button v-if="failed" @click="load">重新加载</el-button>
      <ProjectTaskOutline v-if="currentProject?.id === workspaceId && !failed"
        :key="workspaceId" :project-id="workspaceId" :version="outlineVersion"
        :statuses="data.statuses" :assignees="data.assignees"
        :display-view="String(route.query.view)" :view-disabled="loading || !!savingRows.size"
        @create="create" @child="createChild" @edit="edit" @detail="detailTask = $event"
        @remove="remove" @view="openDisplay" />
    </div>
    <div v-else-if="milestones" v-loading="loading" class="workspace-panel list-query-panel">
      <el-button v-if="failed" @click="load">重新加载</el-button>
      <ProjectMilestones v-if="currentProject && !failed" :key="currentProject.id"
        :project-id="currentProject.id" :can-manage="canManage" :statuses="data.statuses" />
    </div>
    <div v-else-if="overview" v-loading="loading" class="workspace-panel project-overview">
      <ProjectOverview
        v-if="currentProject && !failed"
        :data="data"
        :project="currentProject"
        :key="currentProject.id"
        :focus-analysis="route.query.analysis === '1'"
        :statuses="statusOptions"
        @inspect="openView('list', $event)"
        @detail="detailTask = $event"
      >
        <template #analysis>
          <ProjectProgress ref="projectProgress" :current="currentProject" />
        </template>
      </ProjectOverview>
    </div>
    <BusinessTable
      v-else
      :key="workspaceId + ':' + (route.query.status || '')"
      :data="data.items"
      :columns="columns"
      :loading="loading"
      :title="workspaceId ? (board ? '任务看板' : '任务列表') : '我的任务'"
      :show-heading="!workspaceId"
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
      <template v-if="board" #board>
        <div class="board-actions">
          <span>拖动卡片或使用状态菜单更新任务</span>
        </div>
        <ProjectTaskBoard
          v-if="appliedQuery && !failed"
          :data="data"
          :query="appliedQuery"
          :statuses="statusOptions"
          :priorities="priorityOptions"
          :busy="loading || !!savingRows.size"
          :overdue="overdue"
          @detail="detailTask = $event"
          @move="(row, status) => saveField(row, 'status_code', status)"
        />
      </template>
      <template #buttons
        ><ActionButton
          v-if="canManage"
          intent="create"
          :disabled="loading || !!savingRows.size"
          @click="create"
          >新建任务</ActionButton
        ></template
      >
      <template v-if="workspaceId" #leading>
        <el-form-item label="视图：">
          <el-radio-group
            :model-value="String(route.query.view)"
            :disabled="loading || !!savingRows.size"
            aria-label="任务展示方式"
            @change="openDisplay(String($event))"
          >
            <el-radio-button value="list">列表</el-radio-button>
            <el-radio-button value="board">看板</el-radio-button>
            <el-radio-button value="wbs">分解树</el-radio-button>
          </el-radio-group>
        </el-form-item>
      </template>
      <template #filters>
        <el-form-item v-if="!workspaceId" label="视图：">
          <el-radio-group
            :model-value="board"
            :disabled="loading || !!savingRows.size"
            aria-label="任务视图"
            @change="switchView($event === true)"
          >
            <el-radio-button :value="false">列表</el-radio-button>
            <el-radio-button :value="true">看板</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="!workspaceId" label="范围：">
          <el-radio-group v-model="workView" :disabled="loading || !!savingRows.size"
            aria-label="工作范围" @change="search(keyword)">
            <el-radio-button value="mine">我的工作</el-radio-button>
            <el-radio-button value="today">今日待办</el-radio-button>
            <el-radio-button value="all">全部任务</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="!workspaceId" label="项目："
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
        <el-form-item label="状态："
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
        <el-form-item label="负责人："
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
        <el-form-item label="优先级："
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
        <el-form-item label="标签："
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
      <template #projectLink="{ row }">
        <el-button link type="primary" :disabled="loading || !!savingRows.size"
          @click="router.push(projectLocation(router, row.project_id, 'overview'))">
          {{ row.project_name }}
        </el-button>
      </template>
      <template #name="{ row }"
        ><div class="task-name">
          <el-button link type="primary" :disabled="loading || savingRows.has(row.id)"
            @click="detailTask = row">{{ row.task_name }}</el-button>
          <el-tag v-if="overdue(row)" type="danger" size="small"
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
      <template #progress="{ row }">
        <el-progress :percentage="row.progress_rate ?? 0" :stroke-width="6" />
      </template>
      <template #status="{ row }"
        ><TaskEditableCell
          :value="cellValue(row, 'status_code')"
          label="状态"
          kind="choice"
          :options="statusOptions"
          :disabled="loading || !row.can_update_status"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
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
          :disabled="!manages(row.project_id) || loading"
          :busy="savingRows.has(row.id)"
          @change="saveField(row, 'actual_hours', $event as number)"
          ><span class="task-hours-value">{{
            cellValue(row, "actual_hours").toLocaleString("zh-CN", {
              maximumFractionDigits: 2,
            })
          }}</span></TaskEditableCell
        ></template
      >
      <template #actions="{ row }">
        <template v-if="manages(row.project_id)"><el-button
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
          >删除</el-button></template></template
      >
    </BusinessTable>
    <el-dialog
      v-model="createVisible"
      :title="parentTask ? '新建下级任务 · ' + parentTask.number : '新建任务'"
      width="760px"
      align-center
      destroy-on-close
      :before-close="closeCreate"
      :close-on-click-modal="false"
      :close-on-press-escape="!editorBusy"
      :show-close="!editorBusy"
      class="task-create-dialog"
    >
      <p v-if="parentTask" class="mb-5">上级任务 · {{ parentTask.task_name }}。分解后仅统计最末级任务的进度和工时。</p>
      <p v-if="sourceRequirement" class="mb-5">保存后自动关联 · {{ sourceRequirement.requirement_no }} {{ sourceRequirement.title }}</p>
      <ProjectTaskEditor
        v-if="createVisible"
        :requirement="sourceRequirement"
        ref="createEditor"
        :parent-id="parentTask?.id"
        :project-id="createProjectId"
        @saved="saved"
        @cancel="closeCreate()"
        @busy="editorBusy = $event"
      />
    </el-dialog>
    <ProjectTaskDetail
      v-if="detailTask"
      ref="detailDrawer"
      :task="detailTask"
      :statuses="data.statuses"
      :can-manage="manages(detailTask.project_id)"
      :status="optionLabel(data.statuses, detailTask.status_code)"
      :priority="optionLabel(data.priorities, detailTask.priority_code)"
      @edit="editDetail"
      @close="detailTask = undefined"
    />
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
    <p v-if="!board && (!workspaceId || route.query.view === 'list')" class="task-hint">
      点击字段直接修改，确认后自动保存。工时为人工登记的累计小时。
    </p>
  </section>
  </ReListPresentation>
</template>

<style scoped>
.list-page :deep(.workspace-tabs.list-tabs > .el-tabs__header) {
  margin: 0 !important;
  border-bottom: 0 !important;
  border-radius: 8px 8px 0 0 !important;
}
.workspace-tabs :deep(.el-tabs__content) {
  display: none;
}
.workspace-tabs.is-busy {
  pointer-events: none;
}
.workspace-tabs + .workspace-panel,
.workspace-tabs + .business-table :deep(.list-query-panel) {
  border-top: 0;
  border-radius: 0 0 8px 8px;
}
.workspace-panel {
  min-width: 0;
  margin-bottom: 20px;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-top: 0;
  border-radius: 0 0 8px 8px;
}
.workspace-panel :deep(.list-filters) {
  margin: 0 !important;
  border: 0 !important;
  border-bottom: 1px solid var(--el-border-color-lighter) !important;
  border-radius: 0 !important;
}
.workspace-panel :deep(.list-card-toolbar) {
  padding: 12px 20px;
}
.workspace-panel :deep(.el-table),
.workspace-panel :deep(.erp-list-pagination),
.workspace-panel :deep(.gantt),
.workspace-panel :deep(.calendar),
.workspace-panel :deep(.milestones) {
  padding: 0 20px 20px;
}
.workspace-panel :deep(.el-table) {
  padding-top: 0;
}
.board-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
}
.board-actions span {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  margin-right: auto;
}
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
.task-hint {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.project-overview {
  padding: 20px;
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
