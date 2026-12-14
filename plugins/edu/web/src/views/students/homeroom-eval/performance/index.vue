<script setup lang="ts">
import { ref, reactive, computed, onMounted } from "vue";
import type { FormInstance } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import {
  performanceOptions,
  listPerformance,
  generatePerformance,
  detailPerformance,
  updatePerformance,
  getPerformanceRules,
  savePerformanceRules
} from "@plugins/edu/web/src/api/eduHomeroomPerformance";
import type {
  PerformanceRow,
  PerformanceDetail,
  PerformanceOptions
} from "@plugins/edu/web/src/api/eduHomeroomPerformance";
defineOptions({ name: "StuHomeroomEvalOverview" });
const options = ref<PerformanceOptions>({
  organizations: [],
  classes: [],
  months: [],
  current_month: "",
  categories: []
});
const query = reactive({
  month: "",
  org_id: "",
  class_id: "",
  category: "",
  grade: "",
  keyword: ""
});
const page = ref(1),
  size = ref(20),
  total = ref(0),
  rows = ref<PerformanceRow[]>([]);
const pagination = computed(() => ({
  total: total.value,
  pageSize: size.value,
  currentPage: page.value,
  background: true,
  pageSizes: [20, 50, 100]
}));
const columns: TableColumnList = [
  { prop: "class_name", label: "班级", minWidth: 140 },
  { prop: "teacher", label: "班主任", minWidth: 120 },
  { prop: "category_label", label: "班主任类别", minWidth: 180 },
  { prop: "quant_score", label: "量化得分（60%）", minWidth: 150 },
  { prop: "routine_score", label: "常规得分（40%）", minWidth: 150 },
  { prop: "total", label: "总分", width: 90 },
  { label: "排名", slot: "rank", width: 100 },
  { prop: "grade", label: "档次", width: 70 },
  ...(hasPerms("homeroom_performance:detail") ||
  hasPerms("homeroom_performance:update")
    ? [
        {
          label: "操作",
          slot: "operation",
          width: 180,
          fixed: "right" as const
        }
      ]
    : [])
];
const headerCellStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)"
};
function resetQuery() {
  Object.assign(query, {
    month: options.value.current_month,
    org_id: "",
    class_id: "",
    category: "",
    grade: "",
    keyword: ""
  });
  void load(true);
}
function onPageSizeChange(value: number) {
  size.value = value;
  void load(true);
}
function onPageCurrentChange(value: number) {
  page.value = value;
  void load();
}
const loading = ref(false),
  error = ref("");
let request = 0;
const classes = computed(() =>
  options.value.classes.filter(c => !query.org_id || c.org_id === query.org_id)
);
const fail = (e: unknown) =>
  e instanceof Error ? e.message : "操作失败，请重试";
async function load(reset = false) {
  if (!query.month) return;
  if (reset) page.value = 1;
  const serial = ++request;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await listPerformance({
      ...query,
      page: page.value,
      page_size: size.value
    });
    if (serial !== request) return;
    rows.value = data.items;
    total.value = data.total;
  } catch (e) {
    if (serial === request) {
      rows.value = [];
      total.value = 0;
      error.value = fail(e);
    }
  } finally {
    if (serial === request) loading.value = false;
  }
}
async function initialize() {
  try {
    options.value = (await performanceOptions()).data;
    query.month ||= options.value.current_month;
    await load();
  } catch (e) {
    error.value = fail(e);
  }
}
const generateOpen = ref(false),
  generating = ref(false),
  generateForm = ref<FormInstance>();
const generateOrgs = ref<PerformanceOptions["organizations"]>([]);
const generateDraft = reactive({ org_id: "", month: "" });
const generateRules = {
  org_id: [{ required: true, message: "请选择组织", trigger: "change" }],
  month: [{ required: true, message: "请选择考核月份", trigger: "change" }]
};
async function openGenerate() {
  try {
    const data = (await performanceOptions("generate")).data;
    generateOrgs.value = data.organizations;
    generateDraft.org_id = data.organizations.some(
      o => o.value === query.org_id
    )
      ? query.org_id
      : data.organizations.length === 1
        ? data.organizations[0].value
        : "";
    generateDraft.month = query.month || data.current_month;
    generateOpen.value = true;
  } catch (e) {
    message(fail(e), { type: "error" });
  }
}
async function generate() {
  if (!(await generateForm.value?.validate().catch(() => false))) return;
  generating.value = true;
  try {
    const { data } = await generatePerformance({ ...generateDraft });
    message(`本次新增 ${data.created} 条，该组织当月共 ${data.total} 条`, {
      type: "success"
    });
    query.month = generateDraft.month;
    query.org_id = generateDraft.org_id;
    query.class_id = "";
    generateOpen.value = false;
    await load(true);
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    generating.value = false;
  }
}
const detail = ref<PerformanceDetail>(),
  detailOpen = ref(false),
  detailLoading = ref(false);
let detailSerial = 0;
async function showDetail(row: PerformanceRow) {
  const serial = ++detailSerial;
  detail.value = undefined;
  detailOpen.value = true;
  detailLoading.value = true;
  try {
    const { data } = await detailPerformance(row.id);
    if (serial === detailSerial) detail.value = data;
  } catch (e) {
    if (serial === detailSerial) {
      detailOpen.value = false;
      message(fail(e), { type: "error" });
    }
  } finally {
    if (serial === detailSerial) detailLoading.value = false;
  }
}
const editOpen = ref(false),
  saving = ref(false),
  editForm = ref<FormInstance>();
const editDraft = reactive({
  id: "",
  remark: "",
  expected_version: 1
});
function edit(row: PerformanceRow) {
  Object.assign(editDraft, {
    id: row.id,
    remark: row.remark,
    expected_version: row.version
  });
  editOpen.value = true;
}
async function save() {
  if (!(await editForm.value?.validate().catch(() => false))) return;
  saving.value = true;
  try {
    await updatePerformance(editDraft.id, {
      remark: editDraft.remark,
      expected_version: editDraft.expected_version
    });
    editOpen.value = false;
    message("已保存", { type: "success" });
    await load();
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    saving.value = false;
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
  a_count: 2,
  c_count: 2,
  expected_version: 0
});
let ruleSerial = 0;
const required = (label: string) => [
  { required: true, message: `请填写${label}`, trigger: "change" }
];
async function loadRule() {
  const no = ++ruleSerial;
  rulesLoading.value = true;
  try {
    if (!ruleDraft.org_id) return;
    const { data } = await getPerformanceRules(ruleDraft.org_id, ruleDraft.category_code);
    if (no === ruleSerial)
      Object.assign(ruleDraft, {
        a_count: data.a_count,
        c_count: data.c_count,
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
    const { data } = await performanceOptions("rules");
    ruleOrgs.value = data.organizations;
    Object.assign(ruleDraft, {
      org_id:
        data.organizations.length === 1 ? data.organizations[0].value : "",
      a_count: 2,
      c_count: 2,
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
    await savePerformanceRules({ ...ruleDraft });
    rulesOpen.value = false;
    message("考核准则已保存", { type: "success" });
    await load();
  } catch (e) {
    message(fail(e), { type: "error" });
  } finally {
    rulesSaving.value = false;
  }
}
onMounted(initialize);
</script>
<template>
  <ReListPresentation>
  <div class="performance-page list-page list-presentation-container">
    <PureTableBar
      title="绩效考核"
      :columns="columns"
      table-key="student-homeroom-performance"
      @refresh="load()"
    >
      <template #buttons>
        <el-button
          data-action="neutral"
          v-if="hasPerms('homeroom_performance:rules')"
          @click="openRules"
          >考核准则</el-button
        >
        <el-button
          data-action="primary"
          v-if="hasPerms('homeroom_performance:generate')"
          type="primary"
          @click="openGenerate"
          >生成月度考核</el-button
        >
      </template>
      <template v-slot="{ size: tableSize, dynamicColumns }">
        <el-form
          inline
          :model="query"
          class="search-form list-filters"
          @submit.prevent="load(true)"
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
              style="width: 160px"
              ><el-option
                v-for="o in classes"
                :key="o.value"
                :label="o.label"
                :value="o.value" /></el-select
          ></el-form-item>
          <el-form-item label="类别"
            ><el-select v-model="query.category" clearable style="width: 190px"
              ><el-option
                v-for="c in options.categories"
                :key="c.value"
                :label="c.label"
                :value="c.value" /></el-select
          ></el-form-item>
          <el-form-item label="档次"
            ><el-select v-model="query.grade" clearable style="width: 90px"
              ><el-option
                v-for="g in ['A', 'B', 'C']"
                :key="g"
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
              :loading="loading"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetQuery"
              >重置</el-button
            ></el-form-item
          >
        </el-form>
        <p class="hint">
          两本账各从 100 分起算，量化占 60%、常规占
          40%。分数随督察记录实时汇总，排名按同组织、同月份、同类别分别计算，筛选不影响排名。同分按班级编号、班级
          ID 排序。档次按排名切：靠前名额为 A，靠后名额为 C，其余为
          B。各类别名额在考核准则中设置；参评人数不足时先满足
          A。已生成的班主任工资核算需重新核算后才使用新档次。
        </p>
        <el-alert v-if="error" :title="error" type="error" :closable="false"
          ><el-button data-action="primary" link type="primary" @click="initialize"
            >重试</el-button
          ></el-alert
        >
        <ReListTable
          list-key="index-0"
          engine="pure"
          :list-refresh="load"
          stripe
          adaptive
          align-whole="center"
          row-key="id"
          showOverflowTooltip
          :size="tableSize"
          :data="rows"
          :loading="loading"
          :columns="dynamicColumns"
          :pagination="pagination"
          :paginationSmall="tableSize === 'small'"
          :header-cell-style="headerCellStyle"
          :empty-text="
            error
              ? '列表加载失败，请重试'
              : '暂无考核名单，请先生成对应组织和月份的考核'
          "
          @page-size-change="onPageSizeChange"
          @page-current-change="onPageCurrentChange"
        >
          <template #rank="{ row }"
            >{{ row.rank }} / {{ row.cohort_count }}</template
          >
          <template #operation="{ row }">
            <el-button
              data-action="view"
              v-if="hasPerms('homeroom_performance:detail')"
              link
              type="primary"
              @click="showDetail(row)"
              >详情</el-button
            >
            <el-button
              data-action="edit"
              v-if="hasPerms('homeroom_performance:update')"
              link
              type="primary"
              @click="edit(row)"
              >备注</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>
    <el-dialog
      v-model="generateOpen"
      title="生成月度考核"
      width="460px"
      :close-on-click-modal="false"
      :close-on-press-escape="!generating"
      :show-close="!generating"
    >
      <el-form
        ref="generateForm"
        :model="generateDraft"
        :rules="generateRules"
        label-width="90px"
        :disabled="generating"
      >
        <el-form-item label="组织" prop="org_id"
          ><el-select v-model="generateDraft.org_id" style="width: 100%"
            ><el-option
              v-for="o in generateOrgs"
              :key="o.value"
              :label="o.label"
              :value="o.value" /></el-select
        ></el-form-item>
        <el-form-item label="月份" prop="month"
          ><el-date-picker
            v-model="generateDraft.month"
            type="month"
            value-format="YYYY-MM"
        /></el-form-item>
      </el-form>
      <p>
        按当月有效班主任任职生成班级名单，类别读取班级设置。重复生成只补充缺少的班级，保留已有月份快照。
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
      title="维护备注"
      width="500px"
      :close-on-click-modal="false"
      :show-close="!saving"
      :close-on-press-escape="!saving"
    >
      <el-form
        ref="editForm"
        :model="editDraft"
        label-width="100px"
        :disabled="saving"
      >
        <el-form-item label="备注"
          ><el-input
            v-model="editDraft.remark"
            type="textarea"
            :rows="4"
            maxlength="5000"
            show-word-limit
        /></el-form-item> </el-form
      ><template #footer
        ><el-button data-action="neutral" :disabled="saving" @click="editOpen = false">取消</el-button
        ><el-button data-action="primary" type="primary" :loading="saving" @click="save"
          >保存</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      v-model="detailOpen"
      title="绩效考核详情"
      width="min(1100px, 94vw)"
    >
      <div v-loading="detailLoading" style="min-height: 100px">
        <template v-if="detail">
          <el-descriptions :column="3" border>
            <el-descriptions-item label="月份">{{
              detail.month
            }}</el-descriptions-item
            ><el-descriptions-item label="班级">{{
              detail.class_name
            }}</el-descriptions-item
            ><el-descriptions-item label="班主任">{{
              detail.teacher
            }}</el-descriptions-item>
            <el-descriptions-item label="类别">{{
              detail.category_label
            }}</el-descriptions-item
            ><el-descriptions-item label="总分">{{
              detail.total
            }}</el-descriptions-item
            ><el-descriptions-item label="排名 / 档次"
              >{{ detail.rank }} / {{ detail.cohort_count }}（{{
                detail.grade
              }}）</el-descriptions-item
            >
            <el-descriptions-item label="量化"
              >{{ detail.quant_raw }} × 60% =
              {{ detail.quant_score }}</el-descriptions-item
            ><el-descriptions-item label="常规"
              >{{ detail.routine_raw }} × 40% =
              {{ detail.routine_score }}</el-descriptions-item
            ><el-descriptions-item label="备注">{{
              detail.remark || "—"
            }}</el-descriptions-item>
          </el-descriptions>
          <div class="buckets">
            <section
              v-for="bucket in ['quant', 'routine'] as const"
              :key="bucket"
            >
              <h3>
                {{
                  bucket === "quant" ? "班级量化" : "常规工作"
                }}项目增减分（基础分 100）
              </h3>
              <ReListTable
                list-key="index-1"
                :list-controls="false"
                :data="detail.items[bucket]"
                stripe
                show-overflow-tooltip
                :header-cell-style="headerCellStyle"
                style="width: 100%"
                ><el-table-column
                  prop="label"
                  label="项目"
                  align="center" /><el-table-column
                  prop="score"
                  label="增减分"
                  align="center"
                  width="100"
              /></ReListTable>
            </section>
          </div>
          <h3>当月督察记录依据</h3>
          <ReListTable
            list-key="index-2"
            :list-controls="false"
            :data="detail.sources"
            stripe
            show-overflow-tooltip
            :header-cell-style="headerCellStyle"
            style="width: 100%"
            max-height="400"
            ><el-table-column
              align="center"
              prop="date"
              label="日期"
              width="110" /><el-table-column
              prop="bucket"
              align="center"
              label="账本"
              width="100"
              ><template #default="{ row }">{{
                row.bucket === "quant" ? "班级量化" : "常规工作"
              }}</template></el-table-column
            ><el-table-column
              align="center"
              prop="item_label"
              label="项目"
              min-width="160" /><el-table-column
              align="center"
              prop="score"
              label="分值"
              width="80" /><el-table-column
              align="center"
              prop="note"
              label="依据说明"
              min-width="240" /><el-table-column
              align="center"
              prop="recorder"
              label="登记人"
              width="100"
          /></ReListTable>
        </template>
      </div>
    </el-dialog>
    <el-dialog
      v-model="rulesOpen"
      title="绩效考核准则"
      width="460px"
      :close-on-click-modal="false"
      :show-close="!rulesSaving"
      :close-on-press-escape="!rulesSaving"
    >
      <p>仅保存当前类别的准则，其他类别独立配置。</p>
      <el-form
        ref="rulesForm"
        v-loading="rulesLoading"
        :model="ruleDraft"
        label-width="90px"
        :disabled="rulesSaving || rulesLoading"
      >
        <el-form-item
          label="学校"
          prop="org_id"
          :rules="[
            { required: true, message: '请选择学校', trigger: 'change' },
          ]"
        >
          <el-select
            v-model="ruleDraft.org_id"
            style="width: 100%"
            @change="loadRule"
          >
            <el-option
              v-for="o in ruleOrgs"
              :key="o.value"
              :label="o.label"
              :value="o.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="班主任类别" prop="category_code" :rules="required('班主任类别')">
          <el-select v-model="ruleDraft.category_code" @change="loadRule" style="width: 100%">
            <el-option v-for="c in options.categories.filter(item => item.value !== 'unassigned')"
              :key="c.value" :label="c.label" :value="c.value" />
          </el-select>
        </el-form-item>
        <el-form-item
          label="A 档名额"
          prop="a_count"
          :rules="required('A 档名额')"
        >
          <el-input-number
            v-model="ruleDraft.a_count"
            :min="0"
            :max="10000"
            :precision="0"
          />
        </el-form-item>
        <el-form-item
          label="C 档名额"
          prop="c_count"
          :rules="required('C 档名额')"
        >
          <el-input-number
            v-model="ruleDraft.c_count"
            :min="0"
            :max="10000"
            :precision="0"
          />
        </el-form-item>
      </el-form>
      <p class="hint">
        按同组织、同月份、同类别的排名，从高到低取 A 档名额，从末尾取 C 档名额，其余都是
        B。未单独配置的类别沿用原通用准则，无原准则时默认 2 个 A、2 个 C。校区未单独配置时继承学校同类别名额。
      </p>
      <template #footer>
        <el-button data-action="neutral" :disabled="rulesSaving || rulesLoading" @click="rulesOpen = false"
          >取消</el-button
        >
        <el-button
          data-action="primary"
          type="primary"
          :loading="rulesSaving"
          :disabled="rulesLoading || !ruleDraft.org_id"
          @click="saveRules"
          >保存准则</el-button
        >
      </template>
    </el-dialog>
  </div>

  </ReListPresentation>
</template>
<style scoped>
.performance-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.hint {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.buckets {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
  margin-top: 20px;
}

h3 {
  margin: 16px 0 10px;
  font-size: 15px;
  font-weight: 600;
}

@media (width <= 700px) {
  .buckets {
    grid-template-columns: 1fr;
  }
}
</style>
