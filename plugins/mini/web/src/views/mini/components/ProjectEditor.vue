<script setup lang="ts">
import { computed, onMounted, ref, reactive } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http";
import { useSampleApi, projectPriorities, type EmployeeOption, type ProjectRow, type ProjectProfile,
  type ProjectTeamOptions, type TeamPermissions, type ProjectKnowledgeRole, type TemplateSummary } from "@plugins/mini/web/src/api/mini";
import FlexFields from "./FlexFields.vue";
import OrganizationField from "./OrganizationField.vue";
import TaskDescriptionEditor from "./TaskDescriptionEditor.vue";

const props = defineProps<{ projectId?: string; teamOnly?: boolean; template?: TemplateSummary }>();
const emit = defineEmits<{ saved: []; cancel: [] }>();
const { listEmployees, saveProject, projectKnowledgeOptions,
  templates, teamOptions, saveTeamPermissions } = useSampleApi();
const team = ref<ProjectTeamOptions>({});
const loading = ref(false);
const error = ref("");
const overrides = ref<Record<string, ProjectKnowledgeRole>>({});
const removeAccounts = ref<string[]>([]);
const labels = { owner: "管理", member: "贡献", reader: "只读", none: "无权限" };
const statuses = [
  { value: "active", label: "进行中" },
  { value: "closed", label: "结项" },
  { value: "abandoned", label: "放弃" },
  { value: "voided", label: "废止" },
];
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
const choicesToAdd = computed(() => memberChoices.value.filter(e => !form.member_employee_ids.includes(e.id)));
function removeMember(id: string) {
  form.member_employee_ids = form.member_employee_ids.filter(key => key !== id);
  if (form.manager_employee_id === id) form.manager_employee_id = null;
  delete overrides.value[id];
}
function changeOrg(org: string) {
  if (form.org_id !== org) {
    templateId.value = "";
    form.org_id = org;
    overrides.value = {};
    form.member_employee_ids = [];
    form.manager_employee_id = null;
  }
}
const knowledgeLinked = ref(false);
const initialBase = ref<string | null>(null);
const selectedBase = ref<string | null>(null);
const reviewExempt = ref(true);
const baseOptions = ref<Array<{ id: string; name: string; is_review_exempt: boolean }>>([]);
const managerOrg = ref<string | null>(null);
const bindingReason = ref("");
const loadingBases = ref(false);
const saving = ref(false);
const canBind = computed(() => form.status_code === "active" &&
  !!managerOrg.value && managerOrg.value === form.org_id);

function updateReview() {
  reviewExempt.value = baseOptions.value.find(base => base.id === selectedBase.value)?.is_review_exempt ?? true;
}

async function openKnowledgeSettings(row?: ProjectRow) {
  managerOrg.value = null;
  loadingBases.value = true;
  try {
    const response = await projectKnowledgeOptions(row?.id);
    if (response.code !== 0) throw new Error(response.message);
    bindingReason.value = response.data.reason ?? "";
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

const projectNumber = ref("");
function openCreate() {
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

}

function useTemplate(row: TemplateSummary) {
  openCreate();
  changeOrg(row.org_id);
  templateId.value = row.id;
}
async function openEdit(row: ProjectRow & ProjectProfile) {
  const { project_no } = row;
  templateId.value = "";
  projectNumber.value = project_no;
  canEditFinancial.value = row.can_view_financial;
  Object.assign(form, {
    ...Object.fromEntries(Object.keys(emptyPlan).map(key => [key, row[key as keyof typeof emptyPlan]])),
    status_code: row.status_code,
    org_id: row.org_id || "",
    id: row.id,
    project_name: row.project_name,
    customer_name: row.customer_name || "",
    pipeline_amount: Number(row.pipeline_amount ?? 0),
    member_employee_ids: [...(team.value.member_employee_ids ?? [])],
    flex_form: { ...(row.flex_form || {}) },
  });
  await Promise.all([openKnowledgeSettings(row), loadMemberOptions()]);
}

async function submitProject() {
  if (saving.value || loadingBases.value) return;
  await persistProject();
}

async function persistProject() {
  if (saving.value || loadingBases.value) return;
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
    knowledge_permissions: canSetRoles.value ? permissionChanges() : undefined,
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
  if (template) ElMessage.success("项目及模板计划已生成");
  baseline = "";
  emit("saved");
}

const canSetRoles = computed(() => (!!team.value.can_edit && form.status_code === "active") || (canBind.value && knowledgeLinked.value && !team.value.linked));
const showRoles = computed(() => canBind.value ? knowledgeLinked.value : team.value.linked);
const people = computed(() => form.member_employee_ids.map(id => ({
  id, name: memberOptions.value.find(e => e.id === id)?.full_name ??
    team.value.member_names?.[team.value.member_employee_ids?.indexOf(id) ?? -1] ?? "未匹配员工",
  bound: team.value.accounts?.includes(id)
})));
function fixedOwner(id: string) {
  const manager = form.manager_employee_id;
  return (manager === id && (manager !== team.value.manager_employee_id || !team.value.linked))
    || (!team.value.linked && id === team.value.own_employee_id && !team.value.accounts?.includes(manager ?? ""));
}
function roleOf(id: string): ProjectKnowledgeRole {
  if (fixedOwner(id)) return "owner";
  const manager = form.manager_employee_id;
  if (id === team.value.manager_employee_id && manager !== id && team.value.roles?.[id] === "owner") return "member";
  return overrides.value[id] ?? (team.value.linked ? team.value.roles?.[id] : undefined) ?? "member";
}
function permissionChanges(): TeamPermissions {
  const roles: TeamPermissions["roles"] = {};
  for (const id of form.member_employee_ids) {
    if (overrides.value[id] || !team.value.linked || !team.value.roles?.[id]) roles[id] = roleOf(id);
  }
  return { roles, remove_accounts: [...removeAccounts.value] };
}
async function save() {
  if (saving.value || loading.value) return;
  if (!props.teamOnly) return submitProject();
  saving.value = true;
  try {
    const res = await saveTeamPermissions(props.projectId!, permissionChanges());
    if (res.code !== 0) throw new Error(res.message);
    baseline = "";
    saving.value = false;
    emit("saved");
  } catch (reason) {
    ElMessage.error(getHttpErrorMessage(reason, "知识权限保存失败"));
  } finally { saving.value = false; }
}
async function init() {
  loading.value = true;
  error.value = "";
  try {
    const access = await teamOptions(props.projectId);
    if (access.code !== 0) throw new Error(access.message);
    team.value = access.data;
    if (props.teamOnly) {
      form.member_employee_ids = access.data.member_employee_ids ?? [];
      form.manager_employee_id = access.data.manager_employee_id ?? null;
    } else if (props.projectId) {
      const row = team.value.project;
      if (!row) throw new Error("项目不存在或没有编辑权限");
      await openEdit(row);
    } else {
      if (props.template) useTemplate(props.template);
      else openCreate();
      await Promise.all([openKnowledgeSettings(), loadMemberOptions()]);
    }
    baseline = currentValue();
  } catch (reason) {
    error.value = getHttpErrorMessage(reason, "项目设置加载失败");
  } finally { loading.value = false; }
}
onMounted(init);
let baseline = "";
function currentValue() {
  return JSON.stringify([form, templateId.value, knowledgeLinked.value, selectedBase.value,
    reviewExempt.value, overrides.value, removeAccounts.value]);
}
async function canLeave() {
  if (saving.value) return false;
  if (!baseline || currentValue() === baseline) return true;
  return ElMessageBox.confirm("尚有未保存的修改，确定离开吗？", "放弃修改", {
    type: "warning", confirmButtonText: "放弃修改", cancelButtonText: "继续编辑"
  }).then(() => true, () => false);
}
defineExpose({ canLeave });
</script>

<template>
  <section v-loading="loading" class="project-editor">
    <el-alert v-if="error" type="error" :title="error" :closable="false"><el-button link @click="init">重试</el-button></el-alert>
    <template v-else-if="!loading">
      <el-form label-width="96px" :disabled="saving">
        <template v-if="!teamOnly">
        <h3>基本信息 <small>{{ projectNumber }}</small></h3>
        <OrganizationField :model-value="form.org_id" :disabled="!!form.id" @update:model-value="changeOrg" />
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
        <el-form-item v-if="canViewProjectFinance && canEditFinancial" label="管道金额"
          ><el-input-number
            v-model="form.pipeline_amount"
            :min="0"
            :precision="2"
        /></el-form-item>
        <FlexFields
          v-model="form.flex_form"
          form-key="project"
        />
        </template>
        <h3>项目成员</h3>
        <el-select v-if="!teamOnly" :model-value="null" :disabled="!memberOptionsLoaded || !form.org_id"
          filterable placeholder="搜索姓名或工号，添加项目成员" class="add-person"
          @change="(id: string) => form.member_employee_ids.push(id)">
          <el-option v-for="item in choicesToAdd" :key="item.id" :value="item.id"
            :label="item.full_name + '（' + item.employee_no + '）'" />
        </el-select>
        <el-table v-if="people.length" :data="people" row-key="id" size="small">
          <el-table-column label="姓名" prop="name" min-width="120"/>
          <el-table-column label="项目身份" min-width="110">
            <template #default="{row}">{{ form.manager_employee_id === row.id ? "负责人" : "成员" }}</template>
          </el-table-column>
          <el-table-column v-if="showRoles" label="知识权限" min-width="170">
            <template #default="{row}">
              <el-select v-if="canSetRoles" :model-value="roleOf(row.id)" style="width:112px"
                :disabled="fixedOwner(row.id)"
                @change="overrides[row.id] = $event">
                <el-option v-for="(label,key) in labels" :key="key" :label="label" :value="key" />
              </el-select>
              <span v-else>{{ labels[team.roles?.[row.id] ?? 'none'] }}</span>
              <el-text v-if="!row.bound" size="small" type="info"> 未绑定有效账号</el-text>
            </template>
          </el-table-column>
          <el-table-column v-if="!teamOnly" label="操作" width="174" align="right">
            <template #default="{row}">
              <el-button v-if="form.manager_employee_id !== row.id" link type="primary"
                @click="form.manager_employee_id = row.id">设为负责人</el-button>
              <el-button v-else link @click="form.manager_employee_id = null">取消负责人</el-button>
              <el-button link type="danger" @click="removeMember(row.id)">移除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <p v-else class="note">暂未添加成员</p>
        <p v-if="showRoles" class="note">知识权限随有效员工账号生效。未绑定账号仍可分配任务。结项后知识库仅可阅读。</p>
        <p v-if="canBind && knowledgeLinked && !team.linked && !form.member_employee_ids.includes(team.own_employee_id ?? '')" class="note">开通人不在团队内，将保留独立知识管理权限，可在项目设置中撤销。</p>
        <p v-if="teamOnly && !team.can_edit" class="note">请联系项目管理员调整团队或知识授权。</p>
        <template v-if="team.extra?.length && showRoles">
          <h4>独立知识授权</h4>
          <p class="note">以下账号不在项目团队中。勾选要撤销的授权，保存后生效。</p>
          <el-checkbox-group v-model="removeAccounts">
            <el-checkbox v-for="entry in team.extra" :key="entry.id" :value="entry.id">撤销 {{ entry.name }}（{{ labels[entry.role_key] }}）</el-checkbox>
          </el-checkbox-group>
        </template>
        <h3>知识库设置</h3>
        <p v-if="!canBind && !loadingBases" class="note">{{ teamOnly ? "请由有项目管理和知识库授权管理权限的人员关联知识库。" :
          form.status_code !== "active" ? "仅进行中的项目可关联知识库。" : bindingReason || "请切换到项目所属组织后关联知识库。" }}</p>
        <el-form-item v-if="canBind" label="关联知识库">
          <el-switch v-model="knowledgeLinked" aria-label="关联知识库" />
          <el-select v-if="form.id && knowledgeLinked" v-model="selectedBase"
            class="ml-3" style="width: 220px" :clearable="!initialBase" filterable
            placeholder="不选则新建专属库" @change="updateReview" @clear="selectedBase = null">
            <el-option v-for="base in baseOptions" :key="base.id" :label="base.name" :value="base.id" />
          </el-select>
          <el-checkbox v-if="knowledgeLinked" v-model="reviewExempt" class="ml-4">整库免审</el-checkbox>
          <el-text v-if="initialBase && !knowledgeLinked" class="ml-2" size="small">保存后解除绑定</el-text>
        </el-form-item>
      </el-form>
      <div class="erp-form-actions">
        <el-button :disabled="saving" @click="emit('cancel')">取消</el-button>
        <el-button v-if="!teamOnly || team.can_edit" type="primary" :loading="saving" :disabled="loadingBases" @click="save">保存</el-button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.project-editor { max-width: 960px; margin: 0 auto; min-height: 160px; }
h3 { font-size: 16px; margin: 16px 0; }
small, .note { font-weight: 400; color: var(--el-text-color-secondary); font-size: 13px; }
.add-person { margin-bottom: 12px; }
.plan-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(270px, 100%), 1fr));
  column-gap: 16px;
}
</style>
