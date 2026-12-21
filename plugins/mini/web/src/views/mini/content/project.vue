<script setup lang="ts">
import ProjectCollaboration from "../components/ProjectCollaboration.vue";
import FlexFields from "../components/FlexFields.vue";
import OrganizationField from "../components/OrganizationField.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import BusinessTable from "../components/BusinessTable.vue";
import TaskDescriptionEditor from "../components/TaskDescriptionEditor.vue";
import ProjectSchedule from "../components/ProjectSchedule.vue";
import ProjectTemplates from "../components/ProjectTemplates.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { useRouter } from "vue-router";
import { projectLocation } from "../components/projectNavigation";
import { useUserStoreHook } from "@/store/modules/user";
import ActionButton from "@/components/ActionButton/index.vue";
import { onMounted, reactive, ref, computed, unref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  useSampleApi,
  type ProjectContract,
  type EmployeeOption,
  type FlexField,
  type ProjectRow,
  type TemplateSummary,
  projectPriorities,
  flexDisplay,
  deleteSampleRecord,
} from "@plugins/mini/web/src/api/mini";
const {
  createContract,
  createProjectCost,
  createReceipt,
  createReceiptPlan,
  getProject,
  getProjectProfile,
  listEmployees,
  listFlexFields,
  listProjects,
  projectProgress,
  saveProject,
  projectKnowledgeOptions,
  templates,
} = useSampleApi();
const flexFields = ref<FlexField[]>([]);
const deletingPlan = ref(false);
async function deletePlan(id: string) {
  if (deletingPlan.value) return;
  deletingPlan.value = true;
  try {
    try {
      await ElMessageBox.confirm(
        "确认删除这条回款计划？实际到账记录将保留。",
        "删除确认",
        { type: "warning" },
      );
    } catch {
      return;
    }
    const result = await deleteSampleRecord("receipt-plans", id);
    if (result.code !== 0) {
      ElMessage.error(result.message);
      return;
    }
    ElMessage.success("已删除");
    await refreshLedger();
  } catch {
    ElMessage.error("删除失败，请刷新核对后重试");
  } finally {
    deletingPlan.value = false;
  }
}

const statuses = [
  { value: "active", label: "进行中" },
  { value: "closed", label: "结项" },
  { value: "abandoned", label: "放弃" },
  { value: "voided", label: "废止" },
];
const rows = ref<ProjectRow[]>([]);
const collaboration = ref<ProjectRow>();
const templateManager = ref<InstanceType<typeof ProjectTemplates>>();
const templateRows = ref<TemplateSummary[]>([]);
const templateId = ref("");
const loadingTemplates = ref(false);
const choices = computed(() => templateRows.value.filter(t => t.org_id === form.org_id && t.is_active));
const chosen = computed(() => choices.value.find(t => t.id === templateId.value));
let catalogRequest = 0;
async function loadTemplates() {
  const token = ++catalogRequest;
  loadingTemplates.value = true;
  try {
    const result = await templates.list();
    if (token !== catalogRequest) return;
    if (result.code !== 0) throw new Error(result.message);
    templateRows.value = result.data;
  } catch (error) {
    if (token === catalogRequest) ElMessage.error(getHttpErrorMessage(error, "项目模板加载失败"));
  } finally {
    if (token === catalogRequest) loadingTemplates.value = false;
  }
}
const userStore = useUserStoreHook();
const canViewProjectFinance = computed(() =>
  userStore.permissions.includes("mini:project:finance:view"),
);
const canEditFinancial = ref(false);
const router = useRouter();
const projectView = ref("ledger");
const projectStatus = ref("");
const visibleProjects = computed(() => projectStatus.value
  ? rows.value.filter(row => row.status_code === projectStatus.value)
  : rows.value,
);
function openTasks(row: ProjectRow, view = "board") {
  void router.push(projectLocation(router, row.id, view));
}
const progressVisible = ref(false);
const progressLoading = ref(false);
const progressProjectId = ref("");
const progressQuestion = ref("请总结当前项目整体进展，并指出有卡点的任务。");
const progressText = ref("");
function openProgress(row: ProjectRow) {
  progressProjectId.value = row.id;
  progressQuestion.value = "请总结当前项目整体进展，并指出有卡点的任务。";
  progressText.value = "";
  progressVisible.value = true;
}
async function askProgress() {
  if (progressLoading.value || !progressProjectId.value) return;
  progressLoading.value = true;
  try {
    const response = await projectProgress(
      progressProjectId.value,
      progressQuestion.value.trim(),
    );
    if (response.code !== 0) {
      ElMessage.error(response.message);
      return;
    }
    progressText.value = response.data.summary_text;
  } catch {
    ElMessage.error("项目进展生成失败，请稍后重试");
  } finally {
    progressLoading.value = false;
  }
}
const visible = ref(false);
const ledger = ref(false);
const detail = ref<
  | (ProjectRow & {
      contracts: ProjectContract[];
      costs: Array<{
        id: string;
        cost_name: string;
        amount: number;
        occurred_on: string;
      }>;
    })
  | null
>(null);
const emptyPlan = {
  manager_employee_id: null as string | null,
  phase_name: null as string | null,
  priority_code: "normal",
  description: null as string | null,
  goal: null as string | null,
  planned_start_date: null as string | null,
  planned_end_date: null as string | null,
  actual_start_date: null as string | null,
  actual_end_date: null as string | null,
};
const dateFields = [
  { key: "planned_start_date", label: "计划开始" },
  { key: "planned_end_date", label: "计划结束" },
  { key: "actual_start_date", label: "实际开始" },
  { key: "actual_end_date", label: "实际完成" },
] as const;
const form = reactive({
  ...emptyPlan,
  org_id: "",
  id: "",
  project_name: "",
  customer_name: "",
  status_code: "active",
  pipeline_amount: 0,
  member_employee_ids: [] as string[],
  flex_form: {} as Record<string, string | number | boolean | null>,
});
const memberOptions = ref<EmployeeOption[]>([]);
const memberOptionsLoaded = ref(false);
const memberChoices = computed(() =>
  memberOptions.value.filter((item) => !form.org_id || item.org_id === form.org_id),
);
const managerChoices = computed(() =>
  memberChoices.value.filter(item => form.member_employee_ids.includes(item.id)),
);
function managerName(row: ProjectRow) {
  if (!row.manager_employee_id) return "";
  const index = row.member_employee_ids?.indexOf(row.manager_employee_id) ?? -1;
  return row.member_names?.[index] || "成员已移除";
}
function changeOrg(org: string) {
  if (form.org_id !== org) {
    templateId.value = "";
    form.org_id = org;
    form.member_employee_ids = [];
    form.manager_employee_id = null;
  }
}
const contract = reactive({
  org_id: "",
  contract_no: "",
  currency_code: "CNY",
  total_amount: 0,
});
const plan = reactive({
  org_id: "",
  contract_id: "",
  plan_month: new Date().toISOString().slice(0, 7),
  amount: 0,
});
const receipt = reactive({
  org_id: "",
  contract_id: "",
  received_on: new Date().toISOString().slice(0, 10),
  amount: 0,
  remark: "",
});
const cost = reactive({
  org_id: "",
  cost_name: "",
  amount: 0,
  occurred_on: new Date().toISOString().slice(0, 10),
});

function statusLabel(code: string) {
  return statuses.find((item) => item.value === code)?.label || code;
}
function priorityLabel(row: ProjectRow) {
  return (
    projectPriorities.find((item) => item.value === row.priority_code)?.label ||
    row.priority_code ||
    "—"
  );
}
function taskProgress(row: ProjectRow) {
  const total = row.task_count ?? 0;
  const done = row.completed_task_count ?? 0;
  if (!total) return "暂无任务";
  return `${done} / ${total} · ${Math.round((done * 100) / total)}%`;
}
function scheduleMark(row: ProjectRow) {
  const today = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(new Date());
  const end = row.planned_end_date;
  const start = row.planned_start_date;
  const reference =
    row.actual_end_date || (row.status_code === "active" ? today : null);
  const late =
    end && reference && reference > end
      ? (Date.parse(reference) - Date.parse(end)) / 86400000
      : 0;
  let elapsed: number | null = null;
  if (start && end && reference) {
    const days = (Date.parse(end) - Date.parse(start)) / 86400000 + 1;
    const used = (Date.parse(reference) - Date.parse(start)) / 86400000 + 1;
    elapsed = Math.min(100, Math.max(0, Math.round((used * 100) / days)));
  }
  return { late, elapsed };
}
function lateLabel(row: ProjectRow) {
  const late = scheduleMark(row).late;
  return late ? `延期 ${late} 天` : "—";
}
function elapsedLabel(row: ProjectRow) {
  const elapsed = scheduleMark(row).elapsed;
  return elapsed === null ? "—" : `${elapsed}%`;
}

async function load() {
  loading.value = true;
  try {
    const response = await listProjects();
    if (response.code !== 0) {
      ElMessage.error(response.message);
      return;
    }
    rows.value = response.data;
    const fieldRows = await listFlexFields("project");
    if (fieldRows.code === 0) flexFields.value = fieldRows.data;
  } finally {
    loading.value = false;
  }
}

const knowledgeLinked = ref(false);
const initialBase = ref<string | null>(null);
const selectedBase = ref<string | null>(null);
const reviewExempt = ref(true);
const baseOptions = ref<Array<{ id: string; name: string; is_review_exempt: boolean }>>([]);
const managerOrg = ref<string | null>(null);
const loadingBases = ref(false);
const saving = ref(false);
const canBind = computed(() => form.status_code === "active" &&
  !!managerOrg.value && managerOrg.value === form.org_id);

function updateReview() {
  reviewExempt.value = baseOptions.value.find(base => base.id === selectedBase.value)?.is_review_exempt ?? true;
}

async function openKnowledgeSettings(row?: ProjectRow) {
  managerOrg.value = null;
  visible.value = true;
  loadingBases.value = true;
  try {
    const response = await projectKnowledgeOptions(row?.id);
    if (response.code !== 0) throw new Error(response.message);
    managerOrg.value = response.data.org_id;
    baseOptions.value = response.data.bases;
    initialBase.value = selectedBase.value = response.data.knowledge_base_id;
    knowledgeLinked.value = !row || !!initialBase.value;
    updateReview();
  } catch (reason) {
    ElMessage.warning(reason instanceof Error ? reason.message : "知识库绑定加载失败");
  } finally {
    loadingBases.value = false;
  }
}

function knowledgeChanges() {
  if (!canBind.value) return {};
  if (!knowledgeLinked.value) return initialBase.value ? { knowledge_base_id: null } : {};
  if (!selectedBase.value) return { create_knowledge_base: true, is_knowledge_review_exempt: reviewExempt.value };
  const base = baseOptions.value.find(item => item.id === selectedBase.value);
  if (initialBase.value === selectedBase.value && base?.is_review_exempt === reviewExempt.value) return {};
  return { knowledge_base_id: selectedBase.value, is_knowledge_review_exempt: reviewExempt.value };
}

async function loadMemberOptions() {
  memberOptionsLoaded.value = false;
  const [internal, outsourced] = await Promise.all([
    listEmployees("internal"),
    listEmployees("outsourced"),
  ]);
  if (internal.code !== 0 || outsourced.code !== 0) {
    ElMessage.error(internal.code !== 0 ? internal.message : outsourced.message);
    return;
  }
  memberOptions.value = [...internal.data, ...outsourced.data];
  memberOptionsLoaded.value = true;
}

let profileRequest = 0;
const projectNumber = ref("");
function openCreate() {
  profileRequest++;
  templateId.value = "";
  templateRows.value = [];
  void loadTemplates();
  canEditFinancial.value = canViewProjectFinance.value;
  Object.assign(form, {
    ...emptyPlan,
    org_id: "",
    id: "",
    project_name: "",
    customer_name: "",
    status_code: "active",
    pipeline_amount: 0,
    member_employee_ids: [],
    flex_form: {},
  });
  void openKnowledgeSettings();
  void loadMemberOptions();
}

function useTemplate(row: TemplateSummary) {
  openCreate();
  changeOrg(row.org_id);
  templateId.value = row.id;
}
async function openEdit(row: ProjectRow) {
  const request = ++profileRequest;
  const response = await getProjectProfile(row.id).catch(() => null);
  if (request !== profileRequest) return;
  if (!response || response.code !== 0) {
    ElMessage.error(response?.message || "项目资料加载失败，请重试");
    return;
  }
  const { project_no, ...plan } = response.data;
  templateId.value = "";
  projectNumber.value = project_no;
  canEditFinancial.value = row.can_view_financial;
  Object.assign(form, {
    ...plan,
    org_id: row.org_id || "",
    id: row.id,
    project_name: row.project_name,
    customer_name: row.customer_name || "",
    pipeline_amount: row.pipeline_amount ?? 0,
    member_employee_ids: [...(row.member_employee_ids || [])],
    flex_form: { ...(row.flex_form || {}) },
  });
  void openKnowledgeSettings(row);
  void loadMemberOptions();
}

const saving = ref(false);
async function submitProject() {
  if (saving.value || loadingBases.value) return;
  saving.value = true;
  try {
    await persistProject();
  } finally {
    saving.value = false;
  }
}

async function persistProject() {
  if (saving.value) return;
  const template = form.id ? undefined : chosen.value;
  if (!form.id && templateId.value && !template) {
    ElMessage.warning("请等待模板加载或重新选择可用模板");
    return;
  }
  if (template && !form.planned_start_date) {
    ElMessage.warning("使用模板时请填写计划开始日期");
    return;
  }
  if (!form.project_name.trim() || !form.org_id) {
    ElMessage.warning("请填写项目名称并选择所属组织");
    return;
  }
  if (form.manager_employee_id && !form.member_employee_ids.includes(form.manager_employee_id)) {
    ElMessage.warning("请将负责人加入项目成员，或更换负责人");
    return;
  }
  if ((form.planned_start_date && form.planned_end_date && form.planned_start_date > form.planned_end_date) ||
      (form.actual_start_date && form.actual_end_date && form.actual_start_date > form.actual_end_date)) {
    ElMessage.warning("结束日期不能早于对应的开始日期");
    return;
  }
  saving.value = true;
  const response = await saveProject({
    ...form,
    ...knowledgeChanges(),
    project_name: form.project_name.trim(),
    manager_employee_id: form.manager_employee_id || null,
    pipeline_amount:
      canViewProjectFinance.value &&
      canEditFinancial.value &&
      (form.id !== "" || form.pipeline_amount !== 0)
        ? form.pipeline_amount
        : undefined,
    customer_name: form.customer_name || null,
    member_employee_ids: [...form.member_employee_ids],
    id: form.id || undefined,
    flex_form: form.flex_form,
  }, template).catch(error => {
    ElMessage.error(getHttpErrorMessage(error, "项目保存失败，请检查项目资料后重试"));
    return null;
  }).finally(() => { saving.value = false; });
  if (!response) return;
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  visible.value = false;
  if (template) ElMessage.success("项目及模板计划已生成");
  await load();
  if (detail.value && response.data.id === detail.value.id)
    await openLedger(response.data);
}

async function openLedger(row: { id: string }) {
  const response = await getProject(row.id);
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  detail.value = response.data;
  for (const child of [contract, plan, receipt, cost])
    child.org_id = response.data.org_id || "";
  plan.contract_id = response.data.contracts[0]?.id || "";
  receipt.contract_id = plan.contract_id;
  ledger.value = true;
}

async function refreshLedger() {
  if (detail.value) await openLedger(detail.value);
  await load();
}

async function submitContract() {
  if (!detail.value) return;
  const response = await createContract(detail.value.id, contract);
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  contract.contract_no = "";
  contract.total_amount = 0;
  await refreshLedger();
}

async function submitPlan() {
  const response = await createReceiptPlan(plan.contract_id, {
    plan_month: plan.plan_month,
    amount: plan.amount,
  });
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  await refreshLedger();
}

async function submitReceipt() {
  const response = await createReceipt(receipt.contract_id, {
    received_on: receipt.received_on,
    amount: receipt.amount,
    remark: receipt.remark,
  });
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  receipt.amount = 0;
  receipt.remark = "";
  await refreshLedger();
}

async function submitCost() {
  if (!detail.value) return;
  const response = await createProjectCost(detail.value.id, cost);
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  cost.cost_name = "";
  cost.amount = 0;
  await refreshLedger();
}

onMounted(load);
const loading = ref(false);
const financialColumns: TableColumnList = [
  { prop: "pipeline_amount", label: "管道（元）", width: "120", align: "right" },
  { prop: "receivable_cny", label: "人民币应收", width: "120" },
  { prop: "receivable_usd", label: "美元应收", width: "110" },
  { prop: "labor_cost", label: "人力成本", width: "110", align: "right" },
  { prop: "direct_cost", label: "直接成本", width: "110", align: "right" },
  { prop: "gross_profit_cny", label: "人民币毛利", width: "120" },
];
const tableColumns0 = computed<TableColumnList>(() => [
  { prop: "project_no", label: "项目编号", minWidth: 185 },
  { prop: "project_name", label: "项目", minWidth: "140", slot: "projectName" },
  { prop: "org_name", label: "所属组织", minWidth: 120 },
  { label: "共享知识库", minWidth: "160", slot: "projectBase" },
  { prop: "customer_name", label: "客户", width: "140" },
  { label: "负责人", minWidth: 110, formatter: managerName },
  {
    label: "成员",
    minWidth: "160",
    showOverflowTooltip: true,
    formatter: (row: ProjectRow) => (row.member_names || []).join("、") || "—",
  },
  { label: "优先级", width: "90", formatter: priorityLabel },
  { prop: "phase_name", label: "当前阶段", minWidth: 120 },
  { label: "状态", width: "90", slot: "cell0_2" },
  {
    prop: "planned_start_date",
    label: "计划开始",
    minWidth: 125,
    formatter: (row: ProjectRow) => row.planned_start_date || "待定",
  },
  {
    prop: "planned_end_date",
    label: "计划结束",
    minWidth: 125,
    formatter: (row: ProjectRow) => row.planned_end_date || "待定",
  },
  { label: "任务进度", minWidth: 140, formatter: taskProgress },
  { label: "延期", minWidth: 110, slot: "late" },
  { label: "工期", width: "90", formatter: elapsedLabel },
  ...(canViewProjectFinance.value ? financialColumns : []),
  ...flexFields.value
    .filter((field) => field.is_active)
    .map((field) => ({
      label: field.field_name,
      minWidth: 120,
      formatter: (row: ProjectRow) =>
        flexDisplay(row.flex_form?.[field.field_key], field.value_type_code),
    })),
  {
    prop: "remark",
    label: "来源备注 / 待确认",
    minWidth: "240",
    showOverflowTooltip: true,
  },
  {
    label: "操作",
    width: canViewProjectFinance.value ? "420" : "340",
    slot: "cell0_10",
  },
]);
const tableColumns1 = computed<TableColumnList>(() => [
  { prop: "contract_no", label: "合同编号" },
  { prop: "currency_code", label: "币种", width: "80" },
  { prop: "total_amount", label: "总价", align: "right" },
  { prop: "received_amount", label: "已收", align: "right" },
  { prop: "receivable_amount", label: "应收", align: "right" },
  { label: "计划", slot: "cell1_5" },
  { label: "到账", slot: "cell1_6" },
]);
const tableColumns2 = computed<TableColumnList>(() => [
  { prop: "occurred_on", label: "日期", width: "120" },
  { prop: "cost_name", label: "直接成本", align: "right" },
  { prop: "amount", label: "金额（元）", align: "right" },
]);
</script>

<template>
  <ReListPresentation
    title="项目中心"
    page-key="mini.project"
    :filters="{ status_code: projectStatus || null, view_code: projectView }"
    data-source="live"
  >
  <section class="sample-page">
    <ProjectCollaboration v-if="collaboration" :project="collaboration" @close="collaboration = undefined; load()" />
    <BusinessTable
      :data="visibleProjects"
      :loading="loading"
      :columns="tableColumns0"
      delete-resource="projects"
      title="项目中心"
      @reset="projectStatus = ''"
      @refresh="load"
    >
      <template #leading>
        <el-form-item label="视图：">
          <el-radio-group v-model="projectView" aria-label="项目视图">
            <el-radio-button value="ledger">台账</el-radio-button>
            <el-radio-button value="cards">卡片</el-radio-button>
          </el-radio-group>
        </el-form-item>
      </template>
      <template #filters>
        <el-form-item label="状态：">
          <el-select v-model="projectStatus" clearable placeholder="全部状态" style="width: 140px">
            <el-option v-for="item in statuses" :key="item.value" v-bind="item" />
          </el-select>
        </el-form-item>
      </template>
      <template v-if="projectView === 'cards'" #board="{ rows: projects, total }">
        <el-empty v-if="!loading && !total" description="暂无匹配的项目" />
        <div v-loading="loading" class="project-grid">
          <article v-for="project in projects" :key="project.id">
            <header>
              <span>{{ project.org_name }}</span>
              <el-tag :type="project.status_code === 'active' ? 'success' : 'info'" size="small">
                {{ statusLabel(project.status_code) }}
              </el-tag>
            </header>
            <button class="project-title" type="button" @click="openTasks(project, 'overview')">
              {{ project.project_name }}
            </button>
            <p v-if="project.customer_name">{{ project.customer_name }}</p>
            <ProjectSchedule :project="project" :manager="managerName(project)"
              :total="project.task_count" :done="project.completed_task_count" />
            <div class="roster" :title="project.member_names?.join('、')">
              <span v-for="(name, index) in project.member_names?.slice(0, 4)" :key="index">
                {{ name.slice(-2) }}
              </span>
              {{ project.member_names?.length || 0 }} 名成员
            </div>
            <footer>
              <el-button link type="primary" @click="openTasks(project, 'overview')">概览</el-button>
              <el-button link type="primary" @click="openTasks(project)">看板</el-button>
              <el-button link type="primary" @click="openProgress(project)">项目进展</el-button>
              <el-button link @click="openEdit(project)">编辑</el-button>
              <el-button link @click="templateManager?.open(project)">存为模板</el-button>
            </footer>
          </article>
        </div>
      </template>
      <template #projectName="{ row }">
        <el-button link type="primary" @click="openTasks(row, 'overview')">{{ row.project_name }}</el-button>
      </template>
      <template #buttons>
        <el-button @click="templateManager?.open()">项目模板</el-button>
        <ActionButton intent="create" @click="openCreate"
          >新建项目</ActionButton
        ></template
      >
      <template #projectBase="{ row }">
        <el-button v-if="row.knowledge_base_name" link type="primary" @click="collaboration = row as ProjectRow">
          {{ row.knowledge_base_name }}
        </el-button>
        <el-button v-else link @click="openEdit(row as ProjectRow)">未关联 · 设置</el-button>
      </template>
      <template #cell0_2="{ row }"
        ><el-tag
          :type="row.status_code === 'active' ? 'primary' : 'info'"
          effect="plain"
          >{{ statusLabel(row.status_code) }}</el-tag
        ></template
      >
      <template #late="{ row }">
        <span :class="{ 'late-text': scheduleMark(row as ProjectRow).late }">{{
          lateLabel(row as ProjectRow)
        }}</span>
      </template>
      <template #cell0_10="{ row }">
        <el-button link type="primary" @click="collaboration = row as ProjectRow">协作</el-button>
        <el-button
          link
          type="primary"
          @click="openTasks(row as ProjectRow, 'overview')"
          >概览</el-button
        >
        <el-button link type="primary" @click="openTasks(row as ProjectRow)"
          >项目看板</el-button
        >
        <el-button link type="primary" @click="openProgress(row as ProjectRow)"
          >项目进展</el-button
        >
        <el-button link type="primary" @click="openEdit(row as ProjectRow)"
          >编辑</el-button
        >
        <el-button
          link
          type="primary"
          @click="templateManager?.open(row as ProjectRow)"
          >存为模板</el-button
        >
        <el-button
          v-if="canViewProjectFinance && row.can_view_financial"
          link
          type="primary"
          @click="openLedger(row as ProjectRow)"
          >合同与回款</el-button
        >
      </template>
    </BusinessTable>
    <p v-if="projectView === 'ledger' && canViewProjectFinance" class="mt-3 text-sm text-gray-500">
      应收 = 合同总价 − 已收款，人民币和美元分开。毛利 = 人民币已收款 −
      工资归集的企业成本 − 直接成本。美元不换算。
    </p>

    <ProjectTemplates ref="templateManager" :projects="rows" @use="useTemplate" />
    <el-dialog v-model="progressVisible" title="项目进展" width="640px">
      <el-input
        v-model="progressQuestion"
        type="textarea"
        :rows="3"
        maxlength="200"
        show-word-limit
        placeholder="想了解的进展"
      />
      <p v-if="progressText" class="progress-text">{{ progressText }}</p>
      <template #footer>
        <el-button @click="progressVisible = false">关闭</el-button>
        <el-button type="primary" :loading="progressLoading" @click="askProgress"
          >生成进展</el-button
        >
      </template>
    </el-dialog>
    <el-dialog v-model="visible" :title="form.id ? '编辑项目 · ' + projectNumber : '新建项目'"
      width="min(760px, 96vw)" top="5vh" destroy-on-close :close-on-click-modal="false"
      :show-close="!saving" :close-on-press-escape="!saving">
      <el-form label-width="90px"
        ><OrganizationField :model-value="form.org_id" :disabled="!!form.id" @update:model-value="changeOrg" />
        <el-form-item v-if="!form.id" label="项目模板">
          <el-select v-model="templateId" clearable filterable :loading="loadingTemplates" :disabled="!form.org_id || saving"
            :placeholder="form.org_id ? '留空创建空白项目' : '请先选择组织'" no-data-text="本组织暂无启用的模板">
            <el-option v-for="t in choices" :key="t.id" :value="t.id" :label="t.template_name" />
          </el-select>
          <small v-if="chosen">将生成 {{ chosen.task_count }} 个任务节点、{{ chosen.milestone_count }} 个里程碑。计划结束留空时按模板推算。</small>
        </el-form-item>
        <el-form-item label="名称" required
          ><el-input v-model="form.project_name" maxlength="128"
        /></el-form-item>
        <el-form-item label="客户"
          ><el-input v-model="form.customer_name"
        /></el-form-item>
        <el-form-item label="成员"
          ><el-select
            v-model="form.member_employee_ids"
            :disabled="!memberOptionsLoaded || !form.org_id"
            multiple
            filterable
            clearable
            placeholder="选择项目成员"
            ><el-option
              v-for="item in memberChoices"
              :key="item.id"
              :label="`${item.full_name}（${item.employee_no}）`"
              :value="item.id" /></el-select
        ></el-form-item>
        <el-form-item label="负责人">
          <el-select v-model="form.manager_employee_id" filterable clearable placeholder="从项目成员中选择"
            :disabled="!memberOptionsLoaded">
            <el-option v-for="person in managerChoices" :key="person.id"
              :label="person.full_name + '（' + person.employee_no + '）'" :value="person.id" />
          </el-select>
        </el-form-item>
        <div class="plan-fields">
        <el-form-item label="状态"
          ><el-select v-model="form.status_code"
            ><el-option
              v-for="item in statuses"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="form.priority_code">
            <el-option v-for="item in projectPriorities" :key="item.value" v-bind="item" />
          </el-select>
        </el-form-item>
        <el-form-item v-for="field in dateFields" :key="field.key" :label="field.label"
          :required="!!chosen && field.key === 'planned_start_date'">
          <el-date-picker v-model="form[field.key]" type="date" value-format="YYYY-MM-DD" style="width:100%" />
        </el-form-item>
        </div>
        <el-form-item label="当前阶段">
          <el-input v-model="form.phase_name" maxlength="64" placeholder="例如：需求调研、实施、验收" />
        </el-form-item>
        <el-form-item label="项目目标">
          <el-input v-model="form.goal" type="textarea" :rows="3" maxlength="2000" show-word-limit />
        </el-form-item>
        <el-form-item label="项目描述">
          <TaskDescriptionEditor v-model="form.description" />
        </el-form-item>
        <el-form-item v-if="canBind" label="关联知识库">
          <el-switch v-model="knowledgeLinked" aria-label="关联知识库" />
          <el-select v-if="form.id && knowledgeLinked" v-model="selectedBase"
            class="ml-3" style="width: 220px" :clearable="!initialBase" filterable
            placeholder="不选则按名称查找或创建" @change="updateReview" @clear="selectedBase = null">
            <el-option v-for="base in baseOptions" :key="base.id" :label="base.name" :value="base.id" />
          </el-select>
          <el-checkbox v-if="knowledgeLinked" v-model="reviewExempt" class="ml-4">整库免审</el-checkbox>
          <el-text v-if="initialBase && !knowledgeLinked" class="ml-2" size="small">保存后解除绑定</el-text>
        </el-form-item>
        <el-form-item v-if="canViewProjectFinance && canEditFinancial" label="管道金额"
          ><el-input-number
            v-model="form.pipeline_amount"
            :min="0"
            :precision="2"
        /></el-form-item>
        <FlexFields
          v-model="form.flex_form"
          form-key="project"
          @fields="flexFields = $event"
        />
      </el-form>
      <template #footer
        ><div class="erp-form-actions">
          <el-button :disabled="saving" @click="visible = false">取消</el-button>
          <el-button type="primary" :loading="saving" :disabled="loadingBases" :loading="saving" @click="submitProject">保存</el-button>
        </div></template
      >
    </el-dialog>

    <el-dialog
      v-if="canViewProjectFinance"
      v-model="ledger"
      :title="detail ? detail.project_name : '项目'"
      width="920px"
    >
      <template v-if="detail">
        <p class="mb-3 text-sm">
          已收人民币 {{ detail.received_cny }}，应收人民币
          {{ detail.receivable_cny }}，应收美元
          {{ detail.receivable_usd }}，人力成本
          {{ detail.labor_cost }}，直接成本 {{ detail.direct_cost }}，毛利
          {{ detail.gross_profit_cny }}。
        </p>
        <BusinessTable
          :organization-filter-visible="false"
          :data="detail.contracts"
          :loading="loading"
          :columns="tableColumns1"
          delete-resource="contracts"
          title="合同与回款"
          @refresh="refreshLedger"
          :searchable="false"
        >
          <template #cell1_5="{ row }">
            <div v-for="item in row.plans" :key="item.id">
              {{ item.plan_month.slice(0, 7) }} {{ item.amount }}
              <el-button
                link
                type="danger"
                :disabled="deletingPlan"
                @click="deletePlan(item.id)"
                >删除</el-button
              >
            </div>
          </template>
          <template #cell1_6="{ row }">{{
            row.receipts
              .map(
                (item: { received_on: string; amount: number }) =>
                  `${item.received_on} ${item.amount}`,
              )
              .join("；")
          }}</template>
        </BusinessTable>
        <el-collapse class="business-entry-form"
          ><el-collapse-item title="新增合同" name="entry-0"
            ><el-form inline class="mt-4"
              ><OrganizationField
                v-model="contract.org_id"
                disabled
              /><el-form-item label="合同编号"
                ><el-input
                  v-model="contract.contract_no"
                  placeholder="合同编号"
                  style="width: 140px"
              /></el-form-item>
              <el-form-item label="币种"
                ><el-select
                  v-model="contract.currency_code"
                  style="width: 110px"
                  ><el-option label="人民币" value="CNY" /><el-option
                    label="美元"
                    value="USD" /></el-select
              ></el-form-item>
              <el-form-item label="合同总额"
                ><el-input-number
                  v-model="contract.total_amount"
                  :min="0"
                  :precision="2"
              /></el-form-item>
              <el-form-item label=""
                ><el-button @click="submitContract"
                  >添加合同</el-button
                ></el-form-item
              ></el-form
            ></el-collapse-item
          ></el-collapse
        >
        <el-collapse class="business-entry-form"
          ><el-collapse-item title="添加回款计划" name="entry-1"
            ><el-form inline
              ><OrganizationField v-model="plan.org_id" disabled /><el-form-item
                label="合同"
                ><el-select
                  v-model="plan.contract_id"
                  placeholder="合同"
                  style="width: 180px"
                  ><el-option
                    v-for="item in detail.contracts"
                    :key="item.id"
                    :label="item.contract_no"
                    :value="item.id" /></el-select
              ></el-form-item>
              <el-form-item label="计划月份"
                ><el-date-picker
                  v-model="plan.plan_month"
                  type="month"
                  value-format="YYYY-MM"
              /></el-form-item>
              <el-form-item label="金额（元）"
                ><el-input-number v-model="plan.amount" :min="0" :precision="2"
              /></el-form-item>
              <el-form-item label=""
                ><el-button :disabled="!plan.contract_id" @click="submitPlan"
                  >添加回款计划</el-button
                ></el-form-item
              ></el-form
            ></el-collapse-item
          ></el-collapse
        >
        <el-collapse class="business-entry-form"
          ><el-collapse-item title="登记实际回款" name="entry-2"
            ><el-form inline
              ><OrganizationField
                v-model="receipt.org_id"
                disabled
              /><el-form-item label="合同"
                ><el-select
                  v-model="receipt.contract_id"
                  placeholder="合同"
                  style="width: 180px"
                  ><el-option
                    v-for="item in detail.contracts"
                    :key="item.id"
                    :label="item.contract_no"
                    :value="item.id" /></el-select
              ></el-form-item>
              <el-form-item label="收款日期"
                ><el-date-picker
                  v-model="receipt.received_on"
                  type="date"
                  value-format="YYYY-MM-DD"
              /></el-form-item>
              <el-form-item label="金额（元）"
                ><el-input-number
                  v-model="receipt.amount"
                  :min="0"
                  :precision="2"
              /></el-form-item>
              <el-form-item label="备注"
                ><el-input
                  v-model="receipt.remark"
                  placeholder="备注"
                  style="width: 140px"
              /></el-form-item>
              <el-form-item label=""
                ><el-button
                  :disabled="!receipt.contract_id"
                  @click="submitReceipt"
                  >登记收款</el-button
                ></el-form-item
              ></el-form
            ></el-collapse-item
          ></el-collapse
        >
        <BusinessTable
          :organization-filter-visible="false"
          :data="detail.costs"
          class="mt-4"
          :loading="loading"
          :columns="tableColumns2"
          delete-resource="project-costs"
          title="项目直接成本"
          @refresh="refreshLedger"
          :searchable="false"
        >
        </BusinessTable>
        <el-collapse class="business-entry-form"
          ><el-collapse-item title="新增项目成本" name="entry-3"
            ><el-form inline class="mt-3"
              ><OrganizationField v-model="cost.org_id" disabled /><el-form-item
                label="费用名称"
                ><el-input
                  v-model="cost.cost_name"
                  placeholder="费用名称"
                  style="width: 160px"
              /></el-form-item>
              <el-form-item label="金额（元）"
                ><el-input-number v-model="cost.amount" :min="0" :precision="2"
              /></el-form-item>
              <el-form-item label="发生日期"
                ><el-date-picker
                  v-model="cost.occurred_on"
                  type="date"
                  value-format="YYYY-MM-DD"
              /></el-form-item>
              <el-form-item label=""
                ><el-button @click="submitCost"
                  >添加直接成本</el-button
                ></el-form-item
              ></el-form
            ></el-collapse-item
          ></el-collapse
        >
      </template>
    </el-dialog>
  </section>
  </ReListPresentation>
</template>
<style scoped>
.plan-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(270px, 100%), 1fr));
  column-gap: 16px;
}
.project-toolbar, .project-grid header, .roster, .project-grid footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.project-toolbar { margin-bottom: 20px; }
.project-toolbar strong { margin-right: auto; }
.project-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(310px, 100%), 1fr));
  gap: 18px;
  min-height: 80px;
}
.project-grid article {
  display: flex;
  flex-direction: column;
  padding: 20px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  background: var(--el-bg-color);
  overflow-wrap: anywhere;
}
.project-grid article:hover {
  border-color: var(--el-color-primary-light-5);
  box-shadow: var(--el-box-shadow-light);
}
.project-grid header, .project-grid p, .roster {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.project-grid header { justify-content: space-between; }
.project-title {
  margin: 14px 0 6px;
  padding: 0;
  border: 0;
  background: transparent;
  font-size: 18px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  color: var(--el-color-primary);
}
.project-title:hover {
  color: var(--el-color-primary-dark-2);
  text-decoration: underline;
}
.roster { margin-top: auto; padding: 22px 0 16px; gap: 6px; min-height: 66px; }
.roster span {
  display: grid;
  place-items: center;
  border-radius: 50%;
  width: 28px;
  height: 28px;
  background: var(--el-color-primary-light-9);
  color: var(--el-color-primary);
  font-size: 11px;
}
.project-grid footer {
  border-top: 1px solid var(--el-border-color-lighter);
  padding-top: 14px;
  row-gap: 8px;
}
.project-grid footer .el-button:last-child { margin-left: auto; }
.progress-text {
  margin-top: 16px;
  white-space: pre-wrap;
  line-height: 1.7;
}
.late-text {
  color: var(--el-color-danger);
}
</style>
