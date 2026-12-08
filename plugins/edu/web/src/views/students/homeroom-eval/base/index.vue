<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox, type FormInstance } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import {
  salaryOptions,
  listSalary,
  generateSalary,
  getSalary,
  updateSalary,
  recalculateSalary,
  getSalaryRules,
  saveSalaryRules
} from "@plugins/edu/web/src/api/eduHomeroomSalary";
import type { SalaryRow } from "@plugins/edu/web/src/api/eduHomeroomSalary";
import type { PerformanceOptions } from "@plugins/edu/web/src/api/eduHomeroomPerformance";
defineOptions({ name: "StuHomeroomEvalBase" });
const can = (action: string) => hasPerms(`homeroom_salary:${action}`);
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
const query = reactive({ month: "", class_id: "", category: "", keyword: "" });
const rows = ref<SalaryRow[]>([]),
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
  { prop: "category_label", label: "类别", minWidth: 160 },
  { prop: "class_name", label: "班级", minWidth: 150 },
  { prop: "teacher", label: "班主任", minWidth: 120 },
  { prop: "class_size", label: "班级总人数", width: 110 },
  { prop: "enrolled", label: "在校人数", width: 100 },
  { prop: "work_study", label: "勤工俭学人数", width: 120 },
  { label: "班级管理费", slot: "class_fee", minWidth: 130 },
  { label: "学生管理费", slot: "student_fee", minWidth: 130 },
  { label: "基本工资", slot: "base_fee", minWidth: 130 },
  { label: "操作", slot: "operation", fixed: "right", width: 230 }
];
let serial = 0;
async function refresh(reset = false) {
  if (!query.month) return;
  if (reset) pagination.currentPage = 1;
  const no = ++serial;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await listSalary({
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
    options.value = (await salaryOptions()).data;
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
    category: "",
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
    const { data } = await salaryOptions("generate");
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
    const { data } = await generateSalary({ ...generateDraft });
    message(`新增 ${data.created} 条，该学校当月共 ${data.total} 条`, {
      type: "success"
    });
    query.month = generateDraft.month;
    query.class_id = "";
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
  editForm = ref<FormInstance>();
const editDraft = reactive({
  id: "",
  class_size: 0,
  enrolled: 0,
  work_study: 0,
  remark: "",
  expected_version: 1
});
const editRule = ref<SalaryRow["rule_snapshot"]>();
const preview = computed(() => {
  const r = editRule.value;
  if (!r) return { classFee: 0, studentFee: 0, total: 0 };
  const classFee =
    Number(r.minimum_fee) +
    Math.max(0, editDraft.enrolled - r.threshold) * Number(r.extra_rate);
  const studentFee = editDraft.work_study * Number(r.student_rate);
  return { classFee, studentFee, total: classFee + studentFee };
});
function edit(row: SalaryRow) {
  Object.assign(editDraft, {
    id: row.id,
    class_size: row.class_size,
    enrolled: row.enrolled,
    work_study: row.work_study,
    remark: row.remark,
    expected_version: row.version
  });
  editRule.value = row.rule_snapshot;
  editOpen.value = true;
}
async function save() {
  if (saving.value || !(await editForm.value?.validate().catch(() => false)))
    return;
  if (editDraft.enrolled > editDraft.class_size) {
    message("在校人数不能超过班级总人数", { type: "warning" });
    return;
  }
  if (editDraft.work_study > editDraft.enrolled) {
    message("勤工俭学人数不能超过在校人数", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const { id, ...data } = editDraft;
    await updateSalary(id, data);
    editOpen.value = false;
    message("已保存并核算", { type: "success" });
    await refresh();
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    saving.value = false;
  }
}
const detailOpen = ref(false),
  detail = ref<SalaryRow>();
let detailSerial = 0;
async function showDetail(row: SalaryRow) {
  const no = ++detailSerial;
  try {
    const { data } = await getSalary(row.id);
    if (no === detailSerial) {
      detail.value = data;
      detailOpen.value = true;
    }
  } catch (e) {
    message(fail(e), { type: "error" });
  }
}
const recalculating = ref("");
async function recalculate(row: SalaryRow) {
  if (recalculating.value) return;
  try {
    await ElMessageBox.confirm(
      "按该记录已核实的人数和最新计算准则重新核算？人数保持不变。",
      "重新核算",
      {
        confirmButtonClass: "app-button-warning",
        type: "warning"
      }
    );
    recalculating.value = row.id;
    await recalculateSalary(row.id, row.version);
    message("已按最新准则核算", { type: "success" });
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
  threshold: 40,
  minimum_fee: 3600,
  extra_rate: 60,
  student_rate: 20,
  expected_version: 0
});
let ruleSerial = 0;
async function loadRule() {
  const no = ++ruleSerial;
  rulesLoading.value = true;
  try {
    if (!ruleDraft.org_id) return;
    const { data } = await getSalaryRules(ruleDraft.org_id, ruleDraft.category_code);
    if (no === ruleSerial)
      Object.assign(ruleDraft, {
        threshold: data.threshold,
        minimum_fee: Number(data.minimum_fee),
        extra_rate: Number(data.extra_rate),
        student_rate: Number(data.student_rate),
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
    const { data } = await salaryOptions("rules");
    ruleOrgs.value = data.organizations;
    Object.assign(ruleDraft, {
      org_id:
        data.organizations.length === 1 ? data.organizations[0].value : "",
      threshold: 40,
      minimum_fee: 3600,
      extra_rate: 60,
      student_rate: 20,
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
    await saveSalaryRules({ ...ruleDraft });
    rulesOpen.value = false;
    message("准则已保存；已有记录需点击重新核算后生效", { type: "success" });
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    rulesSaving.value = false;
  }
}
const required = (label: string) => [
  { required: true, message: `请填写${label}`, trigger: "change" }
];
onMounted(initialize);
</script>
<template>
  <ReListPresentation>
  <div class="salary-page list-page list-presentation-container">
    <PureTableBar
      title="基本工资核算"
      :columns="columns"
      table-key="student-homeroom-salary"
      @refresh="refresh()"
    >
      <template #buttons
        ><el-button data-action="neutral" v-if="can('rules')" @click="openRules">计算准则</el-button
        ><el-button data-action="primary" v-if="can('generate')" type="primary" @click="openGenerate"
          >生成月度核算</el-button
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
          <el-form-item label="类别"
            ><el-select v-model="query.category" clearable style="width: 190px"
              ><el-option
                v-for="c in options.categories"
                :key="c.value"
                :label="c.label"
                :value="c.value" /></el-select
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
          基本工资＝班级管理费＋学生管理费。生成时按统计日在班学生计数：班级总人数为在班人数，在校人数为在籍人数（含勤工俭学），勤工俭学人数为其中档案标记「勤工俭学」的人数。学生管理费按勤工俭学人数另加，金额填差额即可。核算时仍可手动调整三项人数。修改准则后，已有记录需重新核算。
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
          empty-text="暂无核算记录，请先生成对应月份"
          @page-size-change="pageSize"
          @page-current-change="pageCurrent"
        >
          <template #class_fee="{ row }">{{
            money(row.class_manage_fee)
          }}</template
          ><template #student_fee="{ row }">{{
            money(row.student_manage_fee)
          }}</template
          ><template #base_fee="{ row }">{{ money(row.base_salary) }}</template>
          <template #operation="{ row }"
            ><el-button
              data-action="view"
              v-if="can('detail')"
              link
              type="primary"
              @click="showDetail(row)"
              >详情</el-button
            ><el-button
              data-action="primary"
              v-if="can('update')"
              link
              type="primary"
              @click="edit(row)"
              >核算</el-button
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
      title="生成月度基本工资核算"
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
        按当月班主任任职生成班级名单。历史月份按月末、当月按生成当天统计人数。重复生成只补充缺少的班级，保留人工核算结果。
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
      title="核实人数并计算基本工资"
      width="540px"
      :close-on-click-modal="false"
      :show-close="!saving"
      :close-on-press-escape="!saving"
    >
      <el-form
        ref="editForm"
        :model="editDraft"
        label-width="120px"
        :disabled="saving"
      >
        <el-form-item
          label="班级总人数"
          prop="class_size"
          :rules="required('班级总人数')"
          ><el-input-number
            v-model="editDraft.class_size"
            :min="0"
            :max="10000"
            :precision="0"
        /></el-form-item>
        <el-form-item
          label="在校人数"
          prop="enrolled"
          :rules="required('在校人数')"
          ><el-input-number
            v-model="editDraft.enrolled"
            :min="0"
            :max="10000"
            :precision="0"
        /></el-form-item>
        <el-form-item
          label="勤工俭学人数"
          prop="work_study"
          :rules="required('勤工俭学人数')"
          ><el-input-number
            v-model="editDraft.work_study"
            :min="0"
            :max="10000"
            :precision="0"
        /></el-form-item>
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
        在校人数包含勤工俭学，且不能超过班级总人数；勤工俭学人数不能超过在校人数。学生管理费是另加的差额。按本条记录保存的准则计算，如需套用最新准则请点击重新核算。
      </p>
      <el-descriptions :column="1" border
        ><el-descriptions-item label="班级管理费"
          >{{ money(preview.classFee) }} 元</el-descriptions-item
        ><el-descriptions-item label="学生管理费"
          >{{ money(preview.studentFee) }} 元</el-descriptions-item
        ><el-descriptions-item label="基本工资"
          >{{ money(preview.total) }} 元</el-descriptions-item
        ></el-descriptions
      >
      <template #footer
        ><el-button data-action="neutral" :disabled="saving" @click="editOpen = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="save"
          >保存并核算</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      v-model="rulesOpen"
      title="基本工资计算准则"
      width="560px"
      :close-on-click-modal="false"
      :show-close="!rulesSaving"
      :close-on-press-escape="!rulesSaving"
    >
      <p>仅保存当前类别的准则，其他类别独立配置。</p>
      <el-form
        ref="rulesForm"
        v-loading="rulesLoading"
        :model="ruleDraft"
        label-width="150px"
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
          label="基础人数"
          prop="threshold"
          :rules="required('基础人数')"
          ><el-input-number
            v-model="ruleDraft.threshold"
            :min="0"
            :max="10000"
            :precision="0"
          />
          人</el-form-item
        >
        <el-form-item
          label="最低班级管理费"
          prop="minimum_fee"
          :rules="required('最低班级管理费')"
          ><el-input-number
            v-model="ruleDraft.minimum_fee"
            :min="0"
            :max="10000000"
            :precision="2"
          />
          元</el-form-item
        >
        <el-form-item
          label="超额每人金额"
          prop="extra_rate"
          :rules="required('超额每人金额')"
          ><el-input-number
            v-model="ruleDraft.extra_rate"
            :min="0"
            :max="100000"
            :precision="2"
          />
          元/人</el-form-item
        >
        <el-form-item
          label="勤工学生管理费"
          prop="student_rate"
          :rules="required('勤工学生管理费')"
          ><el-input-number
            v-model="ruleDraft.student_rate"
            :min="0"
            :max="100000"
            :precision="2"
          />
          元/人</el-form-item
        >
      </el-form>
      <p class="hint">
        班级管理费＝{{ ruleDraft.minimum_fee }}＋max(在校人数－{{
          ruleDraft.threshold
        }}，0)×{{ ruleDraft.extra_rate }}；学生管理费＝勤工俭学人数×{{
          ruleDraft.student_rate
        }}。在校人数已含勤工俭学，这里的每人金额填差额。已有月份保留原准则，重新核算后才应用最新准则。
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
          >保存准则</el-button
        ></template
      >
    </el-dialog>
    <el-dialog v-model="detailOpen" title="基本工资核算详情" width="640px">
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
        <el-descriptions-item label="初始人数统计日">{{
          detail.count_date
        }}</el-descriptions-item
        ><el-descriptions-item label="班级总人数">{{
          detail.class_size
        }}</el-descriptions-item>
        <el-descriptions-item label="在校人数">{{
          detail.enrolled
        }}</el-descriptions-item
        ><el-descriptions-item label="勤工俭学人数">{{
          detail.work_study
        }}</el-descriptions-item>
        <el-descriptions-item label="班级管理费" :span="2"
          >{{ detail.rule_snapshot.minimum_fee }}＋max({{ detail.enrolled }}－{{
            detail.rule_snapshot.threshold
          }}，0)×{{ detail.rule_snapshot.extra_rate }}＝{{
            money(detail.class_manage_fee)
          }}
          元</el-descriptions-item
        >
        <el-descriptions-item label="学生管理费" :span="2"
          >{{ detail.work_study }}×{{ detail.rule_snapshot.student_rate }}＝{{
            money(detail.student_manage_fee)
          }}
          元</el-descriptions-item
        >
        <el-descriptions-item label="基本工资" :span="2"
          >{{ money(detail.class_manage_fee) }}＋{{
            money(detail.student_manage_fee)
          }}＝{{ money(detail.base_salary) }} 元</el-descriptions-item
        >
        <el-descriptions-item label="备注" :span="2">{{
          detail.remark || "—"
        }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>
<style scoped>
.salary-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.hint {
  margin: 0 0 12px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}
</style>
