<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox, type FormInstance } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import {
  payrollOptions,
  listPayroll,
  generatePayroll,
  getPayroll,
  updatePayroll,
  recalculatePayroll,
  getPayrollRules,
  savePayrollRules
} from "@plugins/edu/web/src/api/eduHomeroomPayroll";
import type { PayrollRow } from "@plugins/edu/web/src/api/eduHomeroomPayroll";
import type { PerformanceOptions } from "@plugins/edu/web/src/api/eduHomeroomPerformance";
defineOptions({ name: "StuHomeroomEvalPayroll" });
const can = (action: string) => hasPerms(`homeroom_payroll:${action}`);
const money = (value: number | string) => Number(value).toFixed(2);
const fail = (e: unknown) =>
  e instanceof Error ? e.message : "操作失败，请重试";
const options = ref<PerformanceOptions>({
  organizations: [],
  classes: [],
  months: [],
  current_month: "",
  categories: []
});
const query = reactive({ month: "", class_id: "", grade: "", keyword: "" });
const rows = ref<PayrollRow[]>([]),
  loading = ref(false),
  error = ref("");
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true,
  pageSizes: [20, 50, 100]
});
const headerCellStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)"
};
const columns: TableColumnList = [
  { prop: "class_name", label: "班级", minWidth: 150 },
  { prop: "teacher", label: "班主任", minWidth: 120 },
  { label: "基本工资", slot: "base_salary", minWidth: 120 },
  { prop: "total", label: "绩效总分", width: 100 },
  { label: "排名", slot: "rank", width: 100 },
  { label: "档次", slot: "grade", width: 80 },
  { label: "绩效津贴", slot: "allowance", minWidth: 120 },
  { label: "其他费用", slot: "other_fee", minWidth: 120 },
  { label: "奖扣款", slot: "bonus", minWidth: 120 },
  { label: "应计", slot: "should_pay", minWidth: 120 },
  { label: "应计工资", slot: "actual_pay", minWidth: 120 },
  { label: "来源状态", slot: "source", width: 110 },
  { label: "操作", slot: "operation", fixed: "right", width: 240 }
];
let serial = 0;
async function refresh(reset = false) {
  if (!query.month) return;
  if (reset) pagination.currentPage = 1;
  const no = ++serial;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await listPayroll({
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    if (no === serial) {
      rows.value = data.items;
      pagination.total = data.total;
    }
  } catch (e) {
    if (no === serial) {
      rows.value = [];
      pagination.total = 0;
      error.value = fail(e);
    }
  } finally {
    if (no === serial) loading.value = false;
  }
}
async function initialize() {
  try {
    options.value = (await payrollOptions()).data;
    query.month ||= options.value.current_month;
    await refresh();
  } catch (e) {
    error.value = fail(e);
  }
}
function reset() {
  Object.assign(query, {
    month: options.value.current_month,
    class_id: "",
    grade: "",
    keyword: ""
  });
  void refresh(true);
}
function pageSize(value: number) {
  pagination.pageSize = value;
  void refresh(true);
}
function pageCurrent(value: number) {
  pagination.currentPage = value;
  void refresh();
}
const generateOpen = ref(false),
  generating = ref(false),
  generateForm = ref<FormInstance>();
const generateOrgs = ref<PerformanceOptions["organizations"]>([]);
const generateDraft = reactive({ org_id: "", month: "" });
async function openGenerate() {
  try {
    const { data } = await payrollOptions("generate");
    generateOrgs.value = data.organizations;
    Object.assign(generateDraft, {
      org_id:
        data.organizations.length === 1 ? data.organizations[0].value : "",
      month: query.month || data.current_month
    });
    generateOpen.value = true;
  } catch (e) {
    message(fail(e), { type: "error" });
  }
}
async function generate() {
  if (
    generating.value ||
    !(await generateForm.value?.validate().catch(() => false))
  )
    return;
  generating.value = true;
  try {
    const { data } = await generatePayroll({ ...generateDraft });
    message(`新增 ${data.created} 条，该学校当月共 ${data.total} 条`, {
      type: "success"
    });
    query.month = generateDraft.month;
    query.class_id = "";
    query.grade = "";
    generateOpen.value = false;
    await refresh(true);
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    generating.value = false;
  }
}
const editOpen = ref(false),
  saving = ref(false),
  editForm = ref<FormInstance>(),
  editSource = ref<PayrollRow>();
const editDraft = reactive({
  id: "",
  other_fee: 0,
  bonus: 0,
  remark: "",
  expected_version: 1
});
const preview = computed(
  () =>
    (editSource.value?.base_salary || 0) +
    (editSource.value?.allowance || 0) +
    editDraft.other_fee +
    editDraft.bonus
);
function edit(row: PayrollRow) {
  editSource.value = row;
  Object.assign(editDraft, {
    id: row.id,
    other_fee: row.other_fee,
    bonus: row.bonus,
    remark: row.remark,
    expected_version: row.version
  });
  editOpen.value = true;
}
async function save() {
  if (saving.value || !(await editForm.value?.validate().catch(() => false)))
    return;
  saving.value = true;
  try {
    const { id, ...data } = editDraft;
    await updatePayroll(id, data);
    editOpen.value = false;
    message("人工费用已保存并重新合计", { type: "success" });
    await refresh();
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    saving.value = false;
  }
}
const detailOpen = ref(false),
  detail = ref<PayrollRow>();
let detailSerial = 0;
async function showDetail(row: PayrollRow) {
  const no = ++detailSerial;
  try {
    const { data } = await getPayroll(row.id);
    if (no === detailSerial) {
      detail.value = data;
      detailOpen.value = true;
    }
  } catch (e) {
    message(fail(e), { type: "error" });
  }
}
const recalculating = ref("");
async function recalculate(row: PayrollRow) {
  if (recalculating.value) return;
  try {
    await ElMessageBox.confirm(
      "同步同月基本工资、绩效档次和最新津贴设置，重新核算工资？人工填写的其他费用、奖扣款和备注会保留。",
      "重新核算",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning"
      }
    );
    recalculating.value = row.id;
    await recalculatePayroll(row.id, row.version);
    message("已同步来源并重新核算", { type: "success" });
    await refresh();
  } catch (e) {
    if (e !== "cancel" && e !== "close") message(fail(e), { type: "error" });
  } finally {
    recalculating.value = "";
  }
}
const rulesOpen = ref(false),
  rulesLoading = ref(false),
  rulesSaving = ref(false),
  rulesForm = ref<FormInstance>();
const ruleOrgs = ref<PerformanceOptions["organizations"]>([]);
const ruleDraft = reactive({
  org_id: "",
  category_code: "full_time_first",
  a_amount: 1300,
  b_amount: 1000,
  c_amount: 700,
  expected_version: 0
});
let ruleSerial = 0;
async function loadRule() {
  const no = ++ruleSerial;
  rulesLoading.value = true;
  try {
    if (!ruleDraft.org_id) return;
    const { data } = await getPayrollRules(ruleDraft.org_id, ruleDraft.category_code);
    if (no === ruleSerial)
      Object.assign(ruleDraft, {
        a_amount: Number(data.a_amount),
        b_amount: Number(data.b_amount),
        c_amount: Number(data.c_amount),
        expected_version: data.version
      });
  } catch (e) {
    if (no === ruleSerial) {
      ruleDraft.org_id = "";
      message(fail(e), { type: "error" });
    }
  } finally {
    if (no === ruleSerial) rulesLoading.value = false;
  }
}
async function openRules() {
  try {
    const { data } = await payrollOptions("rules");
    ruleOrgs.value = data.organizations;
    Object.assign(ruleDraft, {
      org_id:
        data.organizations.length === 1 ? data.organizations[0].value : "",
      a_amount: 1300,
      b_amount: 1000,
      c_amount: 700,
      expected_version: 0
    });
    rulesOpen.value = true;
    await loadRule();
  } catch (e) {
    message(fail(e), { type: "error" });
  }
}
async function saveRules() {
  if (
    rulesLoading.value ||
    rulesSaving.value ||
    !(await rulesForm.value?.validate().catch(() => false))
  )
    return;
  rulesSaving.value = true;
  try {
    await savePayrollRules({ ...ruleDraft });
    rulesOpen.value = false;
    message("津贴设置已保存；已有工资记录请点击重新核算", { type: "success" });
    await refresh();
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    rulesSaving.value = false;
  }
}
const required = (label: string) => [
  { required: true, message: `请填写${label}`, trigger: "change" }
];
const moneyColumns = [
  "base_salary",
  "allowance",
  "other_fee",
  "bonus",
  "should_pay",
  "actual_pay"
] as const;
onMounted(initialize);
</script>
<template>
  <ReListPresentation>
  <div class="payroll-page list-page list-presentation-container">
    <PureTableBar
      title="班主任工资核算"
      :columns="columns"
      table-key="student-homeroom-payroll"
      @refresh="refresh()"
    >
      <template #buttons
        ><el-button data-action="edit" v-if="can('rules')" @click="openRules"
          >绩效津贴设置</el-button
        ><el-button data-action="primary" v-if="can('generate')" type="primary" @click="openGenerate"
          >生成月度工资</el-button
        ></template
      >
      <template v-slot="{ size, dynamicColumns }">
        <el-form
          inline
          :model="query"
          class="search-form list-filters"
          @submit.prevent="refresh(true)"
        >
          <el-form-item label="月份"
            ><el-date-picker
              v-model="query.month"
              type="month"
              value-format="YYYY-MM"
              :clearable="false"
              style="width: 150px"
          /></el-form-item>
          <el-form-item label="班级"
            ><el-select
              v-model="query.class_id"
              clearable
              filterable
              style="width: 180px"
              ><el-option
                v-for="c in options.classes"
                :key="c.value"
                :label="c.label"
                :value="c.value" /></el-select
          ></el-form-item>
          <el-form-item label="档次"
            ><el-select v-model="query.grade" clearable style="width: 100px"
              ><el-option
                v-for="g in ['A', 'B', 'C']"
                :key="g"
                :label="g"
                :value="g" /></el-select
          ></el-form-item>
          <el-form-item label="关键字"
            ><el-input
              v-model="query.keyword"
              placeholder="请输入班级 / 班主任"
              clearable
              style="width: 180px"
          /></el-form-item>
          <el-form-item
            ><el-button
              data-list-query="search"
              type="primary"
              native-type="submit"
              >查询</el-button
            ><el-button data-list-query="reset" @click="reset"
              >重置</el-button
            ></el-form-item
          >
        </el-form>
        <p class="hint">
          工资合计＝基本工资＋绩效津贴＋其他费用＋奖扣款。基本工资和档次取同月已生成的核算与绩效数据；其他费用、奖扣款手动输入，正数增加、负数扣减。来源或津贴设置变更后，点击重新核算同步。
        </p>
        <el-alert v-if="error" :title="error" type="error" :closable="false"
          ><el-button data-action="primary" link @click="initialize">重试</el-button></el-alert
        >
        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="refresh"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          :size="size"
          :data="rows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="size === 'small'"
          :header-cell-style="headerCellStyle"
          empty-text="暂无工资记录，请先生成对应月份"
          @page-size-change="pageSize"
          @page-current-change="pageCurrent"
        >
          <template
            v-for="field in moneyColumns"
            :key="field"
            #[field]="{ row }"
            ><span :class="field === 'bonus' && row.bonus < 0 ? 'minus' : ''">{{
              money(row[field])
            }}</span></template
          >
          <template #rank="{ row }"
            >{{ row.rank }} / {{ row.cohort_count }}</template
          >
          <template #grade="{ row }"
            ><el-tag
              effect="plain"
              :type="
                row.grade === 'A'
                  ? 'success'
                  : row.grade === 'C'
                    ? 'warning'
                    : 'info'
              "
              >{{ row.grade }}</el-tag
            ></template
          >
          <template #source="{ row }"
            ><el-tag
              effect="plain"
              :type="row.source_status === '已同步' ? 'success' : 'warning'"
              >{{ row.source_status }}</el-tag
            ></template
          >
          <template #operation="{ row }"
            ><el-button
              data-action="view"
              v-if="can('detail')"
              link
              type="primary"
              @click="showDetail(row)"
              >详情</el-button
            ><el-button
              data-list-action="edit"
              v-if="can('update')"
              link
              type="primary"
              @click="edit(row)"
              >修改</el-button
            ><el-button
              data-action="warning"
              v-if="can('recalculate')"
              link
              type="primary"
              :loading="recalculating === row.id"
              @click="recalculate(row)"
              >重新核算</el-button
            ></template
          >
        </ReListTable>
      </template>
    </PureTableBar>
    <el-dialog
      v-model="generateOpen"
      title="生成月度工资"
      width="460px"
      :close-on-click-modal="false"
      :show-close="!generating"
      :close-on-press-escape="!generating"
    >
      <el-form
        ref="generateForm"
        :model="generateDraft"
        label-width="90px"
        :disabled="generating"
      >
        <el-form-item
          v-if="generateOrgs.length !== 1"
          label="学校"
          prop="org_id"
          :rules="required('学校')"
          ><el-select v-model="generateDraft.org_id"
            ><el-option
              v-for="o in generateOrgs"
              :key="o.value"
              :label="o.label"
              :value="o.value" /></el-select
        ></el-form-item>
        <el-form-item label="月份" prop="month" :rules="required('月份')"
          ><el-date-picker
            v-model="generateDraft.month"
            type="month"
            value-format="YYYY-MM"
        /></el-form-item>
      </el-form>
      <p class="hint">
        请先生成同月绩效考核和基本工资核算。其他费用、奖扣款初始为0，之后可修改；重复生成只补充缺少的班级，不覆盖已有工资。
      </p>
      <template #footer
        ><el-button data-action="neutral" :disabled="generating" @click="generateOpen = false"
          >取消</el-button
        ><el-button data-action="primary" type="primary" :loading="generating" @click="generate"
          >生成</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      v-model="editOpen"
      title="修改人工费用"
      width="540px"
      :close-on-click-modal="false"
      :show-close="!saving"
      :close-on-press-escape="!saving"
    >
      <el-descriptions v-if="editSource" :column="2" border
        ><el-descriptions-item label="基本工资"
          >{{ money(editSource.base_salary) }} 元</el-descriptions-item
        ><el-descriptions-item label="档次 / 津贴"
          >{{ editSource.grade }} /
          {{ money(editSource.allowance) }} 元</el-descriptions-item
        ></el-descriptions
      >
      <el-form
        ref="editForm"
        :model="editDraft"
        label-width="100px"
        :disabled="saving"
        class="edit-form"
      >
        <el-form-item
          label="其他费用"
          prop="other_fee"
          :rules="required('其他费用')"
          ><el-input-number
            v-model="editDraft.other_fee"
            :min="-10000000"
            :max="10000000"
            :precision="2"
          />
          元</el-form-item
        >
        <el-form-item label="奖扣款" prop="bonus" :rules="required('奖扣款')"
          ><el-input-number
            v-model="editDraft.bonus"
            :min="-10000000"
            :max="10000000"
            :precision="2"
          />
          元</el-form-item
        >
        <el-form-item label="备注"
          ><el-input
            v-model="editDraft.remark"
            type="textarea"
            :rows="3"
            maxlength="5000"
            show-word-limit
        /></el-form-item>
      </el-form>
      <p class="hint">
        两项均可填正数或负数，奖扣款正数为奖励、负数为扣款。基本工资、档次和津贴由系统来源决定。
      </p>
      <el-descriptions :column="1" border
        ><el-descriptions-item label="工资合计"
          >{{ money(preview) }} 元</el-descriptions-item
        ></el-descriptions
      >
      <template #footer
        ><el-button data-action="neutral" :disabled="saving" @click="editOpen = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="save"
          >保存</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      v-model="rulesOpen"
      title="档次与绩效津贴对应"
      width="500px"
      :close-on-click-modal="false"
      :show-close="!rulesSaving"
      :close-on-press-escape="!rulesSaving"
    >
      <p>仅保存当前类别的准则，其他类别独立配置。</p>
      <el-form
        ref="rulesForm"
        v-loading="rulesLoading"
        :model="ruleDraft"
        label-width="100px"
        :disabled="rulesSaving || rulesLoading"
      >
        <el-form-item
          v-if="ruleOrgs.length !== 1"
          label="学校"
          prop="org_id"
          :rules="required('学校')"
          ><el-select v-model="ruleDraft.org_id" @change="loadRule"
            ><el-option
              v-for="o in ruleOrgs"
              :key="o.value"
              :label="o.label"
              :value="o.value" /></el-select
        ></el-form-item>
        <el-form-item label="班主任类别" prop="category_code" :rules="required('班主任类别')">
          <el-select v-model="ruleDraft.category_code" @change="loadRule" style="width: 100%">
            <el-option v-for="c in options.categories.filter(item => item.value !== 'unassigned')"
              :key="c.value" :label="c.label" :value="c.value" />
          </el-select>
        </el-form-item>
        <el-form-item
          label="A档津贴"
          prop="a_amount"
          :rules="required('A档津贴')"
          ><el-input-number
            v-model="ruleDraft.a_amount"
            :min="0"
            :max="10000000"
            :precision="2"
          />
          元</el-form-item
        >
        <el-form-item
          label="B档津贴"
          prop="b_amount"
          :rules="required('B档津贴')"
          ><el-input-number
            v-model="ruleDraft.b_amount"
            :min="0"
            :max="10000000"
            :precision="2"
          />
          元</el-form-item
        >
        <el-form-item
          label="C档津贴"
          prop="c_amount"
          :rules="required('C档津贴')"
          ><el-input-number
            v-model="ruleDraft.c_amount"
            :min="0"
            :max="10000000"
            :precision="2"
          />
          元</el-form-item
        >
      </el-form>
      <p class="hint">
        未单独配置的类别沿用原通用准则，无原准则时默认 A 1300、B 1000、C 700
        元。保存后用于该类别新生成的工资；已有记录点击重新核算应用新津贴。
      </p>
      <template #footer
        ><el-button data-action="neutral" :disabled="rulesSaving || rulesLoading" @click="rulesOpen = false"
          >取消</el-button
        ><el-button
          data-action="primary"
          type="primary"
          :loading="rulesSaving"
          :disabled="rulesLoading || !ruleDraft.org_id"
          @click="saveRules"
          >保存设置</el-button
        ></template
      >
    </el-dialog>
    <el-dialog v-model="detailOpen" title="班主任工资核算详情" width="680px">
      <el-descriptions v-if="detail" :column="2" border>
        <el-descriptions-item label="月份">{{
          detail.month
        }}</el-descriptions-item
        ><el-descriptions-item label="班级">{{
          detail.class_name
        }}</el-descriptions-item>
        <el-descriptions-item label="班主任">{{
          detail.teacher
        }}</el-descriptions-item
        ><el-descriptions-item label="类别">{{
          detail.category_label
        }}</el-descriptions-item>
        <el-descriptions-item label="基本工资"
          >{{ money(detail.base_salary) }} 元</el-descriptions-item
        ><el-descriptions-item label="基本工资版本">{{
          detail.salary_version
        }}</el-descriptions-item>
        <el-descriptions-item label="绩效分数">{{
          detail.total
        }}</el-descriptions-item
        ><el-descriptions-item label="排名 / 档次"
          >{{ detail.rank }} / {{ detail.cohort_count }}（{{
            detail.grade
          }}）</el-descriptions-item
        >
        <el-descriptions-item label="绩效津贴"
          >{{ money(detail.allowance) }} 元</el-descriptions-item
        ><el-descriptions-item label="津贴设置版本">{{
          detail.rule_snapshot.version
        }}</el-descriptions-item>
        <el-descriptions-item label="其他费用"
          >{{ money(detail.other_fee) }} 元</el-descriptions-item
        ><el-descriptions-item label="奖扣款"
          >{{ money(detail.bonus) }} 元</el-descriptions-item
        >
        <el-descriptions-item label="工资合计" :span="2"
          >{{ money(detail.base_salary) }}＋{{ money(detail.allowance) }}＋{{
            money(detail.other_fee)
          }}＋{{ money(detail.bonus) }}＝{{
            money(detail.should_pay)
          }}
          元</el-descriptions-item
        >
        <el-descriptions-item label="来源状态">{{
          detail.source_status
        }}</el-descriptions-item
        ><el-descriptions-item label="来源同步时间">{{
          detail.calculated_at
        }}</el-descriptions-item>
        <el-descriptions-item label="备注" :span="2">{{
          detail.remark || "—"
        }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>
<style scoped>
.payroll-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.edit-form {
  margin-top: 20px;
}

.hint {
  margin: 0 0 12px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.minus {
  color: var(--el-color-danger);
}
</style>
