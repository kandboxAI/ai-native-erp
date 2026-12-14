<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { type FormInstance } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import { ledgerOptions, listLedger, saveLedger, exportLedger, type LedgerOptions, type LedgerRow,
  type LedgerQuery, type LedgerField } from "@plugins/edu/web/src/api/eduAdmissionLedger";
import { listSettlements, getSettlement } from "@plugins/edu/web/src/api/eduAdmissionActivities";
import MonthlySettlementExportDialog from "../MonthlySettlementExportDialog.vue";

defineOptions({ name: "AdmSettlement" });
const options = ref<LedgerOptions>({ fields: [], years: [], teachers: [], classes: [], dictionaries: {}, current_year_id: null, can_manage: false });
const query = reactive({ academic_year_id: "", teacher_id: "", class_id: "", keyword: "", student_status_code: "", owing_only: false, page: 1, page_size: 20 });
const rows = ref<LedgerRow[]>([]), total = ref(0), summary = ref<Record<string, string | number>>({});
const loading = ref(false), error = ref(""), exporting = ref(false), saving = ref(false);
const canSave = computed(() => hasPerms("admission_settlement:register"));
const money = (value: unknown) => value == null ? "—" : Number(value).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fail = (e: unknown) => message(getHttpErrorMessage(e, "操作失败，请重试"), { type: "error" });
const year = computed(() => options.value.years.find(y => y.value === query.academic_year_id));
const teachers = computed(() => options.value.teachers.filter(t => t.org_id === year.value?.org_id));
const classes = computed(() => options.value.classes.filter(c => c.org_id === year.value?.org_id));
const label = (dict: string, value: unknown) => options.value.dictionaries[dict]?.find(o => o.value === value)?.label || String(value || "—");
const editableAmounts = computed(() => options.value.fields.filter(f => f.kind === "amount" && f.editable));
function displayedValue(field: LedgerField, row: Record<string, any>): string {
  const value = row[field.key];
  if (field.kind === "gender") return label("md_gender", value);
  if (field.kind === "student_status") return label("edu_student_status", value);
  if (field.kind === "cycle") return value === "year" ? "按年" : "按期";
  if (field.kind === "amount") return money(value);
  return value == null || value === "" ? "—" : String(value);
}
const columns = computed<TableColumnList>(() => [
  ...options.value.fields.map(field => ({
    prop: field.key, label: field.label,
    ...(field.key === "student_name" ? { slot: "student", fixed: "left" as const } : {}),
    ...(field.key === "row_no" ? { fixed: "left" as const } : {}),
    minWidth: field.key === "row_no" ? 65 : field.label.length > 12 ? 235 : field.kind === "amount" ? 150 : 120,
    align: field.kind === "amount" ? "right" as const : "left" as const,
    showOverflowTooltip: field.kind !== "amount",
    formatter: (row: LedgerRow) => !row.id && ["amount", "cycle"].includes(field.kind) ? "—" : displayedValue(field, row)
  })),
  { label: "操作", slot: "operation", fixed: "right", width: 110, hide: !canSave.value }
]);

function summaries({ columns: displayed }: { columns: { property?: string }[] }) {
  return displayed.map((col, i) => i === 0 ? "当前筛选合计" : col.property && col.property in summary.value ? money(summary.value[col.property]) : "");
}
let requestNo = 0;
const appliedQuery = ref<LedgerQuery>();
async function load() {
  const no = ++requestNo;
  if (!query.academic_year_id) { rows.value = []; total.value = 0; summary.value = {}; return; }
  loading.value = true; error.value = "";
  try {
    const submitted = { ...query };
    const { data } = await listLedger(submitted);
    if (no === requestNo) { rows.value = data.items; total.value = data.total; summary.value = data.summary; appliedQuery.value = submitted; }
  } catch (e) {
    if (no === requestNo) { rows.value = []; total.value = 0; summary.value = {}; error.value = getHttpErrorMessage(e, "招生核算加载失败"); }
  } finally { if (no === requestNo) loading.value = false; }
}
function search() { query.page = 1; void load(); }
function changeYear() { query.teacher_id = ""; query.class_id = ""; search(); }
function reset() { Object.assign(query, { teacher_id: "", class_id: "", keyword: "", student_status_code: "", owing_only: false }); search(); }
async function initialize() {
  try { options.value = (await ledgerOptions()).data; query.academic_year_id = options.value.current_year_id || ""; await load(); }
  catch(e) { error.value = getHttpErrorMessage(e, "核算选项加载失败"); }
}
async function download() {
  if (loading.value || exporting.value || !appliedQuery.value) return;
  exporting.value = true;
  try {
    const blob = await exportLedger({ ...appliedQuery.value });
    const url = URL.createObjectURL(blob), a = document.createElement("a");
    a.href = url; a.download = `招生核算-${options.value.years.find(y => y.value === appliedQuery.value?.academic_year_id)?.label || "年度"}.xlsx`; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch(e) {
    const body = (e as { response?: { data?: unknown } })?.response?.data;
    if (body instanceof Blob) { try { throw new Error(JSON.parse(await body.text()).message); } catch(parsed) { fail(parsed); } }
    else fail(e);
  } finally { exporting.value = false; }
}

const editOpen = ref(false), editForm = ref<FormInstance>(), editAcademicYear = ref("");
const draft = reactive<Record<string, any>>({});
const editSnapshot = ref<LedgerRow>();
function edit(row: LedgerRow) {
  if (loading.value || !appliedQuery.value) return;
  editSnapshot.value = { ...row };
  Object.keys(draft).forEach(key => delete draft[key]);
  Object.assign(draft, { party_id: row.party_id, teacher_id: row.teacher_id, expected_version: row.version_no,
    student_name: row.student_name, billing_cycle_code: row.billing_cycle_code, remark: row.remark || "" });
  for (const field of editableAmounts.value) draft[field.key] = Number(row[field.key] || 0);
  editAcademicYear.value = appliedQuery.value.academic_year_id;
  editOpen.value = true;
}
async function save() {
  if (saving.value || !(await editForm.value?.validate().catch(() => false))) return;
  saving.value = true;
  try {
    const { student_name, ...body } = draft;
    await saveLedger({ ...body, teacher_id: body.teacher_id || null, academic_year_id: editAcademicYear.value });
    editOpen.value = false; message("本学年核算已保存", { type: "success" }); await load();
  } catch(e) { fail(e); } finally { saving.value = false; }
}
const preview = computed(() => {
  const cents = (key: string) => Math.round(Number(draft[key] || 0) * 100);
  const waiver = cents("voucher_amount") + cents("policy_waiver_amount") + cents("teacher_offset_amount");
  const due = cents("tuition_standard_amount") * (draft.billing_cycle_code === "year" ? 2 : 1);
  const base = cents("recruitment_base_amount");
  const total = base + cents("homeroom_fee_amount") + cents("teacher_fee_deduction_amount");
  return { ...editSnapshot.value, ...draft,
    waiver_total_amount: waiver / 100,
    tuition_due_amount: due / 100,
    tuition_arrears_amount: (due - waiver - cents("tuition_paid_amount")) / 100,
    recruitment_paid_amount: (base - cents("teacher_offset_amount")) / 100,
    recruitment_fee_amount: total / 100,
    actual_total_fee_amount: (total - cents("recruitment_deduction_amount")) / 100 };
});
const historyOpen = ref(false), historyLoading = ref(false), historyTeacher = ref(""), historyPage = ref(1), historyTotal = ref(0);
const historyRows = ref<Record<string, any>[]>([]), historyDetail = ref<Record<string, any>>(), legacyExportOpen = ref(false);
let historyNo = 0;
async function loadHistory() {
  const no = ++historyNo;
  if (!historyTeacher.value) { historyRows.value = []; historyTotal.value = 0; historyLoading.value = false; return; }
  historyLoading.value = true;
  try { const { data } = await listSettlements(historyTeacher.value, historyPage.value); if (no === historyNo) { historyRows.value = data.items; historyTotal.value = data.total; } }
  catch(e) { if (no === historyNo) { historyRows.value = []; historyTotal.value = 0; fail(e); } } finally { if (no === historyNo) historyLoading.value = false; }
}
function openHistory() { historyTeacher.value = query.teacher_id || (teachers.value.length === 1 ? teachers.value[0].value : ""); historyPage.value = 1; historyDetail.value = undefined; historyOpen.value = true; void loadHistory(); }
async function showHistory(row: Record<string, any>) { const teacher = historyTeacher.value; try { const { data } = await getSettlement(teacher, row.id); if (historyTeacher.value === teacher && historyOpen.value) historyDetail.value = data; } catch(e) { fail(e); } }
onMounted(initialize);
</script>

<template>
  <ReListPresentation><div class="list-page list-presentation-container">
    <PureTableBar title="招生核算" :columns="columns" table-key="admission-student-ledger-excel-v4" @refresh="load">
      <template #buttons>
        <el-button :disabled="!query.academic_year_id" @click="openHistory">历史月度核算</el-button>
        <ActionButton v-if="hasPerms('admission_settlement:export')" intent="download" :disabled="!query.academic_year_id || loading" :loading="exporting" @click="download">导出当前筛选</ActionButton>
      </template>
      <template #default="{ size, dynamicColumns }">
        <el-form class="list-filters erp-query-form" inline @submit.prevent="search">
          <el-form-item label="收费学年"><el-select v-model="query.academic_year_id" style="width: 180px" @change="changeYear"><el-option v-for="o in options.years" :key="o.value" :label="o.label" :value="o.value" /></el-select></el-form-item>
          <el-form-item label="招生老师"><el-select v-model="query.teacher_id" clearable style="width: 160px"><el-option v-for="o in teachers" :key="o.value" :label="o.label" :value="o.value" /></el-select></el-form-item>
          <el-form-item label="班级"><el-select v-model="query.class_id" clearable style="width: 190px"><el-option v-for="o in classes" :key="o.value" :label="o.label" :value="o.value" /></el-select></el-form-item>
          <el-form-item label="学生"><el-input v-model="query.keyword" clearable placeholder="姓名 / 学号 / 报名编号" /></el-form-item>
          <el-form-item label="在校状态"><el-select v-model="query.student_status_code" clearable style="width: 130px"><el-option v-for="o in options.dictionaries.edu_student_status || []" :key="o.value" :label="o.label" :value="o.value" /></el-select></el-form-item>
          <el-form-item label="学费状态"><el-select v-model="query.owing_only" style="width: 150px"><el-option label="全部" :value="false" /><el-option label="欠费" :value="true" /></el-select></el-form-item>
          <el-form-item><el-button type="primary" native-type="submit" :loading="loading">查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
        </el-form>
        <el-alert v-if="error" type="error" :title="error" :closable="false"><el-button link @click="initialize">重试</el-button></el-alert>
        <p class="ledger-context">当前筛选 {{ total }} 人，未登记 {{ summary.unregistered_count || 0 }} 人。欠费＝应收学费－减免抵扣－有效学费收款；负数表示多收。以招生登记为准。</p>
        <div class="erp-list-panel">
          <ReListTable engine="pure" :list-refresh="load" list-key="admission-ledger-excel-v4" :size="size" :data="rows" :columns="dynamicColumns" :loading="loading" row-key="party_id" stripe show-overflow-tooltip show-summary :summary-method="summaries" empty-text="所选学年暂无符合条件的学生">
            <template #student="{ row }"><span>{{ row.student_name }}</span><el-tag v-if="!row.id" size="small" type="info" class="ml-2">未登记</el-tag><div class="ledger-secondary">{{ row.student_no }}</div></template>
            <template #operation="{ row }"><el-button v-if="canSave" link type="primary" @click="edit(row)">{{ row.id ? '编辑' : '登记核算' }}</el-button></template>
          </ReListTable>
          <ListPagination v-model:current-page="query.page" v-model:page-size="query.page_size" :total="total" :disabled="loading" @current-change="load" @size-change="search" />
        </div>
      </template>
    </PureTableBar>

    <el-dialog v-model="editOpen" :title="`${draft.student_name || ''} · 本学年核算`" width="850px" :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving">
      <el-form ref="editForm" :model="draft" label-width="245px" :disabled="saving" class="ledger-edit-form">
        <el-form-item v-for="field in options.fields" :key="field.key" :label="field.label" :prop="field.editable ? field.key : undefined" :rules="field.editable && field.kind === 'amount' ? [{ required: true, message: '请填写金额', trigger: 'change' }] : []">
          <el-input-number v-if="field.kind === 'amount' && field.editable" v-model="draft[field.key]" :min="0" :max="100000000" :precision="2" :controls="false" />
          <el-radio-group v-else-if="field.kind === 'cycle'" v-model="draft.billing_cycle_code"><el-radio value="term">按期</el-radio><el-radio value="year">按年</el-radio></el-radio-group>
          <el-input v-else-if="field.kind === 'remark'" v-model="draft.remark" type="textarea" :rows="3" maxlength="2000" show-word-limit />
          <template v-else><span>{{ displayedValue(field, preview) }}</span><el-tag v-if="field.kind === 'amount'" size="small" type="info" class="ml-2">自动计算</el-tag></template>
          <span v-if="field.kind === 'amount'" class="ml-2">元</span>
        </el-form-item>
        <el-divider />
        <el-form-item label="收费学年"><span>{{ options.years.find(y => y.value === editAcademicYear)?.label }}</span></el-form-item>
        <el-form-item label="招生老师"><el-select v-model="draft.teacher_id" :clearable="options.can_manage"><el-option v-for="o in options.teachers.filter(t => t.org_id === editSnapshot?.org_id)" :key="o.value" :label="o.label" :value="o.value" /></el-select></el-form-item>
      </el-form>
      <template #footer><div class="erp-form-actions"><el-button :disabled="saving" @click="editOpen = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></div></template>
    </el-dialog>

    <el-dialog v-model="historyOpen" title="历史月度核算" width="900px">
      <el-form class="erp-query-form" inline><el-form-item label="招生老师"><el-select v-model="historyTeacher" @change="historyPage = 1; historyDetail = undefined; loadHistory()"><el-option v-for="o in options.teachers" :key="o.value" :label="o.label" :value="o.value" /></el-select></el-form-item><el-form-item><ActionButton v-if="hasPerms('admission_settlement:export')" intent="download" @click="legacyExportOpen = true">导出旧月度核算</ActionButton></el-form-item></el-form>
      <ReListTable :data="historyRows" v-loading="historyLoading"><el-table-column prop="period_start" label="核算月份" /><el-table-column prop="paid_count" label="结清人数" /><el-table-column prop="commission_amount" label="系统佣金" /><el-table-column prop="adjustment_amount" label="人工调整" /><el-table-column prop="total_amount" label="核算金额" /><el-table-column label="操作"><template #default="{ row }"><el-button link type="primary" @click="showHistory(row)">学生明细</el-button></template></el-table-column></ReListTable>
      <ListPagination v-model:current-page="historyPage" :page-size="10" :total="historyTotal" :disabled="historyLoading" @current-change="loadHistory" />
      <p class="ledger-context">旧月度核算保留原快照，不自动记作新年度台账的已付金额。</p>
      <ReListTable v-if="historyDetail" :data="historyDetail.rows"><el-table-column prop="student_no" label="报名编号/学号" /><el-table-column prop="student_name" label="姓名" /><el-table-column prop="paid_on" label="核算日期" /><el-table-column prop="tuition_reduction" label="申请减免" /><el-table-column prop="commission_amount" label="佣金" /></ReListTable>
    </el-dialog>
    <MonthlySettlementExportDialog v-if="legacyExportOpen" @closed="legacyExportOpen = false" />
  </div></ReListPresentation>
</template>

<style scoped>
.ledger-context { margin: 12px 0; color: var(--el-text-color-secondary); font-size: 13px; line-height: 1.6; }
.ledger-secondary { color: var(--el-text-color-secondary); font-size: 12px; margin-top: 4px; }
.ledger-edit-form { max-height: 65vh; overflow-y: auto; padding-right: 12px; }
</style>
