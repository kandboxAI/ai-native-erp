<script setup lang="ts">
import ProjectCollaboration from "../components/ProjectCollaboration.vue";
import FlexFields from "../components/FlexFields.vue";
import OrganizationField from "../components/OrganizationField.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import BusinessTable from "../components/BusinessTable.vue";
import { useRouter } from "vue-router";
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
  flexDisplay,
  deleteSampleRecord,
} from "@plugins/mini/web/src/api/mini";
const {
  createContract,
  createProjectCost,
  createReceipt,
  createReceiptPlan,
  getProject,
  listEmployees,
  listFlexFields,
  listProjects,
  projectProgress,
  saveProject,
  projectKnowledgeOptions,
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
const userStore = useUserStoreHook();
const canViewProjectFinance = computed(() =>
  userStore.permissions.includes("mini:project:finance:view"),
);
const canEditFinancial = ref(false);
const router = useRouter();
function openTasks(row: ProjectRow) {
  void router.push({ name: "MiniTask", query: { project_id: row.id } });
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
const form = reactive({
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

function openCreate() {
  canEditFinancial.value = canViewProjectFinance.value;
  Object.assign(form, {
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

function openEdit(row: ProjectRow) {
  canEditFinancial.value = row.can_view_financial;
  Object.assign(form, {
    org_id: row.org_id || "",
    id: row.id,
    project_name: row.project_name,
    customer_name: row.customer_name || "",
    status_code: row.status_code,
    pipeline_amount: row.pipeline_amount ?? 0,
    member_employee_ids: [...(row.member_employee_ids || [])],
    flex_form: { ...(row.flex_form || {}) },
  });
  void openKnowledgeSettings(row);
  void loadMemberOptions();
}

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
  const response = await saveProject({
    ...form,
    ...knowledgeChanges(),
    pipeline_amount:
      canViewProjectFinance.value &&
      canEditFinancial.value &&
      (form.id !== "" || form.pipeline_amount !== 0)
        ? form.pipeline_amount
        : undefined,
    customer_name: form.customer_name || null,
    member_employee_ids: memberOptionsLoaded.value
      ? form.member_employee_ids.filter((id) =>
          memberChoices.value.some((item) => item.id === id),
        )
      : [...form.member_employee_ids],
    id: form.id || undefined,
    flex_form: form.flex_form,
  });
  if (response.code !== 0) {
    ElMessage.error(response.message);
    return;
  }
  visible.value = false;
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
  { prop: "project_name", label: "项目", minWidth: "140" },
  { label: "共享知识库", minWidth: "160", slot: "projectBase" },
  { prop: "customer_name", label: "客户", width: "140" },
  {
    label: "成员",
    minWidth: "160",
    showOverflowTooltip: true,
    formatter: (row: ProjectRow) => (row.member_names || []).join("、"),
  },
  { label: "状态", width: "90", slot: "cell0_2" },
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
    width: canViewProjectFinance.value ? "380" : "290",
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
  <section class="sample-page">
    <ProjectCollaboration v-if="collaboration" :project="collaboration" @close="collaboration = undefined; load()" />
    <BusinessTable
      :data="rows"
      :loading="loading"
      :columns="tableColumns0"
      delete-resource="projects"
      title="项目台账"
      @refresh="load"
    >
      <template #buttons
        ><ActionButton intent="create" @click="openCreate"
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
      <template #cell0_10="{ row }">
        <el-button link type="primary" @click="collaboration = row as ProjectRow">协作</el-button>
        <el-button link type="primary" @click="openTasks(row as ProjectRow)"
          >任务管理</el-button
        >
        <el-button link type="primary" @click="openProgress(row as ProjectRow)"
          >项目进展</el-button
        >
        <el-button link type="primary" @click="openEdit(row as ProjectRow)"
          >编辑</el-button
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
    <p v-if="canViewProjectFinance" class="mt-3 text-sm text-gray-500">
      应收 = 合同总价 − 已收款，人民币和美元分开。毛利 = 人民币已收款 −
      工资归集的企业成本 − 直接成本。美元不换算。
    </p>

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
    <el-dialog v-model="visible" destroy-on-close :title="form.id ? '编辑项目' : '新建项目'" width="560px">
      <el-form label-width="90px"
        ><OrganizationField v-model="form.org_id" :disabled="!!form.id" />
        <el-form-item label="名称"
          ><el-input v-model="form.project_name"
        /></el-form-item>
        <el-form-item label="客户"
          ><el-input v-model="form.customer_name"
        /></el-form-item>
        <el-form-item label="成员"
          ><el-select
            v-model="form.member_employee_ids"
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
        <el-form-item label="状态"
          ><el-select v-model="form.status_code"
            ><el-option
              v-for="item in statuses"
              :key="item.value"
              :label="item.label"
              :value="item.value" /></el-select
        ></el-form-item>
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
        ><el-button @click="visible = false">取消</el-button
        ><el-button type="primary" :loading="saving" :disabled="loadingBases" @click="submitProject"
          >保存</el-button
        ></template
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
</template>
<style scoped>
.progress-text {
  margin-top: 16px;
  white-space: pre-wrap;
  line-height: 1.7;
}
</style>
